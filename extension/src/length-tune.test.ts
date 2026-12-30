import {describe,expect,it,vi} from 'vitest';
import {createBoardWriteGate} from './board-copy';
import {createLengthTuning} from './length-tune';
import type {OnlineMethods} from './online';

const target={projectId:'project',documentId:'original'};
const params={...target,lineIds:['p','n'],addMil:40,side:'left',maxHeightMil:65,
  spacingMil:10,lobes:1,clearanceMil:5};
const clean={state:'passed',violations:[],totalCount:0,failedItems:0};
function fixture(write=true) {
  let current='original', counter=0;
  function line(netName:string,startX:number,startY:number,endX:number,endY:number) {
    return {netName,startX,startY,endX,endY,layerId:1,width:4,locked:false};
  }
  const source=new Map([['p',line('P',0,0,400,0)],['n',line('N',380,12,20,12)]]);
  const copy=new Map(source);
  const doc=()=>({uuid:current,documentType:3,tabId:current+'-tab',parentProjectUuid:'project'});
  const copyPcb=vi.fn(async()=> 'test');
  const getDocumentSource=async()=>[
    '{"type":"DOCHEAD"}||'+JSON.stringify({docType:'PCB',uuid:current})+'|',
    ...[...(current==='test'?copy:source)].map(([id,value])=>
      JSON.stringify({type:'LINE',id})+'||'+JSON.stringify(value)+'|')
  ].join('\n');
  const create=vi.fn(async(net:string,_layer:number,x:number,y:number,u:number,v:number)=>{
    expect(current).toBe('test');
    const id='L'+(++counter);
    copy.set(id,line(net,x,y,u,v));return {getState_PrimitiveId:()=>id};
  });
  const remove=vi.fn(async(ids:string[])=>{expect(current).toBe('test');return ids.every(id=>copy.delete(id));});
  const save=vi.fn(async()=>true);
  const drc=vi.fn().mockResolvedValue(clean);
  const find=vi.fn().mockResolvedValue({items:[],hasMore:false,total:0});
  const pairs=vi.fn().mockResolvedValue([{name:'CLK',positiveNet:'P',negativeNet:'N'}]);
  const rats=vi.fn().mockResolvedValue({items:[],hasMore:false,total:0});
  const api={
    dmt_Project:{getCurrentProjectInfo:async()=>({uuid:'project'}),waitForReady:async()=>true},
    dmt_SelectControl:{getCurrentDocumentInfo:async()=>doc()},
    dmt_Pcb:{copyPcb,getPcbInfo:async()=>({uuid:'test',parentProjectUuid:'project'})},
    dmt_EditorControl:{openDocument:async()=>{current='test';return 'test-tab';},waitForDocumentReady:async()=>true},
    sys_FileManager:{getDocumentSource},pcb_PrimitiveLine:{create,delete:remove},
    pcb_Primitive:{findPrimitives:find},pcb_Drc:{getAllDifferentialPairs:pairs,checkDetailed:drc},
    pcb_Layer:{getAllLayers:async()=>[{id:1,type:'SIGNAL',layerStatus:1,locked:false}]},
    pcb_Document:{save,getRatlines:rats,getCalculatingRatlineStatus:async()=>'active'},
  } as unknown as EDA;
  const gate=createBoardWriteGate();
  const used=new Set<string>();
  const install=createLengthTuning(api,gate,used);
  const methods:OnlineMethods=new Map();install(methods,write);
  const preview=(overrides={})=>methods.get('previewLengthTune')!.invoke({...params,...overrides}) as Promise<any>;
  const apply=(previewId:string,overrides={})=>methods.get('applyLengthTuneCopy')!.invoke({
    ...target,previewId,requestId:'request',...overrides}) as Promise<any>;
  return {preview,apply,source,copy,copyPcb,create,remove,save,drc,find,pairs,rats,methods,used,gate,
    reconnect:()=>install(methods,true),switchTab:()=>{current='elsewhere';}};
}

