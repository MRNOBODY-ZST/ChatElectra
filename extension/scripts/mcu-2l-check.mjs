import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { appendFileSync } from 'node:fs';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import JSZip from 'jszip';
import { captureEvidence, designHash, edgeClearance, focus, newlyIntroduced, violations, withFixtureSession } from './routing-benchmark.mjs';
import { componentList, readDesign, spec, targetNets } from './mcu-2l-design.mjs';
import { verifyDesign } from './mcu-2l.mjs';
import { captureRegionSnapshot } from './board-snapshot.mjs';
import { assemblySnapshot } from './assembly-snapshot.mjs';

const parts=componentList();
const region={left:0,bottom:0,right:spec.outline.widthMil,top:spec.outline.heightMil};
const hash=b=>createHash('sha256').update(b).digest('hex');
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));

// Compare original coordinates, IDs and rule records while omitting editor
// identity / presentation records and only the explicitly allowed target copper.
export function protectedRouteHash(text) {
  const rows=[];
  for (const line of text.trim().split(/\r?\n/)) {
    const i=line.indexOf('||'), header=JSON.parse(line.slice(0,i)), data=JSON.parse(line.slice(i+2,line.endsWith('|')?-1:undefined));
    if (['DOCHEAD','META','PRIMITIVE'].includes(header.type)) continue;
    if (['LINE','VIA','ARC','POLYLINE'].includes(header.type) && targetNets.includes(data.netName) && !data.locked) continue;
    const stable = JSON.stringify([header.type,header.id,data],(_,v)=>v && typeof v==='object' && !Array.isArray(v)
      ? Object.fromEntries(Object.entries(v).sort(([a],[b])=>a.localeCompare(b))) : v);
    rows.push(stable);
  }
  return hash(rows.sort().join('\n'));
}

export function verifyTargetCopper(design) {
  const byNet = new Map(targetNets.map(net=>[net,[]]));
  for (const line of design.raw.trim().split(/\r?\n/)) {
    const i=line.indexOf('||'), h=JSON.parse(line.slice(0,i)), d=JSON.parse(line.slice(i+2,line.endsWith('|')?-1:undefined));
    if (!byNet.has(d?.netName)) continue;
    let object;
    if (h.type==='LINE') object={a:[d.startX,d.startY],b:[d.endX,d.endY],width:d.width,layer:d.layerId};
    if (h.type==='VIA') object={a:[d.centerX,d.centerY],b:[d.centerX,d.centerY],width:d.viaDiameter,layer:12};
    assert.ok(!['ARC','POLYLINE','FILL','POUR'].includes(h.type),'new conductor type requires geometry verification');
    if (object) byNet.get(d.netName).push(object);
  }
  const report=[];
  for (const [net,objects] of byNet) {
    const count=objects.length, vias=objects.filter(o=>o.layer===12).length;
    assert.ok(count>0,net);
    const lengthMil=objects.reduce((sum,o)=>sum+Math.hypot(o.a[0]-o.b[0],o.a[1]-o.b[1]),0);
    const endpoints=[];
    for (const c of design.components) for (const p of c.pins.filter(p=>p.net===net)) {
      const [kind,w,h]=p.shape;
      assert.ok(['OVAL','RECT','ROUNDRECT','ELLIPSE'].includes(kind) && w>0 && h>0,JSON.stringify(p.shape));
      const angle=(p.angle+(w<h?90:0))*Math.PI/180, half=Math.abs(w-h)/2;
      const dx=half*Math.cos(angle),dy=half*Math.sin(angle);
      // The inscribed capsule is also a conservative witness for rectangles.
      objects.push({a:[p.x-dx,p.y-dy],b:[p.x+dx,p.y+dy],width:Math.min(w,h),layer:p.layer});
      endpoints.push(c.ref+'.'+p.num);
    }
    assert.equal(endpoints.length,2,net);
    const stack=[0], reached=new Set([0]);
    while (stack.length) {
      const curr=objects[stack.pop()];
      for (let i=0;i<objects.length;i++) {
        const next=objects[i];
        if (reached.has(i) || (next.layer!==12 && curr.layer!==12 && curr.layer!==next.layer)) continue;
        if (edgeClearance(curr,next)>0.0001) continue;
        reached.add(i);stack.push(i);
      }
    }
    assert.equal(reached.size,objects.length,net+' actual copper is disconnected');
    report.push({net,endpoints,segments:count-vias,vias,lengthMil});
  }
  return report;
}

