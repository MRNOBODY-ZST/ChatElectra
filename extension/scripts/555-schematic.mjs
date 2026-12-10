import assert from 'node:assert/strict';
import { focus } from './routing-benchmark.mjs';
import { netlistSignature } from './eco-4l-link.mjs';

// LCEDA schematic coordinates. Positive Y is up. Groups are arranged in two rows.
const positions = {
  J1:[245,730,0,true], R1:[430,785,0], R2:[430,675,0],
  U1:[755,730,0], TP1:[580,755,0,true], R3:[935,765,0],
  C1:[900,645,0], C2:[585,655,0,true], J2:[1135,725,0,true], JP1:[1320,730,0],
  U2:[395,395,0], TP2:[190,390,0,true], R4:[205,230,0], R5:[405,230,0],
  C3:[605,230,0], C4:[580,345,90], C5:[200,125,180],
  U3:[875,385,0,true], R6:[1065,395,0], Q1:[1260,395,0],
  D1:[1270,495,90], R7:[1270,260,270], C6:[875,230,180],
};

const headings = [
  [110,920,'555  /  USB-C battery breathing light',22],
  [110,855,'USB-C power input',16], [545,855,'4.20 V single-cell charger',16],
  [1060,855,'Battery and mode selector',16],
  [110,580,'555 oscillator  /  nominal 3.39 s',16],
  [790,580,'Ramp buffer and LED current sink',16],
  [1060,640,'JP1: 1-2 CHARGE   /   2-3 RUN',12],
];

const localConnections = [
  ['J1.A5','R1.1'],['J1.B5','R2.1'],['R1.2','R2.2'],
  ['U1.1','TP1.1'],['U1.5','R3.1'],['U1.3','C2.1'],
  ['J2.1','JP1.2'],['U2.3','TP2.1'],['U2.5','C4.1'],
  ['R4.2','R5.1'],['R5.2','C3.1'],
  ['U3.1','R6.1'],['R6.2','Q1.1'],['Q1.3','D1.1'],['Q1.2','R7.1'],
];

async function place({sheetId,parts,positions}) {
  if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== sheetId) throw Error('wrong 555 sheet');
  const libraryUuid = await eda.lib_LibrariesList.getSystemLibraryUuid();
  const result = {};
  for (const p of parts) {
    const choices = await eda.lib_Device.search(p.mpn,libraryUuid,undefined,undefined,20,1);
    const device = choices.find(d => d.name === p.mpn && d.supplierId === p.supplier && d.footprintName === p.footprint);
    if (!device) throw Error('Cannot resolve exact symbol / footprint for ' + p.ref);
    const [x,y,rot,mirror=false] = positions[p.ref];
    const geometry = await eda.lib_Symbol.getGeometry(device.symbolUuid,libraryUuid);
    const component = await eda.sch_PrimitiveComponent.create({uuid:device.uuid,libraryUuid},x,y,undefined,rot,mirror,true,true);
    if (!component) throw Error('Could not place ' + p.ref);
    await component.setState_Designator(p.ref).done();
    const pins = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(component.getState_PrimitiveId());
    if (pins.length !== Object.keys(p.pins).length) throw Error('Symbol pin count changed: ' + p.ref);
    for (const pin of pins) {
      const number = pin.getState_PinNumber(), relative = geometry.pins.find(q => q.pinNumber === number);
      if (!relative || !p.pins[number]) throw Error('Unknown pin ' + p.ref + '.' + number);
      const px = pin.getState_X(), py = pin.getState_Y();
      // Infer which edge the placed pin exits from its position relative to the body.
      // Mirroring/rotation are taken from the actual absolute geometry.
      let dx = 0, dy = 0;
      const sideHorizontal = relative.side === 'left' || relative.side === 'right';
      if ((rot % 180 === 0) === sideHorizontal) dx = Math.sign(px-x);
      else dy = Math.sign(py-y);
      if (Math.abs(dx) + Math.abs(dy) !== 1) throw Error('Cannot determine pin escape: ' + p.ref + '.' + number);
      result[p.ref + '.' + number] = {x:px,y:py,dx,dy,net:p.pins[number]};
    }
  }
  if (!await eda.sch_Document.save()) throw Error('Failed to persist symbol batch');
  return result;
}

