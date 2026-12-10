// Serialized by the fixture generator into the official LCEDA invoke sandbox.
export async function populateInterface(boardId, contract) {
  if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('wrong fixture document');
  if (!await eda.pcb_Layer.setTheNumberOfCopperLayers(4)) throw Error('four-layer setup failed');
  const libraryUuid = await eda.lib_LibrariesList.getSystemLibraryUuid();
  if (!libraryUuid) throw Error('system library unavailable');
  const library = new Map(), parts = {}, pinsByNet = new Map();
  for (const spec of contract.parts) {
    if (!library.has(spec.mpn)) {
      const found = await eda.lib_Device.search(spec.mpn, libraryUuid, undefined, undefined, 10, 1);
      const match = found.find(part => part.name === spec.mpn && part.footprint?.name === spec.footprint);
      if (!match) throw Error('library part or footprint unavailable: ' + spec.mpn);
      library.set(spec.mpn, match);
    }
    const item = library.get(spec.mpn);
    const component = await eda.pcb_PrimitiveComponent.create({uuid:item.uuid, libraryUuid},1,spec.x,spec.y,spec.angle,false);
    if (!component) throw Error('could not place ' + spec.ref);
    await component.setState_Designator(spec.ref).done();
    const id = component.getState_PrimitiveId();
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
    if (pins?.length !== 2 || new Set(pins.map(pin => pin.getState_PadNumber())).size !== 2) throw Error('unexpected footprint pins');
    for (const pin of pins) {
      const net = spec.nets[Number(pin.getState_PadNumber()) - 1];
      if (!net) throw Error('unexpected pad number on ' + spec.ref);
      await pin.setState_Net(net).done();
      const point = { x:pin.getState_X(), y:pin.getState_Y() };
      if (!pinsByNet.has(net)) pinsByNet.set(net, []);
      pinsByNet.get(net).push(point);
    }
    if (spec.locked) await component.setState_PrimitiveLock(true).done();
    parts[spec.ref] = { id, name:item.name, footprint:item.footprint.name, libraryDeviceUuid:item.uuid };
  }
  for (const [net, pins] of pinsByNet) {
    if (pins.length !== 2 || Math.abs(pins[0].y-pins[1].y)>0.001) throw Error('fixture target alignment: ' + net);
    if (!await eda.pcb_PrimitiveLine.create(net,1,pins[0].x,pins[0].y,pins[1].x,pins[1].y,10,false)) throw Error('target trace');
  }
  const reference = contract.reference;
  const fill = await eda.pcb_PrimitiveFill.create(reference.layer,eda.pcb_MathPolygon.createPolygon(['R',...reference.rect,0,0]),
    reference.net,0,1,true);
  if (!fill) throw Error('could not place the L2 solid ground fill');
  for (const [i,xy] of reference.anchors.entries()) {
    const p = await eda.pcb_PrimitivePad.create(12,'G'+(i+1),...xy,0,['ELLIPSE',70,70],reference.net,
      ['ROUND',32],0,0,0,true);
    if (!p) throw Error('ground test terminal');
    await p.setState_PrimitiveLock(true).done();
  }
  const pair = contract.protectedPair;
  for (const [i,net] of [pair.positive,pair.negative].entries()) {
    for (const [j,x] of pair.x.entries()) {
      const p = await eda.pcb_PrimitivePad.create(pair.layer,'T'+i+j,x,pair.y[i],0,['ELLIPSE',24,24],net);
      if (!p) throw Error('pair test pad');
      await p.setState_PrimitiveLock(true).done();
    }
    if (!await eda.pcb_PrimitiveLine.create(net,pair.layer,pair.x[0],pair.y[i],pair.x[1],pair.y[i],pair.widthMil,true)) throw Error('pair trace');
  }
  if (!await eda.pcb_Drc.createDifferentialPair(pair.name,pair.positive,pair.negative)) throw Error('pair registration failed');
  if (!await eda.pcb_Document.save()) throw Error('could not persist source');
  return parts;
}

export async function readInterface(boardId, contract) {
  if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('wrong readback board');
  const components = [];
  for (const c of await eda.pcb_PrimitiveComponent.getAll()) {
    const id=c.getState_PrimitiveId(), pins=await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
    components.push({id,ref:c.getState_Designator(),x:c.getState_X(),y:c.getState_Y(),angle:c.getState_Rotation(),locked:c.getState_PrimitiveLock(),
      pins:pins.map(p=>({number:p.getState_PadNumber(),net:p.getState_Net(),x:p.getState_X(),y:p.getState_Y()})).sort((a,b)=>a.number.localeCompare(b.number))});
  }
  const layerState=await eda.pcb_Layer.getAllLayers(), stack=await eda.pcb_Layer.getStackup();
  const lines=(await eda.pcb_PrimitiveLine.getAll()).map(l=>({id:l.getState_PrimitiveId(),net:l.getState_Net(),layer:l.getState_Layer(),width:l.getState_LineWidth(),
    xy:[l.getState_StartX(),l.getState_StartY(),l.getState_EndX(),l.getState_EndY()],locked:l.getState_PrimitiveLock()})).sort((a,b)=>a.id.localeCompare(b.id));
  const fills=(await eda.pcb_PrimitiveFill.getAll()).map(f=>({id:f.getState_PrimitiveId(),net:f.getState_Net(),layer:f.getState_Layer(),
    outline:f.getState_ComplexPolygon().getSource(),locked:f.getState_PrimitiveLock()}));
  const pads=(await eda.pcb_PrimitivePad.getAll()).map(p=>({id:p.getState_PrimitiveId(),net:p.getState_Net(),layer:p.getState_Layer(),
    xy:[p.getState_X(),p.getState_Y()],shape:p.getState_Pad(),hole:p.getState_Hole(),plated:p.getState_Metallization(),locked:p.getState_PrimitiveLock()})).sort((a,b)=>a.id.localeCompare(b.id));
  const pairs=await eda.pcb_Drc.getAllDifferentialPairs();
  const ratlines={};
  for (const net of [...contract.targetNets,contract.reference.net,contract.protectedPair.positive,contract.protectedPair.negative]) {
    const rs=await eda.pcb_Document.getRatlines({net,limit:100}); if(rs.hasMore)throw Error('truncated ratlines'); ratlines[net]=rs.items.length;
  }
  if ((await eda.pcb_Document.getCalculatingRatlineStatus()) !== 'active') throw Error('ratlines unavailable');
  return {components:components.sort((a,b)=>a.ref.localeCompare(b.ref)),lines,fills,pads,pairs,ratlines,
    activeCopper:layerState.filter(l=>l.layerStatus!==0 && ['SIGNAL','PLANE'].includes(l.type)).map(l=>l.id).sort((a,b)=>a-b),
    stack:stack.layers.filter(l=>l.kind==='copper'||l.kind==='dielectric'), unit:stack.unit};
}
