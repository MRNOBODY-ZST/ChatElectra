import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { createFixtureProject } from './fixture-project.mjs';
import { focus, withFixtureSession } from './routing-benchmark.mjs';
import { componentList, csv, populateBoard, readDesign, spec, supportNets, targetNets } from './mcu-2l-design.mjs';

const parts = componentList();
const nativeCall = (native,fn,value) => native('return await ('+fn.toString()+')(__CLI__.args.value);',{value});

export function verifyDesign(read, moved = false, columnOffset = 0) {
  assert.deepEqual(read.components.map(c=>c.ref).sort(),parts.map(p=>p.ref).sort());
  for (const planned of parts) {
    const actual=read.components.find(c=>c.ref===planned.ref);
    const pose = moved && planned.desired ? [planned.desired[0]+columnOffset, ...planned.desired.slice(1)] : planned.at;
    assert.deepEqual(actual.at.slice(0,2),pose.slice(0,2),planned.ref);
    assert.equal(((actual.at[2] - pose[2]) % 360 + 360) % 360,0,planned.ref);
    assert.equal(actual.locked,planned.locked,planned.ref);
    for (const pin of actual.pins) assert.equal(pin.net,planned.pins[pin.num] || '',planned.ref+'.'+pin.num);
    assert.equal(actual.pins.length,spec.devices[planned.kind].pins);
  }
  assert.deepEqual(read.holes.map(h=>[h.x,h.y]).sort(),[...spec.mountingHoles].sort());
  for (const h of read.holes) {
    assert.ok(h.locked && !h.plated && h.hole[0] === 'ROUND');
    assert.ok(Math.abs(h.hole[1]-spec.holeDiameterMil)<0.001);
  }
  const assigned = [...new Set(parts.flatMap(p=>Object.values(p.pins)))].sort();
  assert.deepEqual(read.netNames.filter(Boolean),assigned);
}

// Fixture-owned locked copper captured from the original support-route baseline.
async function installSupport(native, boardId) {
  const copper = JSON.parse(await readFile(new URL('../../tests/cases/mcu-2l/protected-copper.json',import.meta.url),'utf8'));
  return native(`const {boardId,lines,vias,nets}=__CLI__.args;
    if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('wrong PCB');
    for (const [net,layer,x1,y1,x2,y2,width] of lines) {
      if (!nets.includes(net) || !await eda.pcb_PrimitiveLine.create(net,layer,x1,y1,x2,y2,width,true)) throw Error('failed support line');
    }
    for (const [net,x,y,hole,diameter] of vias) {
      if (!nets.includes(net) || !await eda.pcb_PrimitiveVia.create(net,x,y,hole,diameter,undefined,undefined,undefined,true)) throw Error('failed support via');
    }
    if (!await eda.pcb_Document.save()) throw Error('failed to save fixture');
    return {Line:lines.length,Via:vias.length};`,{boardId,nets:supportNets,lines:copper.lines,vias:copper.vias});
}

export async function generateInput(folder) {
  const project=await createFixtureProject(folder,[],spec.outline);
  const result=await withFixtureSession(project,'lceda-pro','chatelectra-mcu-input',async({native,bridge})=>{
    const library=await nativeCall(native,populateBoard,{boardId:project.pcbId,parts,spec});
    await focus(native,project.pcbId,true);
    const read=await nativeCall(native,readDesign,project.pcbId);
    verifyDesign(read);
    const lockCounts=await installSupport(native,project.pcbId);
    await focus(native,project.pcbId,true);
    const saved=await nativeCall(native,readDesign,project.pcbId);
    verifyDesign(saved);
    assert.deepEqual(saved.ratlines.sort(),[...targetNets].sort(),'source must have exactly sixteen target ratlines');
    const bom = [['Designator','Manufacturer part','LCSC','Footprint','Purpose'],...parts.map(p => {
      const d = library[p.kind];
      return [p.ref,d.mpn,d.supplierId,d.footprint,p.role];
    })];
    await writeFile(path.join(folder,'bom.csv'),csv(bom));
    return {bridge,components:parts.length,netCount:saved.netNames.filter(Boolean).length,targets:targetNets,sourceRats:saved.ratlines,
      protectedCopper:lockCounts,library,netlistSha256:createHash('sha256').update(JSON.stringify(parts.map(p=>[p.ref,p.pins]))).digest('hex')};
  });
  const manifest={...project,...result};
  await writeFile(path.join(folder,'case-input.json'),JSON.stringify(manifest,null,2)+'\n');
  return manifest;
}

async function main() {
  const {values} = parseArgs({options:{export:{type:'string'}, help:{type:'boolean',short:'h'}}});
  if (values.help) return console.log('node extension/scripts/mcu-2l.mjs --export <new directory>');
  if (!values.export) throw Error('--export <new directory> required');
  const folder=path.resolve(values.export);
  await mkdir(folder);
  console.log(JSON.stringify(await generateInput(folder),null,2));
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  main().catch(error=>{console.error(error);process.exitCode=1;});
}