function join(a,b) {
  const pt=(x,y)=>({x,y});
  if ((a.y===b.y && a.dx && b.dx) || (a.x===b.x && a.dy && b.dy)) return [a,b];
  if (a.dx && b.dx) {
    const x = a.dx===b.dx ? (a.dx>0 ? Math.max(a.x,b.x)+25 : Math.min(a.x,b.x)-25) : Math.round((a.x+b.x)/10)*5;
    return [a,pt(x,a.y),pt(x,b.y),b];
  }
  if (a.dy && b.dy) {
    const y = a.dy===b.dy ? (a.dy>0 ? Math.max(a.y,b.y)+25 : Math.min(a.y,b.y)-25) : Math.round((a.y+b.y)/10)*5;
    return [a,pt(a.x,y),pt(b.x,y),b];
  }
  return [a, a.dx ? pt(b.x,a.y) : pt(a.x,b.y), b];
}

async function wireBatch({sheetId,routes}) {
  if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== sheetId) throw Error('wrong 555 sheet');
  for (const r of routes) {
    const wire = await eda.sch_PrimitiveWire.create(r.path.flatMap(p=>[p.x,p.y]),r.net);
    if (!wire) throw Error('Host refused ' + r.id);
    // The create(net) overload emits a native, visible net label automatically.
  }
  if (!await eda.sch_Document.save()) throw Error('555 wire batch did not save');
}

function connections(pins) {
  const routes = [], joined = new Set();
  for (const [first,last] of localConnections) {
    const a = pins[first], b = pins[last];
    assert.equal(a.net,b.net,'intended local connection ' + first + ' to ' + last);
    const points = join(a,b).filter((p,i,all)=>i===0 || p.x!==all[i-1].x || p.y!==all[i-1].y);
    routes.push({id:first + ' / ' + last,net:a.net,path:points});
    joined.add(first); joined.add(last);
  }
  for(const [id,p] of Object.entries(pins)) {
    if(joined.has(id)) continue;
    const length = 40;
    const tip = {x:p.x + length*p.dx,y:p.y + length*p.dy};
    routes.push({id,net:p.net,path:[p,tip]});
  }
  for (const {id,path} of routes) {
    assert.ok(path.length >= 2 && path.length <= 4,id);
    for (let i=1;i<path.length;i++) {
      assert.ok((path[i].x === path[i-1].x) !== (path[i].y === path[i-1].y),'non-orthogonal segment ' + id);
    }
  }
  return routes;
}

export async function draw555Schematic(native,sheetId,parts) {
  const host = (fn,args)=>native('return await ('+fn.toString()+')(__CLI__.args);',args);
  const info = await native('return {doc:(await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid, symbols:(await eda.sch_PrimitiveComponent.getAll()).length};');
  assert.equal(info.doc,sheetId);
  assert.equal(info.symbols,0,'555 generator requires an empty sheet');
  const pins = {};
  for(let i=0;i<parts.length;i+=6) Object.assign(pins,await host(place,{sheetId,parts:parts.slice(i,i+6),positions}));
  const routes=connections(pins);
  for(let i=0;i<routes.length;i+=12) await host(wireBatch,{sheetId,routes:routes.slice(i,i+12)});
  assert.equal(await native(`for (const [x,y,caption,size] of __CLI__.args.headings) {
    if (!await eda.sch_PrimitiveText.create(x,y,caption,0,null,null,size,true)) throw Error('text');
  }
  return await eda.sch_Document.save();`,{headings}),true);
  await focus(native,sheetId,true);
  const sch = await native("return (" + netlistSignature.toString() + ")(JSON.parse(await eda.sch_Netlist.getNetlist('JLCEDA')));");
  assert.equal(sch.length,parts.length);
  assert.equal(new Set(sch.map(item=>item.uid)).size,parts.length);
  for (const part of parts) {
    const actual = sch.find(item=>item.ref===part.ref);
    assert.ok(actual?.uid,part.ref);
    assert.equal(actual.part,part.mpn,part.ref);
    assert.equal(actual.footprint,part.footprint,part.ref);
    assert.deepEqual(actual.pins,Object.entries(part.pins).sort(([a],[b])=>a.localeCompare(b)),part.ref);
  }
  const schDrc = await native('return await eda.sch_Drc.check(true,false,true);');
  assert.deepEqual(schDrc,[],'555 strict ERC');
  return {sch,schDrc,region:{left:70,top:965,right:1450,bottom:65}};
}
