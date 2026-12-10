import { auditFillInventory } from './bmp280-fill-control.mjs';

// Called only for the independently reopened masked research copy. Read its
// actual inserted line by ID; no reference geometry enters the capture.
export async function captureCopper({native, id, lineId, records, read}) {
  const guard="if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== __CLI__.args.id) throw Error('wrong export PCB');";
  const observed = await native(guard + `
    const source=r=>({id:r.getState_PrimitiveId(),parent:r.getState_PourPrimitiveId(),layer:r.getState_Layer(),
      fills:r.getState_PourFills().map(f=>({id:f.id,fill:f.fill,width:f.lineWidth,paths:f.path.getSourceStrictComplex()}))});
    const line=await eda.pcb_PrimitiveLine.get(__CLI__.args.lineId);
    if(!line||line.getState_PrimitiveId()!==__CLI__.args.lineId||line.getState_Net()!=='CS'||line.getState_Layer()!==2)
      throw Error('missing actual inserted CS line');
    const frames=[];
    for(const p of await eda.pcb_PrimitivePour.getAll()){
      if(p.getState_Layer()!==2) continue;
      const linked=await p.getCopperRegion();
      frames.push({id:p.getState_PrimitiveId(),net:p.getState_Net(),layer:2,linked:linked?source(linked):null});
    }
    return {frames,global:(await eda.pcb_PrimitivePoured.getAll()).filter(r=>r.getState_Layer()===2).map(source),
      trace:{id:line.getState_PrimitiveId(),net:line.getState_Net(),layer:line.getState_Layer(),
        a:[line.getState_StartX(),line.getState_StartY()],b:[line.getState_EndX(),line.getState_EndY()],widthMil:line.getState_LineWidth()}};`,
    {id,lineId});
  const {frames, global, trace} = observed;
  auditFillInventory(frames,global);
  const globalBottomPoured=global.map(({id,parent,layer,fills})=>({id,parent,layer,net:frames.find(f=>f.id===parent).net,fillCount:fills.length}));
  const boardOutlineRecords = [...records].flatMap(([key,data])=>{
    const header=JSON.parse(key);
    return header.type!=='LAYER' && (data.layerId===11||data.polyType==='BOARD_OUTLINE')?[{header,data}]:[];
  });
  if(!boardOutlineRecords.length) throw Error('missing source outline registration');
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
      for(let i=0;i<bytes.length;i+=16384)binary+=String.fromCharCode(...bytes.subarray(i,i+16384));
      return btoa(binary);`, {id,options});
    plots.push({name,options,archiveBase64});
  }
  return {boardId:id,normalizedRecordSha256:read.normalizedRecordSha256,trace,boardOutlineRecords,frames,
    bottomGroundFrameCount:frames.filter(f=>f.net==='GND').length,globalBottomPoured,plots};
}
