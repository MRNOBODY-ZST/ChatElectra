import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { cp, mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { cpus, release, tmpdir } from 'node:os';
import path from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { designHash } from '../extension/scripts/routing-benchmark.mjs';
import { packagedBridge, pngBytes, setupBridge, withVisibleProject } from './probe-visible-navigation.mjs';

const root = fileURLToPath(new URL('../',import.meta.url));
const seed = 'ChatElectra-A-locate-2026-v1';
const scaleRatio = 40;
const sampleCount = 120;
const frameLimit = 4;
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const ms = start => Number((performance.now()-start).toFixed(4));
const point = b => [(b.left+b.right)/2,(b.bottom+b.top)/2];
const distance = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1]);
const disjoint = (a,b) => a.left>b.right || b.left>a.right || a.bottom>b.top || b.bottom>a.top;
const validBounds = b => b && [b.left,b.right,b.top,b.bottom].every(Number.isFinite) && b.left<b.right && b.bottom<b.top;

function sample(inventory) {
  assert.equal(new Set(inventory.map(r=>r.id)).size,inventory.length);
  assert.ok(inventory.length >= sampleCount);
  return inventory.map(r=>({...r,rank:sha(seed+'\0'+r.id)}))
    .sort((a,b)=>a.rank.localeCompare(b.rank) || a.id.localeCompare(b.id)).slice(0,sampleCount);
}

function quantiles(values) {
  const sorted = values.map(v=>v ?? Infinity).sort((a,b)=>a-b);
  const rank = p => {
    const value = sorted[Math.ceil(p*sorted.length)-1];
    return Number.isFinite(value) ? value : null;
  };
  return {p50Ms:rank(.5),p95Ms:rank(.95),p99Ms:rank(.99),maxMs:rank(1)};
}

// Decode only unique PNGs and do this after recording the client receive time.
const decoder = 'from PIL import Image\nimport io,hashlib,sys\nim=Image.open(io.BytesIO(sys.stdin.buffer.read())).convert("RGBA")\nprint(hashlib.sha256(im.tobytes()).hexdigest())';
function fingerprint(bytes,images) {
  const digest = sha(bytes);
  if (!Object.hasOwn(images,digest)) {
    const rgba = execFileSync('python',['-c',decoder],{input:bytes,windowsHide:true,encoding:'ascii'}).trim();
    assert.match(rgba,/^[a-f0-9]{64}$/);
    images[digest] = {width:bytes.readUInt32BE(16),height:bytes.readUInt32BE(20),bytes:bytes.length,rgba};
  }
  return digest;
}

