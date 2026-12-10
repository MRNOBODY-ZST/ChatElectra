import {readFile,stat} from 'node:fs/promises';
import {parseArgs} from 'node:util';
import path from 'node:path';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {design} from './555-board.mjs';
import {focus,violations,withFixtureSession} from './routing-benchmark.mjs';
import {netlistSignature} from './eco-4l-link.mjs';

const {values}=parseArgs({options:{project:{type:'string'},report:{type:'string'},help:{type:'boolean',short:'h'}}});
if (values.help || !values.project || !values.report) {
  console.log('node extension/scripts/555-reopen.mjs --project <extracted .eprj3> --report <archived run.json>');
  if (!values.help) process.exitCode=1;
} else {
  const projectPath=path.resolve(values.project);
  assert.ok((await stat(projectPath)).isFile());
  const proof=JSON.parse(await readFile(values.report,'utf8'));
  assert.equal(proof.case,design.id);
  const profile=JSON.parse(await readFile(projectPath,'utf8')).profile;
  assert.ok(profile.pcbs[proof.routed.boardId] && profile.sheets[proof.sheetId],
    'Select a fresh extraction of the project matching this report');
  const result=await withFixtureSession({projectPath,pcbId:proof.routed.boardId},'lceda-pro','chatelectra-555-reopen',async({native,invoke,bridge})=>{
    await focus(native,proof.sheetId);
    const sch=await native("return ("+netlistSignature.toString()+")(JSON.parse(await eda.sch_Netlist.getNetlist('JLCEDA')));");
    assert.deepEqual(sch,proof.schematic.identities);
    const erc=await native('return await eda.sch_Drc.check(true,false,true);');
    assert.deepEqual(erc,[]);
    await focus(native,proof.routed.boardId);
    const pcb=await native(`const result=[];
      for (const c of await eda.pcb_PrimitiveComponent.getAll()) {
        const pads=await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
        result.push({ref:c.getState_Designator(),uid:c.getState_UniqueId(),pins:pads.map(p=>[p.getState_PadNumber(),p.getState_Net()])});
      }
      const ratlines=await eda.pcb_Document.getRatlines({limit:500});
      if(ratlines.hasMore || (await eda.pcb_Document.getCalculatingRatlineStatus())!=='active')throw Error('incomplete ratline status');
      return {items:result,rats:ratlines.items.length,nets:await eda.pcb_Net.getAllNetsName(),
        tracks:(await eda.pcb_PrimitiveLine.getAll()).length,vias:(await eda.pcb_PrimitiveVia.getAll()).length};`);
    assert.equal(pcb.items.length,design.parts.length);
    for (const s of sch) {
      const c=pcb.items.find(p=>p.ref===s.ref);
      assert.equal(c?.uid,s.uid,s.ref);
      const unique=[...new Map(c.pins.filter(p=>p[1]).map(p=>[p[0],p])).values()].sort(([a],[b])=>a.localeCompare(b));
      assert.deepEqual(unique,s.pins,s.ref);
    }
    assert.deepEqual(pcb.nets.filter(Boolean).sort(),proof.routed.nets);
    assert.equal(pcb.rats,0);
    assert.deepEqual({tracks:pcb.tracks,vias:pcb.vias},proof.routed.copper);
    const drc=await violations(invoke,proof.routed.boardId);
    assert.deepEqual(drc,[]);
    return {case:proof.case,bridge,boardId:proof.routed.boardId,sheetId:proof.sheetId,pcbParts:pcb.items.length,
      nets:proof.routed.nets.length,terminals:sch.reduce((n,c)=>n+c.pins.length,0),erc:erc.length,ratlines:pcb.rats,
      drc:drc.length,tracks:pcb.tracks,vias:pcb.vias,
      schematicSha256:createHash('sha256').update(JSON.stringify(sch)).digest('hex')};
  });
  console.log(JSON.stringify(result,null,2));
}
