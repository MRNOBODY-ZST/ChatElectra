import { describe, expect, it, vi } from 'vitest';
import { canvasDigest, canvasRecords, createBoardWriteGate } from './board-copy';
import { createCopyRefill } from './copy-refill';

function fixture() {
  const pair = (id: string) => ({ pcbId: id, schematicId: id + '-s', pageIds: [id + '-p'],
    projectId: 'prj', boardName: id + '-board' });
  const source = pair('src'), copy = pair('copy');
  const boards = [source,copy].map(p => {
    const parent = {parentBoardName: p.boardName, parentProjectUuid: p.projectId};
    return { name: p.boardName, parentProjectUuid: p.projectId, pcb: {uuid:p.pcbId,...parent},
      schematic: {uuid:p.schematicId, ...parent, page:p.pageIds.map(uuid => ({ uuid, parentSchematicUuid:p.schematicId }))} };
  });
  const route = { sourceBoardId:'src',copyId:'copy',copyScope:'board-with-schematic',requestId:'upstream',
    sourcePair:source,copyPair:copy,state:'completed',saved:true,geometryVerified:true,protectedRecordsVerified:true,
    layer:2,net:'KEY',widthMil:5,segments:[{id:'trace',start:{x:0,y:0},end:{x:10,y:0}}] };
  const fields = { boardId:'copy',routeReceipt:route };
  const state = { focus:'copy',fill:1,other:'unchanged',endX:10 };
  const native = (type: string, id: string, data: unknown) => JSON.stringify({type,id})+'||'+JSON.stringify(data)+'|';
  const frame = (id: string) => ({getState_PrimitiveId:()=>id,getState_Net:()=>'GND',getState_Layer:()=>2});
  const region = (id: string) => ({...frame(id),getState_PourPrimitiveId:()=>id,getState_PourFills:()=>[{}]});
  const api = {
    dmt_SelectControl:{getCurrentDocumentInfo:async()=>({uuid:state.focus,documentType:3,tabId:state.focus+'-tab',parentProjectUuid:'prj'})},
    dmt_Pcb:{getPcbInfo:async(id:string)=>boards.find(b=>b.pcb.uuid===id)?.pcb},
    dmt_Board:{getAllBoardsInfo:async()=>boards},
    dmt_Schematic:{getAllSchematicsInfo:async()=>boards.map(b=>b.schematic),
      getSchematicInfo:async(id:string)=>boards.find(b=>b.schematic.uuid===id)?.schematic},
    pcb_Layer:{getAllLayers:async()=>[{id:2,type:'SIGNAL',layerStatus:1,locked:false}]},
    sys_FileManager:{getDocumentSource:async()=>[
      '{"type":"DOCHEAD"}||{"docType":"PCB"}|',
      native('POUR','g',{netName:'GND',layerId:2}),native('POUR','v',{netName:'GND',layerId:2}),
      native('POURED','["POURED","g"]',{pourFill:[{seq:state.fill}]}),native('POURED','["POURED","v"]',{pourFill:[{}]}),
      native('RULE','constraints',{value:state.other}),
      native('LINE','trace',{startX:0,startY:0,endX:state.endX,endY:0,netName:'KEY',layerId:2,width:5})
    ].join('\n')},
    pcb_PrimitivePour:{getAll:vi.fn(async()=>[frame('v'),frame('g')]),
      rebuildCopperRegionsByLayer:vi.fn(async(_layer:number)=>{ state.fill++; return [region('g'),region('v')]; })},
    pcb_Document:{save:vi.fn(async()=>true)},
  };
  const gate = createBoardWriteGate(), host = createCopyRefill(api as unknown as EDA,gate);
  async function args() {
    const {baselineId} = await host.previewRouteCopyRefill(fields);
    return {...fields,baselineId,frameIds:['v','g'],requestId:'refill'};
  }
  return {state,fields,gate,api,host,args};
}