async function exportFiles(native,boardId,folder) {
  const files=await native(`if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== __CLI__.args.boardId) throw Error('wrong export PCB');
    const results={};
    for(const [name, get] of [
      ['gerber.zip',()=>eda.pcb_ManufactureData.getGerberFile('mcu-2l')],
      ['pick-and-place.csv',()=>eda.pcb_ManufactureData.getPickAndPlaceFile('mcu-2l','csv','mm')],
      ['eda-bom.csv',()=>eda.pcb_ManufactureData.getBomFile('mcu-2l','csv')]]){
      const file=await get();if(!file) throw Error('no export '+name);
      const bytes=new Uint8Array(await file.arrayBuffer());
      let binary='';for(let i=0;i<bytes.length;i+=16384) binary+=String.fromCharCode(...bytes.subarray(i,i+16384));
      results[name]=btoa(binary);
    }
    return results;`,{boardId});
  const exports={};
  for (const [name,encoded] of Object.entries(files)) {
    const data=Buffer.from(encoded,'base64');
    assert.ok(data.length>100);
    await writeFile(path.join(folder,name),data,{flag:'wx'});
    exports[name]={bytes:data.length,sha256:hash(data)};
    if (name.endsWith('.csv')) {
      const encoding=data[0]===0xff && data[1]===0xfe ? 'utf16le' : 'utf8';
      const rows=data.toString(encoding).replace(/^\uFEFF/,'').trim().split(/\r?\n/).map(line=>line.split('\t').map(value=>value.replace(/^"|"$/g,'')));
      const position=rows[0].indexOf('Designator');
      assert.ok(position>=0,name+' missing Designator column');
      const refs=rows.slice(1).flatMap(row=>row[position].split(',')).map(s=>s.trim());
      assert.deepEqual(refs.sort(),parts.map(p=>p.ref).sort(),name);
      exports[name].verifiedDesignators=refs.length;
    }
    if (name.endsWith('.zip')) {
      const zip=await JSZip.loadAsync(data);
      const entries=Object.values(zip.files).filter(f=>!f.dir).map(f=>f.name);
      assert.ok(entries.some(n=>/\.gtl$|toplayer/i.test(n)));
      assert.ok(entries.some(n=>/\.gbl$|bottomlayer/i.test(n)));
      assert.ok(entries.some(n=>/npth/i.test(n)) && entries.some(n=>/drill.*pth/i.test(n) && !/npth/i.test(n)));
      exports[name].entries=entries.sort();
    }
  }
  return exports;
}

export async function routeAndReopen(call,native,boardId,requestId,progress=()=>{}) {
  const started=performance.now();
  let job=await call('routeCopy',{boardId,nets:targetNets,layers:[1,2],requestId});
  assert.ok(job.copyId && job.jobId,JSON.stringify(job));
  progress('route-dispatched',{boardId,copyId:job.copyId,jobId:job.jobId});
  const active=()=>['queued','running','submitted'].includes(job.state);
  while(active() && performance.now()-started<120000) {
    await pause(400);job=await call('routeStatus',{jobId:job.jobId});
  }
  if (active()) {
    const cancel=await call('cancelRoute',{jobId:job.jobId});
    progress('route-budget-ended',{boardId,copyId:job.copyId,state:cancel.state,elapsedMs:Math.round(performance.now()-started)});
    throw Error('route budget reached: '+JSON.stringify(cancel));
  }
  progress('route-finished',{state:job.state,copyId:job.copyId,elapsedMs:Math.round(performance.now()-started)});
  assert.equal(job.state,'completed',JSON.stringify(job));
  const receipt=await call('saveRouteCopy',{jobId:job.jobId});
  assert.ok(receipt.saved);
  await focus(native,job.copyId,true);
  progress('route-copy-reopened',{boardId:job.copyId,saved:receipt.saved});
  return job;
}

