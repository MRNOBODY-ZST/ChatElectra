import { readFile,writeFile } from 'node:fs/promises';
import { performance } from 'node:perf_hooks';
import { createHash } from 'node:crypto';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { connect,initialize,invokeExternal } from '../extension/scripts/official-mcp.mjs';
import { runCli } from '../extension/scripts/fixture-project.mjs';
import { activateBridge,focus,violations,newlyIntroduced } from '../extension/scripts/routing-benchmark.mjs';
import { applySelectedNet,planSelectedNet } from '../extension/scripts/plan-selected-net.mjs';
import { projectBottomTrackRow } from './eagle-track.mjs';
import { nativeRecords } from './native-records.mjs';

const config=JSON.parse(await readFile(process.argv[2],'utf8'));
// Only the imported project opened by the parent of this subprocess is in scope.
const relative=path.relative(tmpdir(),config.directory);
if(relative.startsWith('..')||path.isAbsolute(relative)||!relative.startsWith('ce-holdout-native-')) throw Error('unexpected fixture path');
const client=connect('lceda-pro',45000);
const native=async(code,args={})=>{
  const f=path.join(config.directory,'readback.js');
  await writeFile(f,code);
  return runCli('lceda-pro','invoke','--session',config.session,'--code-file',f,'--args',JSON.stringify(args),'--timeout','45000');
};
const invoke=(code,args={})=>invokeExternal(client,config.session,45000,code,args);
const call=(method,args)=>invoke('return await external.chatElectra.'+method+'(__CLI__.args);',args);
const clock=performance.now();
const canonical=o=>JSON.stringify(o,(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)
  ?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
const sha=value=>createHash('sha256').update(canonical(value)).digest('hex');

async function observe(id) {
  const nets=await call('inspectNet',{boardId:id,net:config.net,limit:100});
  if(nets.ratlines.hasMore||nets.ratlineCalculation!=='active')throw Error('incomplete ratsnest');
  const raw=await native('return await eda.sys_FileManager.getDocumentSource()');
  const records=nativeRecords(raw);
  const drc=await violations(invoke,id);
  return {rats:nets.ratlines.items.length,ratlines:nets.ratlines.items.map(r=>({start:r.start,end:r.end})),drc,records};
}
function addedLines(a,b){
  const changes=[],removed=[],added=[];
  for(const key of new Set([...a.keys(),...b.keys()])){
    if(canonical(a.get(key))===canonical(b.get(key)))continue;
    if(!b.has(key))removed.push(JSON.parse(key).type);
    else if(!a.has(key)&&JSON.parse(key).type==='LINE'&&b.get(key).netName===config.net)added.push(b.get(key));
    else changes.push(JSON.parse(key).type);
  }
  return {changedRecords:changes,removedRecords:removed,addedTargetLines:added};
}
function connects(lines,rat) {
  if(!rat||!lines.length)return false;
  const point=(x,y)=>[x,y].map(v=>Math.round(v*1000)).join(',');
  const root=point(rat.start.x,rat.start.y),end=point(rat.end.x,rat.end.y);
  const graph=new Map();
  for(const l of lines) {
    const a=point(l.startX,l.startY),b=point(l.endX,l.endY);
    (graph.get(a)??graph.set(a,[]).get(a)).push(b);
    (graph.get(b)??graph.set(b,[]).get(b)).push(a);
  }
  const seen=new Set([root]),stack=[root];
  while(stack.length){for(const n of graph.get(stack.pop())??[])if(!seen.has(n)){seen.add(n);stack.push(n);}}
  return seen.has(end);
}

async function routingLog() {
  return native(`return (await eda.sys_Log.sort()).map(entry=>({
    type:entry.type,message:String(entry.message).replace(/<[^>]*>/g,'').slice(0,350)
  })).slice(-30);`);
}

// Repair invalid imported rule fields in the disposable project. Apply the
// same translation before all three modes and verify every edit after reopen.
async function restoreImportedRules(id) {
  if(!config.sourceAnnulus)return {status:'not-applicable'};
  return native(`const {id,source}=__CLI__.args;
    if((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==id)throw Error('unexpected board for rule translation');
    const config=(await eda.pcb_Drc.getCurrentRuleConfiguration()).config;
    const changes=[];
    function update(section,key,rule,entry,path,field,value){
      if(!Number.isFinite(value)||value<=0)throw Error('invalid imported rule candidate');
      if(Math.abs(entry[field]-value)<1e-9)return;
      changes.push({path:['Physics',section,key,'form',...path,field],unit:rule.unit,previous:entry[field],value});
      entry[field]=value;
    }
    for(const section of ['Via Size','Track']){
      for(const [key,rule] of Object.entries(config.Physics[section])){
        const cls=source.classes[rule.isSetDefault?'default':key];
        const factor=rule.unit==='mm'?1:rule.unit==='mil'?0.0254:NaN;
        if(!cls||!Number.isFinite(factor))throw Error('unmapped class or rule unit: '+key);
        const f=rule.form;
        if(section==='Track'){
          for(const [layer,row] of Object.entries(f.data)){
            if(row.defaultValue>0&&row.minValue>0)continue;
            const min=Math.max(source.minWidthMm,cls.classWidthMm)/factor;
            const nominal=cls.nominalCandidateMm/factor;
            if(!(min>0&&nominal>=min-1e-9&&nominal<=row.maxValue+1e-9))throw Error('no source-compatible track candidate: '+key);
            if(!row.minValue)update(section,key,rule,row,['data',layer],'minValue',min);
            if(!row.defaultValue)update(section,key,rule,row,['data',layer],'defaultValue',nominal);
          }
        }else{
          for(const kind of ['Min','Default']){
            const outer='viaOuterdiameter'+kind,inner='viaInnerdiameter'+kind;
            if(f[outer]>f[inner]&&f[inner]>0)continue;
            if(f[outer]!==0 && Math.abs(f[outer]*factor-cls.classDrillMm)>1e-7)throw Error('unmapped invalid via size');
            const min=Math.max(source.minDrillMm,cls.classDrillMm);
            const drill=kind==='Min'?min:Math.max(min,f[inner]*factor);
            const ring=Math.min(source.maxMm,Math.max(source.minMm,source.fraction*drill));
            const diameter=(drill+2*ring)/factor;
            if(diameter>f.viaOuterdiameterMax||drill/factor>f.viaInnerdiameterMax)throw Error('via exceeds imported maximum');
            update(section,key,rule,f,[],inner,drill/factor);
            update(section,key,rule,f,[],outer,diameter);
          }
        }
      }
    }
    let bottomProjection, expectedTrackForms;
    const {net,layer}=__CLI__.args;
    if(layer===2&&source.outerLayersOnly&&source.targetUsesDefaultClass){
      const [layers,regions,assignments]=await Promise.all([eda.pcb_Layer.getAllLayers(),eda.pcb_PrimitiveRegion.getAll(),eda.pcb_Drc.getNetRules()]);
      bottomProjection=(${projectBottomTrackRow.toString()})({source,net,layer,layers,regions,assignments,
        host:eda.sys_Environment.getEditorCurrentVersion(),tracks:config.Physics.Track});
      if(bottomProjection){
        const {key,row}=bottomProjection;
        config.Physics.Track[key].form.data[String(layer)]=row;
        for(const [field,value] of Object.entries(row)){
          changes.push({path:['Physics','Track',key,'form','data',String(layer),field],unit:'mm',previous:null,value});
        }
        expectedTrackForms=Object.fromEntries(Object.entries(config.Physics.Track).map(([k,r])=>[k,r.form]));
      }
    }
    if(changes.length&&!await eda.pcb_Drc.overwriteCurrentRuleConfiguration(config))throw Error('source rule translation rejected');
    return {status:changes.length?'translated':'unchanged',changes,source,bottomProjection,expectedTrackForms};`,
      {id,source:config.sourceAnnulus,net:config.net,layer:config.layer});
}
async function routingEvidence(job,prior) {
  if(!job.copyId)return {};
  const evidence=await native(`const {id,net,jobId}=__CLI__.args;
    if((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==id)
      return {activeCopy:false};
    const rats=await eda.pcb_Document.getRatlines({net,limit:100});
    const snapshot=jobId?await eda.pcb_Document.getAutoJobLog(jobId):null;
    const pads=(await eda.pcb_PrimitivePad.getAll()).filter(p=>p.getState_Net()===net);
    const lines=await eda.pcb_PrimitiveLine.getAll(net);
    const rules=await eda.pcb_Drc.getCurrentRuleConfiguration();
    return {activeCopy:true,ratlines:rats.items.length,hasMoreRatlines:rats.hasMore,
      padCount:pads.length,lineCount:lines.length,ratlineStatus:await eda.pcb_Document.getCalculatingRatlineStatus(),
      viaRules:rules.config?.Physics?.['Via Size'],
      engineMessages:snapshot?.logs?.slice(-8).map(l=>({message:String(l.message).slice(0,500),level:l.level})),
      engineProgress:snapshot?.progress};`,{id:job.copyId,net:config.net,jobId:job.jobId});
  const seen=new Set(prior.map(canonical));
  return {...evidence,newEditorMessages:(await routingLog()).filter(m=>!seen.has(canonical(m)))};
}
async function verifySavedCopy(result,before,rat,copyBoardId) {
  await focus(native,copyBoardId,true);
  const after=await observe(copyBoardId);
  const diff=addedLines(before.records,after.records);
  const introduced=newlyIntroduced(before.drc,after.drc);
  // The ground truth geometry is consulted by the separate evaluator outside
  // this process. Here verify independently that the hole is physically bridged.
  return {...result,status:'observed',copyBoardId,reopenedRats:after.rats,afterDrc:after.drc.length,
    introducedViolations:introduced,actualRatline:rat,actualCopper:diff.addedTargetLines,
    changedOtherTypes:diff.changedRecords,removedTypes:diff.removedRecords,
    reopenedConnected:after.rats===0 && connects(diff.addedTargetLines,rat),
    protectedRecords:!diff.changedRecords.length&&!diff.removedRecords.length,
    sourceDesignHash:sha([...before.records].sort()),postDesignHash:sha([...after.records].sort())};
}

async function attempt() {
  await initialize(client,'chatelectra-six-board-native-baseline');
  let boards;
  for(let i=0;i<50&&!boards?.length;i++){
    boards=await native('return await eda.dmt_Pcb.getAllPcbsInfo()');
    if(!boards?.length)await new Promise(resolve=>setTimeout(resolve,300));
  }
  if(boards?.length!==1)throw Error('expected one imported PCB');
  const id=boards[0].uuid;
  await focus(native,id);
  if (config.controlReopen) {
    if (config.controlReopen !== id) throw Error('unexpected PCB on fresh-process readback');
    const bridge = await activateBridge(invoke,native);
    await call('inspectBoard',{boardId:id,limit:1});
    const {stage} = await import('./bmp280-fill-control.mjs');
    const observed=await observe(id), read=await stage(native,id,observed);
    if (config.captureLineId) {
      const {captureCopper}=await import('./bmp280-export-copper.mjs');
      const capture=await captureCopper({native,id,lineId:config.captureLineId,traceNet:config.net,pourNet:'GND',
        records:observed.records,read});
      if(!capture.boardOutlineRecords.length) throw Error('missing source outline registration');
      if(sha([...(await observe(id)).records].sort())!==read.normalizedRecordSha256)
        throw Error('saved source changed while exporting copper evidence');
      return {status:'diagnostic',bridge,read,capture};
    }
    return {status:'diagnostic',bridge,read};
  }
  // Board-only EAGLE/KiCad import creates a PCB with no Board/schematic parent.
  // Attach it to an empty schematic only in this disposable local project,
  // without importing schematic changes or regenerating any PCB primitives.
  const adapter=await native(`const id=__CLI__.args.id;
    const sch=await eda.dmt_Schematic.createSchematic();
    const page=sch&&await eda.dmt_Schematic.createSchematicPage(sch);
    const board=page&&await eda.dmt_Board.createBoard(sch,id);
    if(!board)throw Error('cannot attach imported PCB to disposable Board hierarchy');
    return {board,createdEmptySchematic:!!sch,createdEmptyPage:!!page};`,{id});
  await focus(native,id);
  adapter.ruleTranslation=await restoreImportedRules(id);
  if(!await native('return await eda.pcb_Document.save()'))throw Error('source save failed');
  await focus(native,id,true);
  const bridge=await activateBridge(invoke,native);
  if(adapter.ruleTranslation.status==='translated'){
    const readback=await native(`const config=(await eda.pcb_Drc.getCurrentRuleConfiguration()).config;
      const forms=__CLI__.args.expectedTrackForms;
      const actual=Object.fromEntries(Object.entries(config.Physics.Track).map(([k,r])=>[k,r.form]));
      const mismatches=[];
      function compare(a,b,path){
        if(a===b||typeof a==='number'&&Number.isFinite(b)&&Math.abs(a-b)<=1e-8)return;
        if(a&&b&&typeof a==='object'&&typeof b==='object'){
          for(const key of new Set([...Object.keys(a),...Object.keys(b)]))compare(a[key],b[key],[...path,key]);
        }else if(mismatches.length<12)mismatches.push({path,expected:a,observed:b});
      }
      if(forms)compare(forms,actual,[]);
      const matched=__CLI__.args.changes.every(c=>{
        const n=c.path.reduce((obj,k)=>obj?.[k],config);
        return Number.isFinite(n)&&Math.abs(n-c.value)<1e-6&&config[c.path[0]][c.path[1]][c.path[2]].unit===c.unit;
      });
      return {matched,mismatches,trackForms:forms?actual:undefined};`,
      {changes:adapter.ruleTranslation.changes,expectedTrackForms:adapter.ruleTranslation.expectedTrackForms});
    if(!readback.matched||readback.mismatches.length)throw Error('reopened rules differ '+JSON.stringify(readback.mismatches));
    if(readback.trackForms)adapter.ruleTranslation.reopenedTrackForms=readback.trackForms;
    adapter.ruleTranslation.checkedAfterReopen=true;
  }
  await call('inspectBoard',{boardId:id,limit:1});
  const before=await observe(id), rat=before.ratlines[0];
  const result={mode:config.mode,bridge,adapter,sourceBoardId:id,beforeRatlines:before.rats,beforeDrc:before.drc.length};
  if (config.preparedHierarchyOnly) return {...result,status:'prepared'};
  if (config.controlArm) {
    const {runControl} = await import('./bmp280-fill-control.mjs');
    return {...result,...await runControl({native,id,observe,before,arm:config.controlArm})};
  }
  if(config.mode==='R1-deterministic'||config.mode==='R2-harness'){
    // Observed ratsnest supplies the endpoints. The hidden reference segment is
    // never handed to the planner. The scope is the target/source board area.
    const span=rat?[rat.start,rat.end]:[...before.records].flatMap(([header,row])=>
      JSON.parse(header).type==='LINE'&&row.netName===config.net
        ?[{x:row.startX,y:row.startY},{x:row.endX,y:row.endY}]:[]);
    if(!span.length) return {...result,status:'unsupported',reason:'no-target-copper-or-ratline-bounds'};
    const xs=span.map(p=>p.x),ys=span.map(p=>p.y);
    const bounds={left:Math.min(...xs)-50,right:Math.max(...xs)+50,bottom:Math.min(...ys)-50,top:Math.max(...ys)+50};
    if(config.mode==='R2-harness'){
      const binding=path.join(config.directory,'bound.json');
      await writeFile(binding,JSON.stringify({session:config.session,boardId:id,layer:config.layer,nets:[config.net],bounds}));
      const script=fileURLToPath(new URL('./model_holdout.py',import.meta.url));
      try {
        const child=await promisify(execFile)('python',[script,binding],{cwd:config.directory,timeout:110000,windowsHide:true,maxBuffer:2*1024*1024});
        const model=JSON.parse(child.stdout);
        const observation={...result,...model};
        return model.status==='saved-copy'
          ? await verifySavedCopy(observation,before,rat,model.copyBoardId) : observation;
      } catch (error) {
        const timeout=error.killed || /TimeoutExpired/.test(error.stderr || '');
        return {...result,status:timeout?'timeout':'failed',reason:timeout?'model-call-timeout':'model-process-error',
          modelExitCode:error.code??null,modelSignal:error.signal??null};
      }
    }
    const input={session:config.session,boardId:id,net:config.net,layer:config.layer,bounds,invoke};
    if (config.inspectRegionOnly) {
      const {observeRegionPlan} = await import('./planner-region-observation.mjs');
      const diagnostic = await observeRegionPlan(input, native, before.records);
      return {...result,status:'diagnostic',diagnostic};
    }
    const plan=await planSelectedNet(input);
    if (plan.ruleSources?.netScan || plan.courtyardGraphics) {
      result.plannerEvidence={
        ...(plan.ruleSources?.netScan ? {netScan:plan.ruleSources.netScan} : {}),
        ...(plan.blockerIds?.length ? {blockerIds:plan.blockerIds} : {}),
        ...(plan.directGapClearedLines ? {directGapClearedLines:plan.directGapClearedLines} : {}),
        ...(plan.courtyardGraphics ? {courtyardGraphics:plan.courtyardGraphics} : {})
      };
    }
    if(plan.status!=='planned'){
      return {...result,status:plan.status==='unsupported'?'unsupported':'failed',plannerStatus:plan.status,reason:plan.reason,
        ...(plan.ruleIssue ? { ruleIssue:plan.ruleIssue } : {})};
    }
    const write=await applySelectedNet({...input,baselineId:plan.baselineId,requestId:'holdout-'+config.session});
    if(write.state!=='completed'||!write.saved||!write.copyId||write.copyId===id){
      return {...result,status:'failed',reason:'copy-not-saved',write};
    }
    return verifySavedCopy({...result,write},before,rat,write.copyId);
  }
  const opts={boardId:id,nets:[config.net],requestId:'holdout-'+id,layers:[config.layer],priority:'completion',cornerDegrees:45};
  const logBefore=await routingLog();
  let job=await call('routeCopy',opts);
  while(job.jobId&&!['completed','failed','canceled','unknown'].includes(job.state)){
    if(performance.now()-clock>=120000){
      const cancellation=await call('cancelRoute',{jobId:job.jobId});
      return {...result,status:'timeout',job,cancellation,copyObservation:await routingEvidence(job,logBefore)};
    }
    await new Promise(r=>setTimeout(r,300));job=await call('routeStatus',{jobId:job.jobId});
  }
  if(job.state!=='completed')return {...result,status:'failed',job,copyObservation:await routingEvidence(job,logBefore)};
  const save=await call('saveRouteCopy',{jobId:job.jobId});
  if(!save.saved)return {...result,status:'failed',reason:'copy-not-saved',job};
  return verifySavedCopy({...result,job,save},before,rat,job.copyId);
}
try {
  let result;
  try {
    result=await attempt();
  } catch (error) {
    const timeout=/timed? ?out|timeout/i.test(error.message);
    result={mode:config.mode,status:timeout?'timeout':'failed',reason:'native-attempt-error',
      error:error.message.replaceAll(config.directory,'<fixture>').slice(0,800)};
  }
  result.wallSeconds=+(Math.floor(performance.now()-clock)/1000).toFixed(3);
  console.log(JSON.stringify(result));
} finally { await client.close(); }