describe('manually selected tuning window',()=>{
  it('previews a single line read-only, with explicit start and span',async()=>{
    const f=fixture(false), x=await f.preview({lineIds:['p'],startMil:25,spanMil:250});
    expect(x.canApply).toBe(false);
    expect(x.paths[0].addedMil).toBeCloseTo(40,5);
    expect(x.paths[0].points[0]).toEqual([0,0]);
    expect(x.paths[0].points.at(-1)).toEqual([400,0]);
    expect(f.methods.has('applyLengthTuneCopy')).toBe(false);
    expect(f.copyPcb).not.toHaveBeenCalled();
  });
  it('aligns reversed, staggered legs, preserves the source and saves one exact copy',async()=>{
    const f=fixture(), p=await f.preview();
    expect(p).toMatchObject({spanMil:360,startMil:20,edgeGapMil:8,canApply:true});
    expect(p.paths[1].points[0]).toEqual([20,12]);
    const receipt=await f.apply(p.previewId);
    expect(receipt).toMatchObject({state:'completed',copyId:'test',geometryVerified:true,saved:true,newViolations:0});
    expect(f.source.size).toBe(2);
    expect(f.copy.size).toEqual(p.paths.reduce((n:number,v:any)=>n+v.points.length-1,0));
    f.reconnect();
    expect(await f.apply(p.previewId)).toEqual(receipt);
    await expect(f.apply(p.previewId,{requestId:'other'})).rejects.toThrow(/预览/);
    await expect(f.apply(p.previewId,{documentId:'other'})).rejects.toThrow(/requestId/);
    expect(f.copyPcb).toHaveBeenCalledOnce();expect(f.save).toHaveBeenCalledOnce();
  });
  it('rejects a changed canvas, bad pair, out-of-bounds window or locked line',async()=>{
    const f=fixture();
    await expect(f.preview({startMil:0})).rejects.toThrow(/窗口/);
    f.pairs.mockResolvedValueOnce([]);
    await expect(f.preview()).rejects.toThrow(/差分对/);
    const p=await f.preview();f.source.get('p')!.locked=true;
    await expect(f.preview()).rejects.toThrow(/锁/);
    expect(await f.apply(p.previewId)).toMatchObject({state:'failed'});
    expect(f.copyPcb).not.toHaveBeenCalled();
  });
  it('refuses an obstacle on a later page, including a lost same-net tap',async()=>{
    const f=fixture();
    f.find.mockResolvedValueOnce({items:[],hasMore:true,nextCursor:'2'})
      .mockResolvedValueOnce({items:[{net:'P',layerId:1,type:'Fill',primitiveId:'branch',
        bbox:{left:198,right:202,bottom:-2,top:2}}],hasMore:false});
    const p=await f.preview({lineIds:['p']});
    expect(p.window.conflictCount).toBe(1);
    expect(p.previewId).toBeUndefined();
    await expect(f.apply(p.previewId)).rejects.toThrow(/预览/);
    expect(f.copyPcb).not.toHaveBeenCalled();
  });
  it('does not write after a focus loss, nor retry a partial job',async()=>{
    const f=fixture(),p=await f.preview();
    f.create.mockImplementationOnce(async()=>{f.switchTab();return {getState_PrimitiveId:()=> 'partial'};});
    const r=await f.apply(p.previewId);
    expect(r).toMatchObject({state:'partial',copyId:'test',saved:false});
    expect(await f.apply(p.previewId)).toEqual(r);
    expect(f.create).toHaveBeenCalledOnce();expect(f.save).not.toHaveBeenCalled();
  });
  it('refuses a stale connection, a leased board and duplicate native request IDs',async()=>{
    const f=fixture(), p=await f.preview();
    const release=f.gate.acquire('existing board operation');
    await expect(f.apply(p.previewId)).rejects.toThrow(/进行中/);
    release();
    f.used.add('other');
    await expect(f.apply(p.previewId,{requestId:'other'})).rejects.toThrow(/requestId/);
    f.reconnect();
    await expect(f.apply(p.previewId)).rejects.toThrow(/预览/);
    expect(f.copyPcb).not.toHaveBeenCalled();
  });
  it('checks source connectivity before creating a new document',async()=>{
    const f=fixture(), p=await f.preview();
    f.rats.mockResolvedValueOnce({total:1,hasMore:false,items:[{}]});
    expect(await f.apply(p.previewId)).toMatchObject({state:'failed',saved:false});
    expect(f.copyPcb).not.toHaveBeenCalled();
  });
  it('does not save on changed protected copper, a new DRC violation, or an open net',async()=>{
    for (const reason of ['changed','drc','rats']) {
      const f=fixture(),p=await f.preview({lineIds:['p']});
      if (reason==='changed') f.drc.mockResolvedValueOnce(clean).mockImplementationOnce(async()=>{
        f.copy.set('n',{...f.copy.get('n')!,startX:383});return clean;
      });
      if (reason==='drc') f.drc.mockResolvedValueOnce(clean).mockResolvedValueOnce({
        state:'failed',failedItems:0,totalCount:1,violations:[{ruleName:'clearance'}]});
      if (reason==='rats') f.rats.mockResolvedValueOnce({total:0,hasMore:false,items:[]})
        .mockResolvedValueOnce({total:0,hasMore:false,items:[]}).mockResolvedValueOnce({total:1,items:[{}]});
      expect(await f.apply(p.previewId)).toMatchObject({state:'partial',saved:false});
      expect(f.save).not.toHaveBeenCalled();
    }
  });
});
