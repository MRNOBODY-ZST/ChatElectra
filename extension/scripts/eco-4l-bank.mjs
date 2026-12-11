import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { createFixtureProject } from './fixture-project.mjs';
import { withFixtureSession, focus } from './routing-benchmark.mjs';
import { drawBankGroups, populateBankBoard } from './eco-4l-bank-host.mjs';
import { bank, groups, parts, netNames, contract } from './eco-4l-bank-design.mjs';
import { netlistSignature } from './eco-4l-link.mjs';
import { readInterface } from './eco-4l-board.mjs';
import { verifyMove, verifyReplacement, copperGraph } from './eco-4l-verify.mjs';
import { captureSnapshot, compareSnapshots } from '../../.agents/skills/review-route-copy/scripts/drc-snapshot.mjs';

async function askEco(session,boardId,alternate,feedback,provider) {
  const script=fileURLToPath(new URL('./eco-4l-bank-model.py',import.meta.url));
  return new Promise((resolve,reject)=>{
    execFile('python',[script,session,boardId,alternate.name,feedback,provider],{
      windowsHide:true,timeout:260000,encoding:'utf8',
      env:{...process.env,PYTHONIOENCODING:'utf8'}
    },(err,stdout)=>{
      if(err){
        try { err.modelRejection=JSON.parse(stdout).rejection; } catch { /* Process ended before a decision. */ }
        reject(err);return;
      }
      try{resolve(JSON.parse(stdout));}catch(e){reject(e);}
    });
  });
}

function checkAnswer(answer,boardId,source,alternate) {
  assert.equal(answer.boardId,boardId);
  assert.deepEqual(answer.nets.toSorted(),contract.targetNets.toSorted());
  assert.deepEqual(answer.moves.map(m=>m.ref).sort(),contract.allowedComponents.toSorted());
  for(const move of answer.moves){
    const c=source.components.find(c=>c.ref===move.ref);
    assert.deepEqual([move.id,move.x,move.y,move.rotation],[c.id,c.x+alternate.dx,c.y+alternate.dy,c.angle],move.ref);
  }
}

async function chooseEco(session,boardId,alternate,source,{provider,persist}) {
  let feedback='';
  const rejected=[];
  for (let i=1;i<=2;i++) {
    let decision;
    try {
      decision=await askEco(session,boardId,alternate,feedback,provider);
      checkAnswer(decision.answer,boardId,source,alternate);
      return {...decision,rejected};
    } catch (error) {
      const detail=decision ? String(error.message).slice(0,600) : error.modelRejection || 'Model CLI or MCP evidence check failed';
      feedback='只调用一次给定位号的布局只读工具，然后以 JSON 给出四个网名和三个器件的绝对位姿。';
      rejected.push({attempt:i,detail,decision});
      await persist('rejected-'+alternate.name+'-'+i,rejected.at(-1));
      if(i===2)throw error;
    }
  }
}

