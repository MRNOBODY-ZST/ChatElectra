import { describe, expect, it, vi } from 'vitest';
import { applySelectedNet, planSelectedNet } from '../scripts/plan-selected-net.mjs';
import { planMultipleNets } from '../scripts/multi-net.mjs';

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
  it('binds a paired write to explicit host support and a matching single-net preview', async () => {
    const f = fixture();
    const paired = {...f.input, copyScope:'board-with-schematic'};
    const oldPreview = await planSelectedNet(f.input);
    expect(await planSelectedNet({...f.input, copyScope:'pcb-only'})).toEqual(oldPreview);
    expect(await planSelectedNet(paired)).toMatchObject({status:'unsupported', reason:'schematic-board-copy-unavailable'});
    f.call.bridgeInfo.mockReturnValue({...f.call.bridgeInfo(), capabilities:{schematicBoardCopy:true}});
    const preview = await planSelectedNet(paired);
    expect(preview).toMatchObject({status:'planned', copyScope:paired.copyScope, points:oldPreview.points});
    expect(preview.baselineId).not.toBe(oldPreview.baselineId);
    await expect(applySelectedNet({...paired, baselineId:oldPreview.baselineId, requestId:'r'})).rejects.toThrow('STALE_BASELINE');
    expect(f.write).not.toHaveBeenCalled();
    await applySelectedNet({...paired, baselineId:preview.baselineId, requestId:'r'});
    expect(f.write).toHaveBeenCalledWith(expect.objectContaining({copyScope:paired.copyScope}));
  });

  it('rejects bad copy scopes before contacting the editor', async () => {
    const f = fixture();
    await expect(planSelectedNet({...f.input, copyScope:'unknown'})).rejects.toThrow('INVALID_INPUT');
    await expect(planMultipleNets({...f.input, nets:['A','B'], copyScope:'board-with-schematic'})).rejects.toThrow('INVALID_INPUT');
    expect(f.call.bridgeInfo).not.toHaveBeenCalled();
  });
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

function gapFixture() {
  const f=fixture();
  f.items.pop();
  const [{detail:{center:start}},{detail:{center:end}}]=f.items;
  f.items.splice(0,2,...[start,end].map((p,i)=>({
    id:i?'b':'a',net:f.input.net,layer:1,type:'Line',bbox:{left:p.x-12,right:p.x+12,bottom:p.y-12,top:p.y+12},
    detail:{kind:'line',widthMil:8,start:p,end:{x:p.x+(i?10:-10),y:p.y-10}}
  })));
  const target=f.call.inspectNet();
  target.geometry.items=f.items.map(p=>({type:p.type,primitiveId:p.id,net:p.net,layerId:p.layer}));
  target.traces.lines=2;
  f.call.inspectNet.mockReturnValue(target);
  Object.assign(f.rules.track.rows[0],{minMil:6,maxMil:20});
  return f;
}

function fourLayerGap() {
  const f=gapFixture();
  f.input.layer=2;
  for (const p of f.items) p.layer=2;
  for (const p of f.call.inspectNet().geometry.items) p.layerId=2;
  const board=f.call.inspectBoard();
  board.copperLayers=[1,2,15,16].map(id=>({id,type:'SIGNAL',locked:false}));
  f.call.inspectBoard.mockReturnValue(board);
  f.call.bridgeInfo.mockReturnValue({...f.call.bridgeInfo(),hostVersion:'4.1.128'});
  Object.assign(f.rules.track,{nativeStatus:1,source:{reference:'default',ruleKey:'example',sourceUnit:'mm'}});
  Object.assign(f.rules.track.rows[0],{key:'1',minMil:5,defaultMil:10,maxMil:100});
  f.rules.assignments=[{scope:'net',name:f.input.net,references:{Track:'default'}}];
  const invoke=f.input.invoke, regions=vi.fn(()=>({boardId:f.input.boardId,noRegions:true}));
  f.input.invoke=(code,args)=>code.includes('pcb_PrimitiveRegion.getAll()')?regions():invoke(code,args);
  return {...f,board,regions};
}

