// Host-native schematic and PCB operations run only against a newly created fixture.
export async function drawBankGroups({sheetId, groups}) {
  if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== sheetId) throw Error('wrong schematic sheet');
  const libraryUuid = await eda.lib_LibrariesList.getSystemLibraryUuid(), devices = new Map();
  for (const name of ['TSM-102-01-L-SV','0603WAF3300T5E']) {
    const found = (await eda.lib_Device.search(name,libraryUuid,undefined,undefined,10,1)).find(d=>d.name===name);
    if (!found) throw Error('system library part unavailable: '+name);
    devices.set(name,{libraryUuid,uuid:found.uuid});
  }
  const draw = async (net, path) => {
    if (!await eda.sch_PrimitiveWire.create(path.flatMap(p=>[p.x,p.y]),net)) throw Error('wire '+net);
  };
  for (const group of groups) {
    const symbols={};
    for (const part of group.parts) {
      const s=part.symbol;
      const symbol = await eda.sch_PrimitiveComponent.create(devices.get(part.mpn),s.x,s.y,undefined,0,s.mirror,true,true);
      if (!symbol) throw Error('symbol '+part.ref);
      await symbol.setState_Designator(part.ref).done();
      const pins=await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(symbol.getState_PrimitiveId());
      symbols[part.ref]=Object.fromEntries(pins.map(p=>[p.getState_PinNumber(),{x:p.getState_X(),y:p.getState_Y()}]));
    }
    const [left,right,...series]=group.parts.map(p=>symbols[p.ref]);
    for (const [i,number] of ['1','2'].entries()) {
      const a=left[number], b=right[number], net=group.parts[0].nets[i];
      if (series.length) {
        const input=series[i]['1'],output=series[i]['2'];
        const bx=a.x+35,ex=b.x-35;
        await draw(net,[a,{x:bx,y:a.y},{x:bx,y:input.y},input]);
        await draw(group.parts[1].nets[i],[output,{x:ex,y:output.y},{x:ex,y:b.y},b]);
      } else if (group.id==='GND') {
        const mid={x:(a.x+b.x)/2,y:a.y};
        await draw(i===0?net:undefined,[a,mid]); await draw(undefined,[mid,b]);
        if(i===1)await draw(undefined,[mid,{x:mid.x,y:left['1'].y}]);
      } else {
        await draw(net,[a,b]);
      }
    }
    if(!await eda.sch_PrimitiveText.create(group.sx-12,group.sy+60,group.description,0,null,null,10,true))throw Error('schematic heading');
  }
  if (!await eda.sch_Document.save()) throw Error('schematic save');
  return groups.map(g=>g.id);
}

export async function populateBankBoard({boardId,groups,reference,protectedPair}) {
  if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==boardId) throw Error('wrong PCB');
  if (!await eda.pcb_Layer.setTheNumberOfCopperLayers(4)) throw Error('four-layer setup');
  const components=await eda.pcb_PrimitiveComponent.getAll();
  if (components.length!==groups.flatMap(g=>g.parts).length) throw Error('native schematic transfer count mismatch');
  const routes=new Map(), identities={};
  for (const group of groups) {
    for (const part of group.parts) {
      const component=components.find(c=>c.getState_Designator()===part.ref);
      if(!component)throw Error('missing native designator '+part.ref);
      const id=component.getState_PrimitiveId();
      await component.setState_X(part.x).setState_Y(part.y).setState_Rotation(part.angle).setState_PrimitiveLock(part.locked).done();
      const pins=await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
      if(pins?.length!==2)throw Error('expected two footprint pads');
      for (const p of pins) {
        const number=Number(p.getState_PadNumber()), net=p.getState_Net();
        if(!net || part.nets[number-1]!==net)throw Error('native transfer pin mismatch '+part.ref+'.'+number+' '+net);
        if (!routes.has(net))routes.set(net,[]);
        routes.get(net).push({x:p.getState_X(),y:p.getState_Y()});
      }
      identities[part.ref]=id;
    }
  }
  for (const group of groups) {
    const first=group.parts[0], conditioned=group.parts.length===4;
    const left=conditioned?'DUT':'A', right=conditioned?'RACK':'B';
    const label=group.id+'   '+left+' / '+right;
    if(!await eda.pcb_PrimitiveString.create(3,first.x+150,first.y+225,label,'default',45,6,3,0,false,0,false,true))throw Error('legend '+group.id);
  }
  if(!await eda.pcb_PrimitiveString.create(3,200,3725,'20-LINE CONTROL BREAKOUT   REV A','default',55,7,3,0,false,0,false,true))throw Error('board legend');
  for (const [net,points] of routes) {
    if(net===reference.net)continue;
    const [a,b]=points;
    if(points.length!==2||Math.abs(a.y-b.y)>0.001)throw Error('horizontal escape geometry '+net);
    const locked=[protectedPair.positive,protectedPair.negative].includes(net);
    if(!await eda.pcb_PrimitiveLine.create(net,1,a.x,a.y,b.x,b.y,10,locked))throw Error('copper '+net);
  }
  const ground=routes.get(reference.net);
  if(ground.length!==4)throw Error('ground terminals');
  for(const p of ground) {
    const x=p.x+100;
    if(!await eda.pcb_PrimitiveLine.create(reference.net,1,p.x,p.y,x,p.y,10,true) ||
       !await eda.pcb_PrimitiveVia.create(reference.net,x,p.y,16,36,undefined,undefined,undefined,true))throw Error('ground stitching');
  }
  if(!await eda.pcb_PrimitiveFill.create(reference.layer,eda.pcb_MathPolygon.createPolygon(['R',...reference.rect,0,0]),reference.net,0,1,true))throw Error('ground plane');
  if(!await eda.pcb_Drc.createDifferentialPair(protectedPair.name,protectedPair.positive,protectedPair.negative))throw Error('protected reference pair');
  if(!await eda.pcb_Document.save())throw Error('PCB save');
  return identities;
}
