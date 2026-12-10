import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { createFixtureProject } from './fixture-project.mjs';
import { focus, withFixtureSession } from './routing-benchmark.mjs';
import { componentList, csv, populateBoard, readDesign, spec, supportNets, targetNets } from './mcu-2l-design.mjs';

const parts = componentList();
const nativeCall = (native,fn,value) => native('return await ('+fn.toString()+')(__CLI__.args.value);',{value});
const delay = ms => new Promise(resolve => setTimeout(resolve,ms));

function verifyDesign(read, moved = false) {
  assert.deepEqual(read.components.map(c=>c.ref).sort(),parts.map(p=>p.ref).sort());
  for (const planned of parts) {
    const actual=read.components.find(c=>c.ref===planned.ref);
    const pose = moved && planned.desired ? planned.desired : planned.at;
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

// Author the benchmark from a complete route, then mask the sixteen specified
// signal nets. This keeps the frozen input independent of native net filtering.
async function routeSupport(native, boardId) {
  const job = await native(`if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== __CLI__.args.id) throw Error('wrong PCB');
    return await eda.pcb_Document.startAutoRouting({RoutingNets:__CLI__.args.nets,layers:[1,2],optimization:1,existingPrimitiveMode:'keep'});`,
    {id:boardId,nets:[...supportNets,...targetNets]});
  assert.ok(job.jobId);
  let state;
  const deadline=Date.now()+180000;
  do {
    await delay(300);
    state=await native('return await eda.pcb_Document.getAutoJobStatus(__CLI__.args.id);',{id:job.jobId});
  } while (['submitted','queued','running'].includes(state?.state) && Date.now()<deadline);
  assert.equal(state?.state,'completed',JSON.stringify(state));
  return native(`if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== __CLI__.args.id) throw Error('wrong PCB');
    const counts={};
    for (const type of ['Line','Arc','Polyline','Via']) {
      const copper=(await eda['pcb_Primitive'+type].getAll()).filter(item=>type==='Via'||[1,2].includes(item.getState_Layer()));
      const masked=[];
      counts[type]=0;
      for (const item of copper) {
        if (__CLI__.args.mask.includes(item.getState_Net())) {masked.push(item.getState_PrimitiveId());continue;}
        if (!__CLI__.args.nets.includes(item.getState_Net())) throw Error('unexpected '+type+' on '+item.getState_Net());
        const update=item.toAsync();update.setState_PrimitiveLock(true);await update.done();
        counts[type]++;
      }
      if (masked.length) await eda['pcb_Primitive'+type].delete(masked);
    }
    if (!await eda.pcb_Document.save()) throw Error('failed to save locked support copper');
    return counts;`,{id:boardId,nets:supportNets,mask:targetNets});
}

export async function generateInput(folder) {
  const project=await createFixtureProject(folder,[],spec.outline);
  const result=await withFixtureSession(project,'lceda-pro','chatelectra-mcu-input',async({native,bridge})=>{
    const library=await nativeCall(native,populateBoard,{boardId:project.pcbId,parts,spec});
    await focus(native,project.pcbId,true);
    const read=await nativeCall(native,readDesign,project.pcbId);
    verifyDesign(read);
    const lockCounts=await routeSupport(native,project.pcbId);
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