describe('one observed gap between existing traces', () => {
  it('checks regional evidence before projecting the calibrated two-layer default bounds',async()=>{
    const f=fourLayerGap();
    f.board.copperLayers=f.board.copperLayers.slice(0,2);
    f.board.projectId='project';
    f.state.regionRulesAbsent=true;
    f.rules.track.source.ruleKey='Default';
    const region={id:'pour-keepout',layer:2,types:[7],gapLowerBoundMil:0};
    const receipt={boardId:f.input.boardId,projectId:'project',checkedRegionSummaries:1,regions:[region]};
    f.items.push({id:region.id,type:'Region',layer:2,bbox:{left:250,right:260,bottom:197,top:205},
      detail:{kind:'region',ruleTypes:[7]}});
    f.regions.mockReturnValue(receipt);
    expect(await planSelectedNet(f.input)).toMatchObject({status:'planned',ruleSources:{widthRegionCheck:receipt},
      nonTrackRegions:[{id:region.id,layer:2,types:[7]}]});
    f.items.at(-1).detail.ruleTypes=[5,7];
    expect(await planSelectedNet(f.input)).toMatchObject({reason:'unmodeled-region-geometry',objectIds:[region.id]});
    f.regions.mockReturnValue(null);
    expect(await planSelectedNet(f.input)).toMatchObject({status:'unsupported',ruleIssue:{field:'track.rows'}});
    f.regions.mockClear();
    f.state.regionRulesAbsent=false;
    expect(await planSelectedNet(f.input)).toMatchObject({status:'unsupported',ruleIssue:{field:'track.rows'}});
    expect(f.regions).not.toHaveBeenCalled();
  });
  it('uses the measured anchors and the calibrated bounds of one native all-layer row', async()=>{
    const f=fourLayerGap();
    const plan=await planSelectedNet(f.input);
    expect(plan).toMatchObject({status:'planned',widthMil:8,ruleSources:{widthRangeMil:[5,100],widthBoundsRow:'1',
      widthBoundsScope:'single-all-layer-row-for-existing-traces'}});
    expect(f.regions).toHaveBeenCalledOnce();
    f.rules.track.rows[0].maxMil=7;
    f.rules.track.rows[0].defaultMil=6;
    expect(await planSelectedNet(f.input)).toMatchObject({status:'unsupported',ruleIssue:{field:'track.anchorWidthMil'}});
  });
  it.each([
    ['multiple stored rows',f=>f.rules.track.rows.push({...f.rules.track.rows[0],layerId:15,key:'15'})],
    ['unverified stack',f=>f.board.copperLayers.pop()],
    ['plane layer',f=>{f.board.copperLayers[2].type='PLANE';}],
    ['different host',f=>f.call.bridgeInfo.mockReturnValue({...f.call.bridgeInfo(),hostVersion:'4.2.0'})],
    ['named class',f=>{f.rules.assignments[0].scope='netClass';}],
    ['different mode',f=>{f.rules.track.nativeStatus=0;}],
    ['invalid limits',f=>{f.rules.track.rows[0].defaultMil=110;}],
    ['local region or unread inventory',f=>f.regions.mockReturnValue({boardId:f.input.boardId,noRegions:false})],
    ['incorrect board',f=>f.regions.mockReturnValue({boardId:'other',noRegions:true})],
  ])('does not inherit an absent layer row with %s',async(_name,change)=>{
    const f=fourLayerGap();change(f);
    expect(await planSelectedNet(f.input)).toMatchObject({status:'unsupported',ruleIssue:{field:'track.rows'}});
    expect(f.write).not.toHaveBeenCalled();
  });
  it('uses matching native endpoint widths within the layer rules and only emits the direct link', async()=>{
    const f=gapFixture();
    const plan=await planSelectedNet(f.input);
    expect(plan).toMatchObject({status:'planned',connectionMode:'trace-end-gap',widthMil:8,widthSelection:'matching-existing-traces-within-layer-limits',
      points:[{x:100,y:200},{x:400,y:200}],reason:'direct-trace-gap'});
    expect(f.call.inspectRegion.mock.calls.at(-1)[0].bbox).toEqual({left:90,right:410,bottom:190,top:210});
    expect(f.write).not.toHaveBeenCalled();
  });
  it.each([
    ['mismatched widths',f=>{f.items[0].detail.widthMil=7;},'unsupported-trace-gap-anchors'],
    ['backtracking into existing copper',f=>{f.items[0].detail.end.x=140;},'unsupported-trace-gap-anchors'],
    ['terminal on segment interior',f=>{f.items[0].detail.start.x=80;},'unsupported-trace-gap-anchors'],
    ['unknown layer minimum',f=>{f.rules.track.rows[0].minMil=null;},'ambiguous-width-or-spacing'],
    ['width exceeds maximum',f=>{f.rules.track.rows[0].maxMil=7;},'ambiguous-width-or-spacing'],
    ['unmodeled pour',f=>{f.items.push({id:'pour',layer:1,type:'Pour',bbox:f.input.bounds});},'unmodeled-region-geometry'],
  ])('rejects %s',async(_name,change,reason)=>{
    const f=gapFixture();change(f);
    expect(await planSelectedNet(f.input)).toMatchObject({status:'unsupported',reason});
  });
  it('does not search for a detour through unscanned space when the gap is obstructed',async()=>{
    const f=gapFixture();
    f.items.push({id:'foreign',layer:1,type:'Line',net:'OTHER',bbox:{left:240,right:260,bottom:195,top:205}});
    expect(await planSelectedNet(f.input)).toMatchObject({status:'blocked',reason:'trace-gap-obstructed',blockerIds:['foreign']});
  });
  it.each(['BUTTON','OTHER'])('checks the real copper of a nearby %s line over the whole direct gap',async(net)=>{
    const f=gapFixture();
    const adjacent={id:'adjacent',layer:1,type:'Line',net,locked:true,
      detail:{kind:'line',widthMil:8,start:{x:90,y:189},end:{x:90,y:150}},
      bbox:{left:86,right:94,bottom:146,top:193}};
    f.items.push(adjacent);
    expect(await planSelectedNet(f.input)).toMatchObject({status:'planned',directGapClearedLines:{count:1,ids:['adjacent']}});
    adjacent.detail.start.y+=2;
    adjacent.bbox.top+=2;
    expect(await planSelectedNet(f.input)).toMatchObject({status:'blocked',blockerIds:['adjacent']});
    expect(f.write).not.toHaveBeenCalled();
  });
  it.each([
    ['no-linked-region', true], ['linked-empty', true], ['linked-fills-observed', true], ['pour-detail-unavailable', false]
  ])('locates the pour relative to the scanned gap and retains its native state: %s', async (cause, enabled) => {
    const f = gapFixture();
    const bounds = { left: -0.1, bottom: -0.1, right: 1000.1, top: 700.1 };
    if (enabled) f.call.bridgeInfo.mockReturnValue({namespace:'chatElectra',protocolVersion:1,unit:'mil',
      tools:Object.keys(f.call),capabilities:{regionPourState:true}});
    const link = cause === 'no-linked-region' ? {state:cause} :
      {state:cause,id:'fill',layer:1,parent:'zone',fillCount:cause === 'linked-empty' ? 0 : 6};
    f.items.push({id:'zone',net:'GND',type:'Pour',layer:1,bbox:bounds,detail:enabled ?
      {kind:'pour',method:'solid',priority:1,preserveSilos:false,frameWidthMil:0.2,link} : {kind:'summary'}});
    const plan = await planSelectedNet(f.input);
    expect(plan).toMatchObject({status:'unsupported',reason:'unmodeled-region-geometry', net:'BUTTON',layer:1,unit:'mil',
      objectCount:1,objectIds:['zone'], connectionMode:'trace-end-gap',widthMil:8,clearanceMil:6,
      endpoints:[{id:'a',x:100,y:200},{id:'b',x:400,y:200}],queryBbox:{left:90,right:410,bottom:190,top:210},
      objects:[{id:'zone',type:'Pour',net:'GND',layer:1,bbox:bounds,cause,frameBboxRelation:'contains-query-bbox',
        requiredEvidence:'current-linked-fill-contours-and-applicable-track-to-pour-spacing'}]});
    if (enabled) expect(plan.objects[0].pour.link).toEqual(link);
    const query = f.call.inspectRegion.mock.calls.at(-1)[0];
    expect(query.includePourState).toBe(enabled ? true : undefined);
    expect(f.call.inspectRegion.mock.calls[0][0]).not.toHaveProperty('includePourState');
    expect(f.write).not.toHaveBeenCalled();
  });
  it('reports overlapping frames and bounds the unknown-object inventory without losing the total', async () => {
    const f = gapFixture();
    f.items.push({id:'zone',type:'Pour',net:'GND',layer:1,bbox:{left:200,right:300,bottom:185,top:240}});
    for (let i = 0; i < 16; i++) f.items.push({id:'unknown'+i,type:'Image',net:'',layer:1,bbox:f.input.bounds});
    const plan = await planSelectedNet(f.input);
    expect(plan.objects).toHaveLength(12);
    expect(plan.objectCount).toBe(17);
    expect(plan.objects[0].frameBboxRelation).toBe('overlaps-query-bbox');
    expect(plan.objects[1]).toMatchObject({id:'unknown0',type:'Image',layer:1,cause:'unsupported-primitive-type'});
  });
  it('identifies the layer width and actual copper when a trace-gap preview is outside the rule',async()=>{
    const f=gapFixture();
    f.rules.track.rows[0].maxMil=7;
    expect(await planSelectedNet(f.input)).toMatchObject({status:'unsupported',reason:'ambiguous-width-or-spacing',
      boardId:'board',net:'BUTTON',layer:1,unit:'mil',ruleIssue:{field:'track.anchorWidthMil',
        observed:{anchorWidthMil:8,minMil:6,maxMil:7,source:{ruleKey:'std'}}}});
    expect(f.write).not.toHaveBeenCalled();
  });
  it('reports the unresolved spacing cells from the host',async()=>{
    const f=fixture();
    f.rules.spacing.state='partial';
    f.rules.spacing.reason='incomplete-spacing-matrix';
    f.rules.spacing.tables[0].trackClearances.find(cell=>cell.other==='Via').clearanceMil=null;
    expect(await planSelectedNet(f.input)).toMatchObject({status:'unsupported',ruleIssue:{field:'spacing.tables',
      observed:{state:'partial',reason:'incomplete-spacing-matrix',count:1,tables:[{key:'1',unknownCells:['Via']}]}}});
    expect(f.write).not.toHaveBeenCalled();
  });
});
