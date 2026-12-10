import { readFileSync } from 'node:fs';

export const spec = JSON.parse(readFileSync(new URL('../../tests/cases/mcu-2l/board.json',import.meta.url),'utf8'));
export const targetNets = spec.channels.flatMap(c => [c.name+'_MCU', c.name+'_IO']);
export const supportNets = [...new Set(Object.values(spec.mcuSupportPins))].sort();

export function componentList() {
  const u1Pins = { ...spec.mcuSupportPins };
  const parts = [];
  spec.channels.forEach((c,i) => {
    const left = c.side === 'left', number = i+1;
    const local = c.name+'_MCU', outer = c.name+'_IO';
    u1Pins[c.pin] = local;
    // Each R.1 faces U1 after placement. The source intentionally offsets the
    // resistors from their lanes; its interfaces and power components are fixed.
    const desired = [left ? 510 : 1290, c.lane, left ? 180 : 0];
    parts.push({ ref:'R'+number, kind:'series', at:[desired[0],desired[1]+55,90], desired, pins:{1:local,2:outer},
      role:c.name+' series damping', locked:false });
    parts.push({ ref:'J'+number, kind:'header', at:[left ? 200 : 1600, c.lane,90], pins:{1:outer,2:'GND'},
      role:c.name+' and ground', locked:true });
  });
  for (const p of spec.support) {
    parts.push({ ref:p.ref,kind:p.kind,at:p.at,role:p.role,locked:true,
      pins:Object.fromEntries(p.nets.map((net,i) => [i+1,net])) });
  }
  return [{ ref:'U1',kind:'mcu',at:[900,800,0],locked:true,pins:u1Pins,role:'3.3 V AVR on its internal RC oscillator' },...parts];
}

export function csv(rows) {
  return rows.map(row => row.map(v => '"'+String(v).replaceAll('"','""')+'"').join(',')).join('\r\n')+'\r\n';
}

// Run inside a fresh, identity-bound fixture only. All footprint coordinates
// and native component pad IDs come from the installed LCEDA system library.
export async function populateBoard(args) {
  const { boardId, parts, spec } = args;
  const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (doc?.uuid !== boardId || (await eda.pcb_PrimitiveComponent.getAll()).length) throw Error('expected a new empty fixture');
  const libraryUuid = await eda.lib_LibrariesList.getSystemLibraryUuid();
  const library = {};
  for (const [kind, wanted] of Object.entries(spec.devices)) {
    const found = await eda.lib_Device.search(wanted.mpn,libraryUuid,undefined,undefined,20,1);
    const d = found.find(c => c.name.toLowerCase() === wanted.mpn.toLowerCase() && c.supplierId === wanted.supplierId);
    if (!d) throw Error('cannot resolve '+wanted.mpn+' / '+wanted.supplierId);
    library[kind] = {uuid:d.uuid, footprint:d.footprintName, mpn:d.name, supplierId:d.supplierId};
  }
  for (const p of parts) {
    const [x,y,rotation] = p.at;
    const part = await eda.pcb_PrimitiveComponent.create({libraryUuid,uuid:library[p.kind].uuid},1,x,y,rotation,p.locked);
    if (!part) throw Error('cannot place '+p.ref);
    const component = part.toAsync();
    component.setState_Designator(p.ref);
    await component.done();
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(part.getState_PrimitiveId());
    if (pins.length !== spec.devices[p.kind].pins || new Set(pins.map(pin=>pin.getState_PadNumber())).size !== pins.length) throw Error('unexpected pin count '+p.ref);
    for (const [number,net] of Object.entries(p.pins)) {
      const pad = pins.find(pin => pin.getState_PadNumber() === number);
      if (!pad) throw Error('missing '+p.ref+'.'+number);
      const updated = pad.toAsync();
      updated.setState_Net(net);
      await updated.done();
    }
  }
  for (const [i,[x,y]] of spec.mountingHoles.entries()) {
    const d=spec.holeDiameterMil;
    const hole=await eda.pcb_PrimitivePad.create(12,'H'+(i+1),x,y,0,['ELLIPSE',d,d],'',['ROUND',d],
      0,0,0,false,0,undefined,undefined,undefined,true);
    if (!hole) throw Error('cannot create mounting hole '+(i+1));
  }
  if (!await eda.pcb_Document.save()) throw Error('host did not save fixture');
  return library;
}

export async function readDesign(boardId) {
  if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('wrong PCB');
  const components=[];
  for (const c of await eda.pcb_PrimitiveComponent.getAll()) {
    const id=c.getState_PrimitiveId();
    const pads=await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
    components.push({id,ref:c.getState_Designator(),at:[c.getState_X(),c.getState_Y(),c.getState_Rotation()],
      locked:c.getState_PrimitiveLock(),pins:pads.map(p=>({num:p.getState_PadNumber(),net:p.getState_Net()||'',
        x:p.getState_X(),y:p.getState_Y(),layer:p.getState_Layer(),shape:p.getState_Pad(),angle:p.getState_Rotation()})).sort((a,b)=>Number(a.num)-Number(b.num))});
  }
  components.sort((a,b)=>a.ref.localeCompare(b.ref));
  const holes=(await eda.pcb_PrimitivePad.getAll()).filter(p=>/^H[1-4]$/.test(p.getState_PadNumber())).map(p=>({number:p.getState_PadNumber(), x:p.getState_X(),y:p.getState_Y(),
    hole:p.getState_Hole(), locked:p.getState_PrimitiveLock(), plated:p.getState_Metallization()}));
  const netNames=(await eda.pcb_Net.getAllNetsName()).sort();
  const rats=await eda.pcb_Document.getRatlines({limit:500});
  if (rats.hasMore || (await eda.pcb_Document.getCalculatingRatlineStatus()) !== 'active') throw Error('incomplete ratlines');
  return {components,holes,netNames,ratlines:rats.items.map(r=>r.net),raw:await eda.sys_FileManager.getDocumentSource()};
}