export async function evaluate(input,folder,model,allowed=[0,45,-45,80,-80]) {
  const start=performance.now(),events=[];
  const progress=(stage,detail={})=>{
    const event={stage,atMs:Math.round(performance.now()-start),...detail};
    appendFileSync(path.join(folder,'progress.jsonl'),JSON.stringify(event)+'\n','utf8');
    console.error(JSON.stringify(event));
    events.push(event);
    return event.atMs;
  };
  progress('start',{sourceBoardId:input.pcbId,model:Boolean(model)});
  try { return await withFixtureSession(input,'lceda-pro','chatelectra-mcu-eco',async({invoke,native,bridge,ids})=>{
    const ready=progress('session-ready',{boardId:input.pcbId,bridge});
    const read=boardId=>native('return await ('+readDesign.toString()+')(__CLI__.args.boardId);',{boardId});
    const call=(name,args)=>invoke('return await external.chatElectra.'+name+'(__CLI__.args);',args);
    const board=await call('inspectBoard',{boardId:input.pcbId,limit:1});
    assert.equal(board.boardId,input.pcbId);
    const first=progress('board-confirmed',{boardId:board.boardId,counts:board.counts});
    const original=await read(input.pcbId), initialIds=await ids();
    const localSnapshot=await captureRegionSnapshot({invoke,boardId:input.pcbId,bounds:region});
    await writeFile(path.join(folder,'source-snapshot.json'),JSON.stringify(localSnapshot)+'\n',{flag:'wx'});
    verifyDesign(original);
    assert.deepEqual(original.ratlines.sort(),[...targetNets].sort());
    const drcBefore=await violations(invoke,input.pcbId);
    progress('source-checked',{objects:localSnapshot.objects.length,ratlines:original.ratlines.length,drc:drcBefore.length});
    const beforeImage=await captureEvidence(invoke,input.pcbId,path.join(folder,'before.png'),region);
    // Detailed DRC updates editor bookkeeping. Freeze that actual canvas before asking the host to copy it.
    assert.equal(await native('return await eda.pcb_Document.save();'),true);
    await focus(native,input.pcbId,true);
    const candidates=[], decisions=[];
    let placement;
    const began=performance.now();
    while (candidates.length < allowed.length) {
      const remaining=allowed.filter(value=>!candidates.some(c=>c.offsetMil===value));
      let offset=remaining[0];
      if (model) {
        const observation={sourceBoardId:input.pcbId,remaining,series:parts.filter(p=>p.desired).map(p=>({ref:p.ref,
          actual:p.at,nominal:p.desired})),tried:candidates.map(c=>({offsetMil:c.offsetMil,conflicts:c.conflicts}))};
        const provider=model===true?'codex':model;
        const proc=spawnSync('python',[fileURLToPath(new URL('./mcu-2l-model.py',import.meta.url)),'--provider',provider],{
          input:JSON.stringify(observation),encoding:'utf8',windowsHide:true,timeout:140000,env:{...process.env,PYTHONUTF8:'1'}});
        if (proc.error || proc.status!==0) throw Error('model decision failed: '+(proc.error?.message || proc.stderr));
        const decision=JSON.parse(proc.stdout);
        assert.equal(decision.provider,provider);
        assert.ok(remaining.includes(decision.offsetMil));
        decisions.push({observation,decision});
        offset=decision.offsetMil;
        progress('model-decided',{offsetMil:offset,provider});
      }
      await focus(native,input.pcbId);
      const moves=parts.filter(p=>p.desired).map(p=>({id:original.components.find(c=>c.ref===p.ref).id,
        x:p.desired[0]+offset,y:p.desired[1],rotation:p.desired[2]}));
      const preview=await call('previewPlacement',{boardId:input.pcbId,moves});
      const candidate=await call('applyPlacementCopy',{boardId:input.pcbId,previewId:preview.previewId,requestId:'layout-'+input.pcbId+'-'+offset});
      assert.equal(candidate.state,'completed',JSON.stringify(candidate));
      assert.ok(candidate.verified && candidate.confirmedIds.length===8);
      await focus(native,candidate.copyBoardId,true);
      const drcLayout=await violations(invoke,candidate.copyBoardId);
      const conflicts=drcLayout.filter(v=>!['No Connection','Netlist Error'].includes(JSON.parse(v).kind));
      candidates.push({offsetMil:offset,copyId:candidate.copyBoardId,conflicts:conflicts.map(JSON.parse)});
      progress('placement-checked',{offsetMil:offset,boardId:candidate.copyBoardId,conflicts:conflicts.length});
      if (!conflicts.length) {placement=candidate;break;}
    }
    assert.ok(placement,'no layout candidate meets board spacing: '+JSON.stringify(candidates));
    const offset=candidates.at(-1).offsetMil;
    const arranged=await read(placement.copyBoardId);
    verifyDesign(arranged,true,offset);
    for (const p of parts.filter(part=>part.desired)) {
      const r=arranged.components.find(c=>c.ref===p.ref);
      const inner=r.pins.find(pin=>pin.num==='1'), outer=r.pins.find(pin=>pin.num==='2');
      assert.ok(Math.abs(inner.x-900)<Math.abs(outer.x-900),'R.1 should face MCU '+p.ref);
      assert.ok(Math.abs(inner.y-outer.y)<0.001,'series pads must share their registered horizontal lane');
    }
    const protectedHash=protectedRouteHash(arranged.raw);
    const drcPlacement=await violations(invoke,placement.copyBoardId);
    const drcIntroducedByPlacement=newlyIntroduced(drcBefore,drcPlacement);
    // Geometry moves intentionally change the location of the 16 known opens.
    const unexpectedPlacement=drcIntroducedByPlacement.filter(v=>JSON.parse(v).kind !== 'No Connection');
    assert.equal(unexpectedPlacement.length,0,JSON.stringify(unexpectedPlacement));
    assert.equal(await native('return await eda.pcb_Document.save();'),true);
    await focus(native,placement.copyBoardId,true);
    const job=await routeAndReopen(call,native,placement.copyBoardId,'route-'+placement.copyBoardId,progress);
    const result=await read(job.copyId);verifyDesign(result,true,offset);
    assert.equal(protectedRouteHash(result.raw),protectedHash,'protected native records');
    const targetCopper=verifyTargetCopper(result);
    const drcAfter=await violations(invoke,job.copyId);
    const verified=progress('routed-board-checked',{boardId:job.copyId,ratlines:result.ratlines.length,drc:drcAfter.length});
    const afterImage=await captureEvidence(invoke,job.copyId,path.join(folder,'after.png'),region);
    const exports=await exportFiles(native,job.copyId,folder);
    const assembly=await assemblySnapshot(invoke,job.copyId);
    const assemblyFile=path.join(folder,'assembly-board.json');
    await writeFile(assemblyFile,JSON.stringify(assembly,null,2)+'\n',{flag:'wx'});
    const review=spawnSync('python',[fileURLToPath(new URL('../../companion/manufacturing.py',import.meta.url)),
      folder,'--bom',path.join(path.dirname(input.projectPath),'bom.csv'),'--board',assemblyFile],{encoding:'utf8',windowsHide:true});
    assert.equal(review.status,0,review.error?.message || review.stdout || review.stderr);
    const manufacturingReview=JSON.parse(review.stdout);
    assert.deepEqual(await ids(),[...initialIds,...candidates.map(c=>c.copyId),job.copyId].sort());
    await focus(native,input.pcbId);
    const sourceAfter=await read(input.pcbId);
    assert.deepEqual(sourceAfter.ratlines.sort(),original.ratlines);
    const sourceDesignHash=designHash(original.raw);
    assert.equal(designHash(sourceAfter.raw),sourceDesignHash);
    const finished=progress('exports-and-source-checked',{sourceBoardId:input.pcbId});
    return {fixture:'mcu-2l',bridge,sourceBoardId:input.pcbId,layoutBoardId:placement.copyBoardId,routedBoardId:job.copyId,
      timing:{clock:'performance.now',environment:{platform:process.platform,release:os.release(),cpu:os.cpus()[0]?.model,
        logicalCpus:os.availableParallelism(),memoryGiB:Math.round(os.totalmem()/2**30),node:process.version},
        coldSessionStartupMs:ready,readyToFirstBoardSummaryMs:first-ready,readyToReopenAndDrcMs:verified-ready,
        totalIncludingStartupAndExportsMs:finished,userWaitMs:0,events},
      verifiedRefs:parts.length,sourceRatlines:original.ratlines,remainingRatlines:result.ratlines,protectedHash,targetCopper,
      sourceUnchanged:true,sourceDesignHash,candidates,modelDecisions:model ? decisions : undefined,elapsedMs:Math.round(performance.now()-began),
      moved:parts.filter(p=>p.desired).map(p=>({ref:p.ref,from:p.at,to:[p.desired[0]+offset,p.desired[1],p.desired[2]]})),
      drcBefore:drcBefore.map(JSON.parse),drcAfter:drcAfter.map(JSON.parse),introducedViolations:newlyIntroduced(drcBefore,drcAfter).map(JSON.parse),
      beforeImage,afterImage,exports,manufacturingReview,engineeringDrcPassed:!result.ratlines.length && !drcAfter.length};
  }); } catch (error) {
    progress('failed',{reason:error.message});
    throw error;
  }
}

async function main() {
  const {values}=parseArgs({options:{input:{type:'string'},out:{type:'string'},model:{type:'boolean'},harness:{type:'string'},help:{type:'boolean',short:'h'}}});
  if (values.help) return console.log('node extension/scripts/mcu-2l-check.mjs --input <generated case-input.json> --out <new directory> [--model | --harness codex|claude]');
  if (values.harness!==undefined && !['codex','claude'].includes(values.harness)) throw Error('unknown placement harness');
  if (!values.input || !values.out) throw Error('需要生成的 --input 和结果 --out 目录');
  const input=JSON.parse(await readFile(values.input,'utf8')), folder=path.resolve(values.out);
  await mkdir(folder);
  const json=await evaluate(input,folder,values.harness ?? values.model);
  await writeFile(path.join(folder,'report.json'),JSON.stringify(json,null,2)+'\n');
  console.log(JSON.stringify({fixture:json.fixture,source:json.sourceBoardId,copy:json.routedBoardId,ratlines:json.remainingRatlines,
    drc:json.drcAfter,report:path.join(folder,'report.json')},null,2));
  if (!json.engineeringDrcPassed) process.exitCode=2;
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href===import.meta.url) {
  main().catch(error=>{console.error(error);process.exitCode=1;});
}