async function measure(invoke,native,pkg,report,out) {
  const boardId = report.boardId;
  let ready = false;
  for (let i=0; i<50 && !ready; i++) {
    ready = await native('return (await eda.dmt_Pcb.getAllPcbsInfo())?.some(b=>b.uuid===__CLI__.args.boardId) ?? false;', {boardId});
    if (!ready) await delay(300);
  }
  assert.ok(ready);
  const {call,installed,evidence} = await setupBridge(invoke,native,pkg);
  report.bridge = evidence;
  const tree = await call('listProjectBoards');
  assert.ok(tree.pcbs.some(p=>p.boardId===boardId));
  const opened = await call('openProjectBoard',{projectId:tree.projectId,boardId});
  assert.equal(opened.boardId,boardId);
  report.projectId = tree.projectId;
  const board = await call('inspectBoard',{boardId,limit:100});
  assert.equal(board.projectId,tree.projectId);
  assert.equal(board.counts.components,25);
  assert.equal(board.counts.copperLayers,2);
  report.counts = board.counts;
  const box = {left:-100,bottom:-100,right:1900,top:1700};
  report.enumeration = {bbox:box,unit:'mil',pages:0};
  report.inventory = [];
  const seen = new Set();
  let cursor;
  do {
    const page = await call('inspectRegion',{boardId,bbox:box,limit:100,...(cursor?{cursor}:{})});
    assert.equal(page.boardId,boardId);
    report.inventory.push(...page.items.map(({id,type})=>({id,type})));
    report.enumeration.pages++;
    if (!page.hasMore) break;
    cursor = page.nextCursor;
    assert.ok(cursor && !seen.has(cursor));
    seen.add(cursor);
  } while (true);
  report.inventory.sort((a,b)=>a.id.localeCompare(b.id));
  const chosen = sample(report.inventory);
  const anchors = ['U1','J4','J5'].map(ref=>board.components.find(c=>c.designator===ref));
  assert.ok(anchors.every(Boolean));
  report.selectedId = anchors[0].id;
  const docGuard = 'const a=__CLI__.args; const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo(); if(doc?.uuid!==a.boardId || doc.tabId!==a.tabId) throw Error("wrong PCB or tab");';
  const context = {boardId,tabId:opened.tabId};
  const source = async () => designHash(await native(docGuard+'return await eda.sys_FileManager.getDocumentSource();',context));
  report.designBefore = await source();
  const ids = [...new Set([...chosen,...anchors].map(r=>r.id))];
  const centers = await native(docGuard+
    'const centers={}; for(const id of a.ids){const b=await eda.pcb_Primitive.getPrimitivesBBox([id]); if(b) centers[id]=[(b.minX+b.maxX)/2,(b.minY+b.maxY)/2];} return centers;', {...context,ids});
  assert.equal(await native(docGuard+'return await eda.pcb_SelectControl.doSelectPrimitives([a.id]);',{...context,id:report.selectedId}),true);
  const readSelection = async () => {
    const state = await call('inspectSelection',{boardId});
    assert.ok(state.boardId===boardId && !state.truncated && state.total===state.items.length);
    return state.items.map(x=>x.id);
  };
  assert.deepEqual(await readSelection(),[report.selectedId]);
  const capture = async (clock) => {
    const frame = await call('captureBoard',{boardId});
    const receivedMs = clock===undefined ? undefined : ms(clock);
    assert.equal(frame.boardId,boardId);
    const bytes = pngBytes(frame);
    return {digest:fingerprint(bytes,report.images),bytes,receivedMs};
  };
  const pixelKey = digest => report.images[digest].rgba;
  const reference = async center => {
    const bounds = await invoke(docGuard+'return await eda.dmt_EditorControl.zoomTo(a.x,a.y,a.scaleRatio,doc.tabId);',
      {...context,x:center[0],y:center[1],scaleRatio});
    assert.ok(validBounds(bounds));
    await delay(230);
    const first = await capture();
    await delay(120);
    const second = await capture();
    return {center,bounds,first:first.digest,second:second.digest};
  };
  report.controls = {};
  for (const c of anchors) {
    report.controls[c.id] = {ref:c.designator,...await reference(centers[c.id])};
  }
  for (const [i,target] of chosen.entries()) {
    const row = {id:target.id,type:target.type,frames:[]};
    report.samples.push(row);
    try {
      row.reference = await reference(centers[target.id]);
      // A target may share its center or an identical footprint pattern with another ID.
      // Choose a distant control with a distinct settled pixel image before starting its timer.
      const candidates = Object.entries(report.controls).filter(([,c])=>
        disjoint(c.bounds,row.reference.bounds) && pixelKey(c.second)!==pixelKey(row.reference.second));
      candidates.sort(([,a],[,b])=>distance(b.center,row.reference.center)-distance(a.center,row.reference.center));
      assert.ok(candidates.length,'no distinguishable disjoint control');
      const [controlId] = candidates[0];
      const start = await call('locateObject',{boardId,id:controlId,scaleRatio});
      assert.deepEqual(start.nativeViewportBounds,report.controls[controlId].bounds);
      await delay(130);
      const baseline = await capture();
      row.baseline = {controlId,frame:baseline.digest};
      const t = performance.now();
      try {
        row.response = await call('locateObject',{boardId,id:row.id,scaleRatio});
      } finally { row.locateMs = ms(t); }
      for (let n=0; n<frameLimit; n++) {
        const frame = await capture(t);
        row.frames.push({digest:frame.digest,receivedMs:frame.receivedMs});
        if (pixelKey(frame.digest)===pixelKey(row.reference.second)) {
          if (!i) {
            await writeFile(path.join(out,'baseline.png'),baseline.bytes,{flag:'wx'});
            await writeFile(path.join(out,'target.png'),frame.bytes,{flag:'wx'});
          }
          break;
        }
      }
    } catch(error) { row.error = error.message; }
    row.selection = await readSelection();
    if ((i+1)%20===0) console.log('Measured '+(i+1)+'/'+chosen.length+' targets');
  }
  report.designAfter = await source();
  if (installed) assert.deepEqual(await invoke('return await external.chatElectra.bridgeInfo();'),installed);
}