const {values}=parseArgs({options:{export:{type:'string'},source:{type:'boolean'},model:{type:'boolean'},harness:{type:'string'},help:{type:'boolean',short:'h'}}});
if(values.help || !values.export){
  console.log('node extension/scripts/eco-4l-bank.mjs --export NEW_DIRECTORY [--source | --model | --harness codex|claude]');
  if(!values.help)process.exitCode=1;
} else {
  if(values.source && (values.model || values.harness))throw Error('model harness needs an ECO write run');
  if(values.harness && !['codex','claude'].includes(values.harness))throw Error('--harness must be codex or claude');
  if(values.model && values.harness && values.harness!=='codex')throw Error('--model and non-Codex --harness are mutually exclusive');
  const provider=values.harness || (values.model?'codex':null);
  const dir=path.resolve(values.export);
  await mkdir(dir);
  const project=await createFixtureProject(dir,[],bank.board);
  const {profile}=JSON.parse(await readFile(project.projectPath));
  const sheetId=Object.keys(profile.sheets)[0],schId=Object.keys(profile.schematics)[0];
  const digest=data=>createHash('sha256').update(JSON.stringify(data)).digest('hex');
  async function evaluate({native,invoke,session,bridge}) {
    const host=(fn,args)=>native('return await ('+fn.toString()+')(__CLI__.args);',args);
    const call=(name,args)=>invoke('return await external.chatElectra.'+name+'(__CLI__.args);',args);
    const allContract={...contract,targetNets:netNames};
    const onBoard=(fn,boardId)=>native('return await ('+fn.toString()+')(__CLI__.args.boardId,__CLI__.args.contract);',{boardId,contract:allContract});
    const persist=async(name,data)=>writeFile(path.join(dir,name+'.json'),JSON.stringify(data,null,2)+'\n',{flag:'wx'});
    const capturePcb=async(boardId,name,region)=>{
      const result=await call('captureBoard',{boardId,region});
      assert.equal(result.boardId,boardId);
      assert.equal(result.image.mimeType,'image/png');
      const bytes=Buffer.from(result.image.base64,'base64');
      assert.equal(bytes.length,result.image.byteLength);
      await writeFile(path.join(dir,name+'.png'),bytes,{flag:'wx'});
    };
    const viaState=()=>native('return (await eda.pcb_PrimitiveVia.getAll()).map(v=>[v.getState_PrimitiveId(),v.getState_Net(),v.getState_X(),v.getState_Y(),v.getState_PrimitiveLock()]).sort();');
    const uartWindow={left:15,bottom:115,right:1420,top:670};
    await focus(native,sheetId);
    for (let i=0;i<groups.length;i+=3) await host(drawBankGroups,{sheetId,groups:groups.slice(i,i+3)});
    await focus(native,sheetId,true);
    const readNetlist=kind=>native("const raw=await eda."+kind+".getNetlist('JLCEDA');"
      +"const variants=(Array.isArray(raw)?raw:[raw]).map(s=>("+netlistSignature.toString()+")(JSON.parse(s)));"
      +"if(!variants.length||variants.some(result=>JSON.stringify(result)!==JSON.stringify(variants[0])))throw Error('ambiguous host netlist sources');"
      +"return variants[0];");
    const sch=await readNetlist('sch_Netlist');
    const schImage=await native(`const tab=(await eda.dmt_SelectControl.getCurrentDocumentInfo()).tabId;
      if(!await eda.dmt_EditorControl.zoomToRegion(35,1040,880,100,tab))throw Error('schematic viewport');
      const blob=await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tab);
      if(blob?.type!=='image/png')throw Error('schematic image unavailable');
      return await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=reject;reader.readAsDataURL(blob);});`);
    await writeFile(path.join(dir,'schematic.png'),Buffer.from(schImage,'base64'),{flag:'wx'});
    const schDrc=await native('return await eda.sch_Drc.check(true,false,true);');
    await persist('schematic-readback',{sch,schDrc});
    assert.equal(sch.length,parts.length);
    for(const p of parts){
      const item=sch.find(c=>c.ref===p.ref);
      assert.ok(item?.uid,p.ref);
      assert.deepEqual(item.pins,p.nets.map((net,i)=>[String(i+1),net]),p.ref);
    }
    assert.equal(new Set(sch.map(c=>c.uid)).size,parts.length);
    await focus(native,project.pcbId);
    assert.equal(await native('return await eda.pcb_Document.importChanges(__CLI__.args.schId,true);',{schId}),true);
    const identities=await host(populateBankBoard,{boardId:project.pcbId,groups,reference:contract.reference,protectedPair:contract.protectedPair});
    await focus(native,project.pcbId,true);
    const pcbNetlist=()=>readNetlist('pcb_Net');
    assert.deepEqual(await pcbNetlist(),sch);
    const source=await onBoard(readInterface,project.pcbId);
    const baseline=await captureSnapshot(call,session,project.pcbId);
    const signalGraphs=netNames.filter(n=>n!=='GND').map(n=>copperGraph(n,source));
    const vias=await viaState();
    assert.equal(vias.length,4);assert.ok(vias.every(v=>v[1]==='GND' && v[4]===true));
    const sourceReport={fixture:bank.title,bridge,sourceBoardId:project.pcbId,sheetId,schematicId:schId,partCount:sch.length,
      terminalCount:sch.reduce((sum,p)=>sum+p.pins.length,0),netCount:netNames.length,mappedEndpointDigest:digest(sch),
      schematicDrc:schDrc,groundVias:vias,pcbDrc:baseline,sourceGeometryDigest:digest(source),copperGraphs:signalGraphs,
      layers:source.stack,plane:source.fills,pair:source.pairs,ratlines:source.ratlines};
    await persist('source-readback',sourceReport);
    assert.equal(baseline.failedItems,0);
    assert.equal(baseline.state,'passed',JSON.stringify(baseline.violations));
    assert.ok(signalGraphs.every(g=>g.status==='single-chain'));
    assert.ok(Object.values(source.ratlines).every(n=>n===0));
    assert.deepEqual(source.activeCopper,[1,2,15,16]);
    assert.deepEqual(source.stack.filter(l=>l.kind==='copper').map(l=>l.layerId),[1,15,16,2]);
    assert.deepEqual(source.pairs,[{name:contract.protectedPair.name,positiveNet:'REF_P',negativeNet:'REF_N'}]);
    assert.equal(source.fills.length,1);assert.deepEqual(source.fills.map(f=>[f.net,f.layer,f.locked,f.outline]),[['GND',15,true,['R',...contract.reference.rect,0,0]]]);
    assert.ok(source.lines.filter(l=>['REF_P','REF_N','GND'].includes(l.net)).every(l=>l.locked));
    assert.ok(Array.isArray(schDrc) && schDrc.length===0,'schematic DRC '+JSON.stringify(schDrc));
    await capturePcb(project.pcbId,'source-board',{left:-120,bottom:-120,right:3320,top:4020});
    await capturePcb(project.pcbId,'source-uart',uartWindow);
    const variants=[];
    if (!values.source) {
      assert.equal(await native('return await eda.pcb_Document.save();'),true);await focus(native,project.pcbId,true);
      const ctx={call,native,session,onBoard};
      for(const alternate of bank.alternates){
        await focus(native,project.pcbId);
        const started=performance.now();
        const modelDecision=provider ? await chooseEco(session,project.pcbId,alternate,source,{provider,persist}) : undefined;
        if (modelDecision) await persist('model-'+alternate.name, modelDecision);
        const chosen=modelDecision?.answer;
        const chosenContract=chosen?{...contract,targetNets:chosen.nets}:contract;
        const moves=chosen?chosen.moves.map(({id,x,y,rotation})=>({id,x,y,rotation})):parts.filter(p=>contract.allowedComponents.includes(p.ref)).map(p=>({id:identities[p.ref],x:p.x+alternate.dx,y:p.y+alternate.dy,rotation:p.angle}));
        const preview=await call('previewPlacement',{boardId:project.pcbId,moves});
        const placement=await call('applyPlacementCopy',{boardId:project.pcbId,previewId:preview.previewId,requestId:project.pcbId+'-'+alternate.name});
        assert.equal(placement.state,'completed',JSON.stringify(placement));
        const pid=placement.copyBoardId;
        await focus(native,pid,true);
        const placed=await onBoard(readInterface,pid);
        verifyMove(source,placed,alternate,contract);
        const placedDrc=await captureSnapshot(call,session,pid);
        assert.ok(contract.targetNets.some(net=>placed.ratlines[net]>0));
        const replacement=await verifyReplacement(ctx,pid,placed,baseline,source,chosenContract);
        await focus(native,replacement.copyId);assert.deepEqual(await pcbNetlist(),sch);
        assert.deepEqual(await viaState(),vias);
        await capturePcb(replacement.copyId,alternate.name,uartWindow);
        await focus(native,project.pcbId);assert.deepEqual(await onBoard(readInterface,project.pcbId),source);
        const copperCoordinates=[...source.lines.filter(l=>contract.targetNets.includes(l.net)).map(l=>l.xy),
          ...replacement.paths.flatMap(p=>p.points.map(point=>[point.x,point.y]))].flat();
        const xs=copperCoordinates.filter((_,i)=>i%2===0),ys=copperCoordinates.filter((_,i)=>i%2===1);
        variants.push({alternate,decision:chosen?provider:'fixture-input',modelDecision,moves,elapsedMs:Math.round(performance.now()-started),
          newVias:0,changedCopperCenterlineBoundsMil:{left:Math.min(...xs),right:Math.max(...xs),bottom:Math.min(...ys),top:Math.max(...ys)},
          placementBoardId:pid,placedDrc:compareSnapshots(baseline,placedDrc),replacement});
      }
    }
    return { ...sourceReport,variants };
  }
  try {
    const report=await withFixtureSession(project,'lceda-pro','chatelectra-interface-bank',evaluate);
    await writeFile(path.join(dir,'bank-report.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
    console.log(JSON.stringify({...project,partCount:report.partCount,nets:report.netCount,variants:report.variants.map(v=>v.replacement.copyId)}));
  }finally{await rm(path.join(dir,'invoke.js'),{force:true});}
}