describe('paired result bottom refill',()=>{
  it('only changes approved derived copper, replays the same write and checks the independent Board pair',async()=>{
    const {args,api,host}=fixture(), req=await args();
    const [a,b]=await Promise.all([host.applyRouteCopyRefill(req),host.applyRouteCopyRefill({...req,frameIds:['g','v']})]);
    expect(a).toEqual(b);
    expect(a).toMatchObject({state:'completed',saved:true,protectedRecordsVerified:true,
      recordChanges:[{id:'["POURED","g"]',authorized:true}],boardId:'copy',sourceBoardId:'src'});
    expect(api.pcb_PrimitivePour.rebuildCopperRegionsByLayer).toHaveBeenCalledExactlyOnceWith(2);
    expect(api.pcb_Document.save).toHaveBeenCalledOnce();
    expect(()=>host.applyRouteCopyRefill({...req,frameIds:['g']})).toThrow('requestId');
  });
  it('rejects a missing mother frame, stale board, wrong focus or unrelated saved design before mutation',async()=>{
    const {args,api,state,fields,host,gate}=fixture(), req=await args();
    const release=gate.acquire('another write');
    expect(()=>host.applyRouteCopyRefill(req)).toThrow('进行中');
    release();
    expect(await host.applyRouteCopyRefill({...req,frameIds:['g']})).toMatchObject({state:'failed',error:{code:'POUR_SCOPE_MISMATCH'}});
    state.other='edited since preview';
    expect(await host.applyRouteCopyRefill({...req,requestId:'again'})).toMatchObject({state:'failed',error:{code:'STALE_REFILL'}});
    await expect(host.previewRouteCopyRefill({...fields,routeReceipt:{...fields.routeReceipt,savedDesignSha256:'b'.repeat(64)}}))
      .rejects.toMatchObject({code:'ROUTE_DESIGN_CHANGED'});
    state.endX=9;
    await expect(host.previewRouteCopyRefill(fields)).rejects.toMatchObject({code:'ROUTE_COPPER_CHANGED'});
    state.focus='src';
    await expect(host.previewRouteCopyRefill(fields)).rejects.toMatchObject({code:'BOARD_CHANGED'});
    expect(api.pcb_PrimitivePour.rebuildCopperRegionsByLayer).not.toHaveBeenCalled();
    expect(api.pcb_Document.save).not.toHaveBeenCalled();
  });
  it.each(['protected', 'focus', 'incomplete', 'lost-save-reply', 'focus-during-save'])('reports partial after %s failure',async(fail)=>{
    const {args,api,state,host}=fixture(), req=await args();
    const rebuild=api.pcb_PrimitivePour.rebuildCopperRegionsByLayer, original=rebuild.getMockImplementation()!;
    rebuild.mockImplementationOnce(async layer=>{
      const regions=await original(layer);
      if (fail==='protected') state.other='host changed another record';
      if (fail==='focus') state.focus='src';
      if (fail==='incomplete') regions.pop();
      return regions;
    });
    if (fail==='lost-save-reply') api.pcb_Document.save.mockRejectedValueOnce(Error('lost reply'));
    if (fail==='focus-during-save') api.pcb_Document.save.mockImplementationOnce(async()=>{ state.focus='src'; return true; });
    const result=await host.applyRouteCopyRefill(req);
    const saveWasDispatched=fail==='lost-save-reply' || fail==='focus-during-save';
    expect(result).toMatchObject({state:'partial',saved:saveWasDispatched?null:false});
    expect(api.pcb_Document.save).toHaveBeenCalledTimes(saveWasDispatched?1:0);
    expect(await host.applyRouteCopyRefill(req)).toEqual(result);
    expect(rebuild).toHaveBeenCalledTimes(1);
  });
  it('requires native and SDK frame inventories to agree before offering an authorization',async()=>{
    const {api,fields,host}=fixture();
    const frames=await api.pcb_PrimitivePour.getAll();
    api.pcb_PrimitivePour.getAll.mockResolvedValueOnce(frames.slice(1));
    await expect(host.previewRouteCopyRefill(fields)).rejects.toMatchObject({code:'UNKNOWN_POUR_SCOPE'});
    expect(api.pcb_PrimitivePour.rebuildCopperRegionsByLayer).not.toHaveBeenCalled();
  });
  it('recognizes a natively split line by coverage only with its matching saved digest',async()=>{
    const {api,fields,host}=fixture();
    const raw=await api.sys_FileManager.getDocumentSource();
    const single=raw.split('\n').at(-1)!;
    api.sys_FileManager.getDocumentSource=async()=>raw.replace(single,[
      single.replace('"trace"','"a"').replace('"endX":10','"endX":5'),
      single.replace('"trace"','"b"').replace('"startX":0','"startX":5')].join('\n'));
    const savedDesignSha256=canvasDigest(await canvasRecords(api as unknown as EDA));
    await expect(host.previewRouteCopyRefill(fields)).rejects.toMatchObject({code:'ROUTE_COPPER_CHANGED'});
    await expect(host.previewRouteCopyRefill({...fields,routeReceipt:{...fields.routeReceipt,savedDesignSha256}}))
      .resolves.toMatchObject({receiptDesignBinding:'saved-digest'});
  });
});