function summarize(r) {
  assert.equal(r.seed,seed);
  assert.equal(r.scaleRatio,scaleRatio);
  assert.equal(r.mode,'visible');
  assert.equal(r.bridge.version,'0.7.0');
  assert.ok(r.closedOwnedWindow && r.diskBefore===r.sourceDiskAfter && r.diskBefore===r.copyDiskAfter && r.designBefore===r.designAfter);
  const chosen = sample(r.inventory);
  assert.equal(r.samples.length,sampleCount);
  const replies=[], frames=[];
  let preserved=0;
  const isSame = (a,b) => {
    const x=r.images[a],y=r.images[b];
    assert.ok(x && y);
    return x.width===y.width && x.height===y.height && x.rgba===y.rgba;
  };
  for (const [i,row] of r.samples.entries()) {
    assert.equal(row.id,chosen[i].id);
    assert.equal(row.type,chosen[i].type);
    const {reference,baseline,response} = row;
    if (row.locateMs!==undefined) assert.ok(Number.isFinite(row.locateMs) && row.locateMs>0);
    const located = response?.located===true && response?.boardId===r.boardId && response?.id===row.id &&
      validBounds(response?.nativeViewportBounds);
    replies.push(located ? row.locateMs : null);
    if (JSON.stringify(row.selection)===JSON.stringify([r.selectedId])) preserved++;
    const control=r.controls[baseline?.controlId];
    let verified=false;
    if (located && reference && control) {
      // On LCEDA 4.1.128, zoomTo bounds use 10 mil per viewport unit. Cross-check both axes.
      const center=point(response.nativeViewportBounds).map(x=>x*10);
      const geometry = distance(center,reference.center)<0.01 &&
        ['left','right','top','bottom'].every(k=>Math.abs(response.nativeViewportBounds[k]-reference.bounds[k])<1e-7);
      verified = geometry && disjoint(reference.bounds,control.bounds) &&
        isSame(control.first,control.second) && isSame(baseline.frame,control.second) &&
        isSame(reference.first,reference.second) && !isSame(baseline.frame,reference.second);
    }
    let first=null, previous=row.locateMs;
    assert.ok(row.frames.length<=frameLimit);
    for (const frame of row.frames) {
      assert.ok(Number.isFinite(frame.receivedMs) && frame.receivedMs>=previous);
      previous=frame.receivedMs;
      if (verified && first===null && isSame(frame.digest,reference.second)) first=frame.receivedMs;
    }
    frames.push(first);
    if (!located) assert.ok(row.error);
  }
  const stats=values=>({verified:values.filter(Number.isFinite).length,underOneSecond:values.filter(v=>v!==null && v<=1000).length,...quantiles(values)});
  return {requested:r.samples.length,locateReply:stats(replies),targetFrame:stats(frames),selectionPreserved:preserved};
}

async function run(run,out) {
  const input=path.join(run,'input');
  const raw=await readFile(path.join(run,'output','report.json'));
  const accepted=JSON.parse(raw);
  assert.ok(accepted.fixture==='mcu-2l' && accepted.sourceUnchanged && accepted.engineeringDrcPassed && accepted.verifiedRefs===25);
  const boardId=accepted.routedBoardId;
  const project=path.basename(JSON.parse(await readFile(path.join(input,'case-input.json'))).projectPath);
  const entry=JSON.parse(await readFile(path.join(input,project))).profile.pcbs[boardId];
  assert.equal(entry.uuid,boardId);
  const file=path.join('pcb',path.basename(entry.title)+'.epcb2');
  const digest=async dir=>sha(await readFile(path.join(dir,file)));
  const pkg=await packagedBridge();
  const report={schema:'chatelectra.visible-locate/1',mode:'visible',atUtc:new Date().toISOString(),seed,scaleRatio,boardId,
    fixture:accepted.fixture,runId:path.basename(path.resolve(run)),caseReportSha256:sha(raw),diskBefore:await digest(input),
    revision:execFileSync('git',['rev-parse','HEAD'],{cwd:root,encoding:'utf8'}).trim(),
    scriptSha256:sha(await readFile(fileURLToPath(import.meta.url))),sessionHelperSha256:sha(await readFile(new URL('./probe-visible-navigation.mjs',import.meta.url))),
    machine:{cpu:cpus()[0]?.model.trim(),os:process.platform,release:release(),arch:process.arch,node:process.version},images:{},samples:[]};
  await mkdir(out);  // Do not overwrite earlier results.
  const temp=await mkdtemp(path.join(tmpdir(),'ce-visible-locate-'));
  const lifecycle={disposable:true};
  try {
    await cp(input,temp,{recursive:true});
    assert.equal(await digest(temp),report.diskBefore);
    const {owned}=await withVisibleProject(path.join(temp,project),'chatelectra-visible-locate',lifecycle,
      (invoke,native)=>measure(invoke,native,pkg,report,out));
    report.sessionId=owned;
    report.closedOwnedWindow=true;
    report.copyDiskAfter=await digest(temp);
    report.sourceDiskAfter=await digest(input);
    report.summary=summarize(report);
    console.log(JSON.stringify(report.summary));
  } finally {
    await writeFile(path.join(out,'receipt.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
    assert.equal(path.dirname(temp),path.resolve(tmpdir()));
    assert.ok(path.basename(temp).startsWith('ce-visible-locate-'));
    if (lifecycle.disposable) await rm(temp,{recursive:true,force:true,maxRetries:4});
  }
}

async function verify(dir) {
  const r=JSON.parse(await readFile(path.join(dir,'receipt.json')));
  assert.deepEqual(summarize(r),r.summary);
  const row=r.samples[0];
  if (row.baseline && row.frames.some(f=>r.images[f.digest].rgba===r.images[row.reference.second].rgba)) {
    for (const [name,digest] of [['baseline',row.baseline.frame],['target',row.frames.at(-1).digest]]) {
      const images={};
      assert.equal(fingerprint(await readFile(path.join(dir,name+'.png')),images),digest);
      assert.deepEqual(images[digest],r.images[digest]);
    }
  }
  console.log(JSON.stringify(r.summary));
}

if (process.argv.length!==4) throw Error('node evaluation/profile-visible-locate.mjs <accepted-case-A-run> <new-directory> | --verify <directory>');
if (process.argv[2]==='--verify') await verify(process.argv[3]);
else await run(path.resolve(process.argv[2]),path.resolve(process.argv[3]));
