import assert from 'node:assert/strict';
import { readFile, writeFile } from 'node:fs/promises';
import { parseArgs } from 'node:util';
import { componentList, readDesign, targetNets } from './mcu-2l-design.mjs';
import { protectedRouteHash, routeAndReopen, verifyTargetCopper } from './mcu-2l-check.mjs';
import { focus, violations, withFixtureSession } from './routing-benchmark.mjs';

async function run(input) {
  return withFixtureSession(input,'lceda-pro','chatelectra-mcu-baselines',async({native,invoke,bridge})=>{
    const read=boardId=>native('return await ('+readDesign.toString()+')(__CLI__.args.boardId);',{boardId});
    const call=(name,args)=>invoke('return await external.chatElectra.'+name+'(__CLI__.args);',args);
    const source=await read(input.pcbId);
    assert.deepEqual(source.ratlines.sort(),[...targetNets].sort());
    const started=performance.now(), job=await routeAndReopen(call,native,input.pcbId,'native-default-'+input.pcbId);
    const nativeResult=await read(job.copyId);
    const drc=await violations(invoke,job.copyId);
    const copper=verifyTargetCopper(nativeResult);
    assert.equal(protectedRouteHash(nativeResult.raw),protectedRouteHash(source.raw));
    const parts=componentList();
    const series=parts.filter(p=>p.desired);
    const aligned=series.filter(p=>{
      const r=nativeResult.components.find(c=>c.ref===p.ref), a=r.pins.find(p=>p.num==='1'), b=r.pins.find(p=>p.num==='2');
      return r.at[1]===p.desired[1] && Math.abs(a.y-b.y)<0.001 && Math.abs(a.x-900)<Math.abs(b.x-900);
    });
    const nativeDefault={copyId:job.copyId,elapsedMs:Math.round(performance.now()-started),remainingRatlines:nativeResult.ratlines,
      targetCopper:copper,fullDrc:drc.map(JSON.parse),alignedSeries:aligned.map(p=>p.ref),sourceProtected:true,
      meetsTask:aligned.length===series.length && !drc.length && !nativeResult.ratlines.length};
    await focus(native,input.pcbId);
    const fixedStarted=performance.now();
    const moves=series.map(p=>({id:source.components.find(c=>c.ref===p.ref).id,x:p.desired[0],y:p.desired[1],rotation:p.desired[2]}));
    const preview=await call('previewPlacement',{boardId:input.pcbId,moves});
    const receipt=await call('applyPlacementCopy',{boardId:input.pcbId,previewId:preview.previewId,requestId:'fixed-columns-'+input.pcbId});
    assert.equal(receipt.state,'completed',JSON.stringify(receipt));
    await focus(native,receipt.copyBoardId,true);
    const fixedChecks=await violations(invoke,receipt.copyBoardId);
    const conflicts=fixedChecks.map(JSON.parse).filter(v=>!['No Connection','Netlist Error'].includes(v.kind));
    const fixedColumn={copyId:receipt.copyBoardId,offsetMil:0,conflicts,elapsedMs:Math.round(performance.now()-fixedStarted)};
    if (conflicts.length) fixedColumn.status='stopped-on-placement-drc';
    else {
      assert.ok(await native('return await eda.pcb_Document.save();'));
      await focus(native,receipt.copyBoardId,true);
      const fixedJob=await routeAndReopen(call,native,receipt.copyBoardId,'fixed-route-'+input.pcbId);
      const final=await read(fixedJob.copyId);
      fixedColumn.routedBoardId=fixedJob.copyId;
      fixedColumn.targetCopper=verifyTargetCopper(final);
      fixedColumn.fullDrc=(await violations(invoke,fixedJob.copyId)).map(JSON.parse);
      fixedColumn.status=final.ratlines.length||fixedColumn.fullDrc.length?'failed-final-inspection':'verified';
      fixedColumn.elapsedMs=Math.round(performance.now()-fixedStarted);
    }
    await focus(native,input.pcbId);
    const sourceAfter=await read(input.pcbId);
    assert.deepEqual(sourceAfter.ratlines.sort(),source.ratlines);
    assert.equal(protectedRouteHash(sourceAfter.raw),protectedRouteHash(source.raw));
    return {case:'mcu-2l',bridge,sourceBoardId:input.pcbId,nativeDefault,fixedColumn,sourceUnchanged:true};
  });
}

const {values}=parseArgs({ options:{input:{type:'string'},report:{type:'string'},help:{type:'boolean',short:'h'}} });
if (values.help) console.log('node extension/scripts/mcu-2l-baselines.mjs --input <case-input.json> --report <new.json>');
else {
  if (!values.input || !values.report) throw Error('--input and --report are required');
  const report=await run(JSON.parse(await readFile(values.input,'utf8')));
  await writeFile(values.report,JSON.stringify(report,null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify({native:report.nativeDefault.meetsTask,fixed:report.fixedColumn.status,report:values.report}));
}
