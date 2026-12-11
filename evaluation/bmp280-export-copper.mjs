import { auditFillInventory, copperInventorySha256 } from './copper-inventory.mjs';

// Read the requested active trace and match all bottom links to the global
// inventory before collecting the full-layer and CopperFilled-only exports.
const guard="if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== __CLI__.args.id) throw Error('wrong export PCB');";
// Serialized for the official invoke sandbox. Used both at capture and immediately before a write.
export async function bottomCopperInventory() {
    const source=r=>({id:r.getState_PrimitiveId(),parent:r.getState_PourPrimitiveId(),layer:r.getState_Layer(),
      fills:r.getState_PourFills().map(f=>({id:f.id,fill:f.fill,width:f.lineWidth,paths:f.path.getSourceStrictComplex()}))});
    const frames=[];
    for(const p of await eda.pcb_PrimitivePour.getAll()){
      if(p.getState_Layer()!==2) continue;
      const linked=await p.getCopperRegion();
      frames.push({id:p.getState_PrimitiveId(),net:p.getState_Net(),layer:2,linked:linked?source(linked):null});
    }
    const global=(await eda.pcb_PrimitivePoured.getAll()).filter(r=>r.getState_Layer()===2).map(source);
    return {frames,global};
}

async function readLinkedCopper(native, id, lineId, traceNet, pourNets) {
  const observed = await native(guard + `
    const line=await eda.pcb_PrimitiveLine.get(__CLI__.args.lineId);
    if(!line||line.getState_PrimitiveId()!==__CLI__.args.lineId||line.getState_Net()!==__CLI__.args.traceNet||line.getState_Layer()!==2)
      throw Error('selected line ID, net or layer mismatch');
    const {frames,global}=await (${bottomCopperInventory.toString()})();
    ${guard}
    return {frames,global,
      trace:{id:line.getState_PrimitiveId(),net:line.getState_Net(),layer:line.getState_Layer(),
        a:[line.getState_StartX(),line.getState_StartY()],b:[line.getState_EndX(),line.getState_EndY()],widthMil:line.getState_LineWidth()}};`,
    {id,lineId,traceNet});
  const {frames, global, trace} = observed;
  auditFillInventory(frames,global);
  if (!pourNets.every(net=>frames.some(f=>f.net===net)) || frames.some(f=>pourNets.includes(f.net) ? !f.linked?.fills.length : f.linked)) {
    throw Error('missing, incomplete or mixed bottom pour net');
  }
  if (trace.net!==traceNet || pourNets.includes(trace.net) || trace.id!==lineId || trace.layer!==2 ||
      ![...trace.a,...trace.b,trace.widthMil].every(Number.isFinite) || trace.widthMil<=0 ||
      (trace.a[0]===trace.b[0] && trace.a[1]===trace.b[1])) throw Error('invalid bottom trace geometry or identity');
  return {frames, trace, globalBottomPoured: global.map(({id,parent,layer,fills})=>({
    id,parent,layer,net:frames.find(f=>f.id===parent).net,fillCount:fills.length,
  }))};
}

export async function captureCopper({native, id, lineId, traceNet, pourNet, additionalPourNets=[], records, read,
  verifyInventoryWindow=false, returnEndFrames=false}) {
  const pourNets=[pourNet,...additionalPourNets];
  const {frames,trace,globalBottomPoured} = await readLinkedCopper(native,id,lineId,traceNet,pourNets);
  const boardOutlineRecords = [...records].flatMap(([key,data])=>{
    const header=JSON.parse(key);
    return header.type!=='LAYER' && (data.layerId===11||data.polyType==='BOARD_OUTLINE')?[{header,data}]:[];
  });
  const plots=[];
  for (const [name, objects] of [['bottom-full',null],['bottom-copperfilled',['CopperFilled']]]) {
    const options={fileName:name,colorSilkscreen:false,unit:'mm',digitalFormat:{integerNumber:4,decimalNumber:5},
      other:{metallicDrillingInformation:false,nonMetallicDrillingInformation:false,drillTable:false,flyingProbeTestingFile:false},
      layers:[{layerId:2,isMirror:false}],objects};
    const archiveBase64=await native(guard+`
      const p=__CLI__.args.options;
      const params=[p.fileName,p.colorSilkscreen,p.unit,p.digitalFormat,p.other,p.layers];
      if(p.objects!==null)params.push(p.objects);
      const file=await eda.pcb_ManufactureData.getGerberFile(...params);
      if(!file)throw Error('no Gerber export file');
      const bytes=new Uint8Array(await file.arrayBuffer());let binary='';
      if(!bytes.length||bytes.length>16*1024*1024)throw Error('Gerber archive exceeds size budget');
      for(let i=0;i<bytes.length;i+=16384)binary+=String.fromCharCode(...bytes.subarray(i,i+16384));
      ${guard}
      return btoa(binary);`, {id,options});
    plots.push({name,options,archiveBase64});
  }
  const result = {boardId:id,normalizedRecordSha256:read.normalizedRecordSha256,trace,boardOutlineRecords,frames,
    bottomGroundFrameCount:frames.filter(f=>f.net==='GND').length,globalBottomPoured,plots};
  if (verifyInventoryWindow) {
    const after = await readLinkedCopper(native,id,lineId,traceNet,pourNets);
    const start = copperInventorySha256(frames, trace), end = copperInventorySha256(after.frames, after.trace);
    if (start!==end) throw Error('trace or bottom fill inventory changed during capture');
    result.inventoryWindow = {start,end};
    if (returnEndFrames) result.endFrames = after.frames;
  }
  return result;
}
