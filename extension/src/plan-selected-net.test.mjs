import { describe, expect, it, vi } from 'vitest';
import { applySelectedNet, planSelectedNet } from '../scripts/plan-selected-net.mjs';

function fixture() {
  const boardId = 'board', net = 'BUTTON';
  const start = { x: 100, y: 200 }, end = { x: 400, y: 200 };
  const bounds = { left: 50, right: 450, bottom: 120, top: 290 };
  const rat = { startId: 'a', endId: 'b', primitiveId: 'r', start, end, net };
  const state = { revision: 'root', hasPairOverrides: false,
    outlines: [{ id: 'edge', type: 'POLY', layer: 11, kind: 'BOARD_OUTLINE', path: ['R',0,500,500,500,0,0], width: 10 }] };
  const pads = [start,end].map((center,i) => ({
    id: i ? 'b' : 'a', net, layer: 1, type: 'Pad',
    bbox: { left: center.x-10,right:center.x+10,bottom:center.y-10,top:center.y+10 },
    detail: { kind: 'pad', center, shape: ['ELLIPSE',20,20], hole:null },
  }));
  const wall = { id: 'wall',type:'Line',net:'OTHER',layer:1,bbox:{left:235,right:245,top:240,bottom:170} };
  const trackClearances = ['Track','SMD Pad','TH Pad','Via','Board Outline'].map(other => ({ other, clearanceMil: other === 'Board Outline' ? 12 : 6 }));
  const rules = { boardId, net, unit:'mil', differentialPairs:{ state:'resolved', items:[] }, assignments:[{}],
    track:{state:'resolved',rows:[{layerId:1,defaultMil:10}],source:{ ruleKey:'std' }},
    spacing:{ state:'resolved',tables:[{trackClearances,tableKey:'1'}],source:{ruleKey:'gap'} } };
  const items = [...pads,wall];
  const call = {
    bridgeInfo: vi.fn(() => ({ namespace:'chatElectra', protocolVersion:1, unit:'mil', tools:Object.keys(call) })),
    inspectBoard: vi.fn(() => ({boardId,unit:'mil',nets:[net,'OTHER'],netsTruncated:false,counts:{nets:2},copperLayers:[{id:1,type:'SIGNAL',locked:false}]})),
    inspectNetRules: vi.fn(({net:name}) => ({...rules,net:name})),
    inspectNet: vi.fn(() => ({boardId,net,ratlineCalculation:'active',traces:{lines:0,arcs:0,polylines:0,vias:0},
      geometry:{hasMore:false,items:pads.map(p=>({type:p.type,primitiveId:p.id}))},ratlines:{hasMore:false,items:[rat]} })),
    diagnoseConnection: vi.fn(() => ({status:'analyzed',ratline:rat,probe:{verdict:'clearance-conflict',conflicts:[{id:'wall'}],hasMore:false}})),
    inspectRegion: vi.fn(({cursor}) => ({boardId,unit:'mil',items:cursor ? items.slice(1) : items.slice(0,1),
      hasMore:!cursor, nextCursor:cursor ? undefined : '2'})),
  };
  const write = vi.fn(args => ({state:'completed',copyId:'copy',args}));
  const read = vi.fn(() => state);
  const invoke = async (code, args) => {
    if (code.includes('routePathCopy(')) return write(args.write);
    if (code.includes('return revision;')) return read();
    const name = code.match(/external\.chatElectra\.(\w+)\(/)[1];
    return call[name](args);
  };
  return { input:{ session:'S',boardId,net,layer:1,bounds,invoke }, call, rules,state,items,write,read };
}

describe('Harness ordinary two-pad workflow', () => {
  it('reads paged geometry, uses nominal rules, and binds the preview to scope and exact path', async () => {
    const f=fixture();
    const plan=await planSelectedNet(f.input);
    expect(plan).toMatchObject({status:'planned', widthMil:10, clearanceMil:6, obstacleCount:1,endpointIds:['a','b']});
    expect(plan.points.length).toBeGreaterThan(2);
    expect(f.call.inspectRegion).toHaveBeenCalledTimes(2);
    expect(f.call.inspectRegion.mock.calls[0][0].bbox.left).toBeLessThan(f.input.bounds.left);
    expect(f.write).not.toHaveBeenCalled();
    const args={...f.input,requestId:'req',baselineId:plan.baselineId};
    expect(await applySelectedNet(args)).toMatchObject({state:'completed',args:{boardId:'board',points:plan.points,requestId:'req'}});
    for (const changed of [{session:'other'},{gridMil:8},{bounds:{...f.input.bounds,top:288}}]) {
      await expect(applySelectedNet({...args,...changed})).rejects.toThrow('STALE_BASELINE');
    }
    f.state.revision='updated';
    await expect(applySelectedNet(args)).rejects.toThrow('STALE_BASELINE');
    expect(f.write).toHaveBeenCalledTimes(1);
  });

  it('returns bounded failure with no write for a sealing obstacle', async () => {
    const f=fixture();
    f.items[2].bbox.top=500;
    f.items[2].bbox.bottom=0;
    expect(await planSelectedNet(f.input)).toMatchObject({status:'blocked',blockerIds:['wall']});
    expect(f.write).not.toHaveBeenCalled();
  });

  it('consumes every verified outline ID on segmented PCB boundaries', async () => {
    const f=fixture();
    const vertices=[[0,0],[500,0],[500,500],[0,500]];
    f.state.outlines=vertices.map((p,i)=>({ ...f.state.outlines[0], id:'outline'+i,
      path:[...p,'L',...vertices[(i+1)%4]] }));
    f.items.push(...f.state.outlines.map(e=>({ id:e.id, type:'Polyline', layer:11 })));
    expect(await planSelectedNet(f.input)).toMatchObject({ status:'planned', boardOutline:{kind:'rectangle',records:4,edgeBoxes:0} });
  });

  it.each([
    ['unknown bridge protocol',f=>f.call.bridgeInfo.mockReturnValue({protocolVersion:2})],
    ['differential membership',f=>f.rules.differentialPairs.items.push({name:'pair'})],
    ['pair rule overrides',f=>{f.state.hasPairOverrides=true;}],
    ['length group',f=>{f.state.lengthControlled=true;}],
    ['missing layer width',f=>{f.rules.track.rows[0].layerId=2;}],
    ['ambiguous spacing',f=>f.rules.spacing.tables.push(f.rules.spacing.tables[0])],
    ['additional outline',f=>f.state.outlines.push(f.state.outlines[0])],
    ['missing endpoint',f=>f.items.shift()],
    ['local region rules',f=>{f.items[2].type='Region';}],
    ['unsupported copper pour clearance',f=>{f.items[2].type='Pour';}],
  ])('returns unsupported before writing for %s', async (_name, change) => {
    const f=fixture(); change(f);
    expect((await planSelectedNet(f.input)).status).toBe('unsupported');
    expect(f.write).not.toHaveBeenCalled();
  });

  it('invalidates changes during planning and rejects a stalled cursor', async () => {
    const f=fixture();
    f.read.mockReturnValueOnce({...f.state,revision:'old'}).mockReturnValue(f.state);
    await expect(planSelectedNet(f.input)).rejects.toThrow('STALE_BASELINE');
    f.call.inspectRegion.mockReturnValue({boardId:'board',unit:'mil',items:[],hasMore:true,nextCursor:'same'});
    await expect(planSelectedNet(f.input)).rejects.toThrow('INVALID_PAGE');
    expect(f.write).not.toHaveBeenCalled();
  });
  it('includes stricter foreign-net clearances and expands the geometry query before routing', async () => {
    const f=fixture();
    const foreign=structuredClone(f.rules);
    foreign.net='OTHER';
    foreign.spacing.tables[0].trackClearances[0].clearanceMil=15;
    f.call.inspectNetRules.mockImplementation(({net})=>net==='OTHER' ? foreign : f.rules);
    expect(await planSelectedNet(f.input)).toMatchObject({status:'planned',clearanceMil:15,
      ruleSources:{foreignSpacing:[{net:'OTHER',clearanceMil:15,table:'1',spacing:{ruleKey:'gap'}}]}});
    expect(f.call.inspectRegion.mock.calls[0][0].bbox.left).toBe(30);
    expect(f.call.diagnoseConnection.mock.calls[0][0].clearanceMil).toBe(15);
  });
  it('keeps the preview stable when the native ratline reverses', async () => {
    const f = fixture();
    const preview = await planSelectedNet(f.input);
    const diagnosis = f.call.diagnoseConnection.mock.results[0].value;
    const { start, end, startId, endId } = diagnosis.ratline;
    f.call.diagnoseConnection.mockReturnValue({ ...diagnosis, ratline: { ...diagnosis.ratline, start:end, end:start, startId:endId, endId:startId } });
    expect(await planSelectedNet(f.input)).toMatchObject({ baselineId:preview.baselineId, points:preview.points });
  });
});
