import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { setTimeout as delay } from 'node:timers/promises';
import { focus, violations } from './routing-benchmark.mjs';
import { readDesign } from './mcu-2l-design.mjs';

export const design = JSON.parse(await readFile(new URL('../../tests/cases/555-breather/board.json', import.meta.url), 'utf8'));

// The library footprint may use multiple pads with the same pin number.
export async function placeComponents({boardId, parts}) {
  if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('wrong 555 PCB');
  const existing = await eda.pcb_PrimitiveComponent.getAll();
  if (existing.length !== parts.length) throw Error('unexpected starting PCB population');
  for (const part of parts) {
    const [x,y,rotation] = part.pcb;
    const c = existing.find(element => element.getState_Designator() === part.ref);
    if (!c) throw Error('missing transferred component ' + part.ref);
    await c.setState_X(x).setState_Y(y).setState_Rotation(rotation).done();
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
    const seen = new Set();
    for (const pad of pins) {
      const num = pad.getState_PadNumber();
      const net = part.pins[num];
      if (!net) {
        if (pad.getState_Net()) throw Error('unexpected named pad ' + part.ref + '.' + num);
        continue;
      }
      seen.add(num);
      if (pad.getState_Net() !== net) throw Error('schematic-to-PCB mismatch ' + part.ref + '.' + num);
    }
    if (seen.size !== Object.keys(part.pins).length) throw Error(part.ref + ' footprint misses numbered pin: ' + [...seen]);
  }
  // Document both the battery connector and the mutually exclusive selector on the PCB.
  for (const [x, y, text] of [[70,440,'J2.1 +   J2.2 -'],[385,550,'1-2 CHARGE'],[570,455,'2-3 RUN']]) {
    if (!await eda.pcb_PrimitiveString.create(3,x,y,text,undefined,28,4)) throw Error('silkscreen legend');
  }
  if (!await eda.pcb_Document.save()) throw Error('555 PCB save failed');
}

export async function routeBoard({native,invoke}, boardId) {
  const nets = [...new Set(design.parts.flatMap(p => Object.values(p.pins)))].sort();
  const call = (name,args) => invoke('return await external.chatElectra.' + name + '(__CLI__.args);', args);
  const plan = await call('inspectBoard',{boardId});
  assert.equal(plan.boardId, boardId);
  const requestId = '555-r1-' + boardId;
  let job = await call('routeCopy',{boardId,nets,layers:[1,2],requestId});
  assert.ok(job.jobId && job.copyId,JSON.stringify(job));
  const until = Date.now() + 180000;
  while (['submitted','queued','running'].includes(job.state) && Date.now() < until) {
    await delay(450);
    job = await call('routeStatus',{jobId:job.jobId});
  }
  assert.equal(job.state,'completed',JSON.stringify(job));
  assert.equal((await call('saveRouteCopy',{jobId:job.jobId})).saved,true);
  await focus(native,job.copyId,true);
  const actual = await native('return await (' + readDesign.toString() + ')(__CLI__.args.boardId);',{boardId:job.copyId});
  assert.equal(actual.components.length,design.parts.length);
  for (const part of design.parts) {
    const c = actual.components.find(p => p.ref === part.ref);
    assert.ok(c,part.ref);
    for (const [pin, net] of Object.entries(part.pins)) {
      const found = c.pins.filter(p => p.num === pin);
      assert.ok(found.length && found.every(p => p.net === net),part.ref + '.' + pin);
    }
  }
  const drc = (await violations(invoke,job.copyId)).map(JSON.parse);
  return {boardId:job.copyId,sourceBoardId:boardId,requestId,nets,ratlines:actual.ratlines,drc,
    pads:actual.components.flatMap(c=>c.pins.map(p=>[c.ref,p.num,p.net])),
    copper:await native('return {tracks:(await eda.pcb_PrimitiveLine.getAll()).length,vias:(await eda.pcb_PrimitiveVia.getAll()).length};')};
}
