import { readFile } from 'node:fs/promises';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { connect, initialize, invokeExternal } from './official-mcp.mjs';
import { anchorTipToleranceMil, samePoint, traceGapWidth } from './trace-gap-anchors.mjs';
import { sdkLines, sourceGap, inspectTargetLine } from './native-target-line.mjs';

// These functions run inside the official invoke sandbox. Never interpolate caller-provided code.
export function canonical(value) {
  return JSON.stringify(value, (_,v) => v && typeof v === 'object' && !Array.isArray(v)
    ? Object.fromEntries(Object.keys(v).sort().map(k => [k,v[k]])) : v);
}

export function parseCanvas(raw, boardId) {
  const records = new Map();
  const overlays = new Set(['0-DRC','0-PROHIBITEDREGION','0-BOARDSHAPE','0-PARTITION'].map(n=>JSON.stringify(['PRIMITIVE',n,0])));
  let headerSeen=false;
  for (const line of raw.split(/\r?\n/).filter(l=>l.trim())) {
    const i=line.indexOf('||');
    if (i<0) throw Error('Malformed native record');
    const {ticket, ...header}=JSON.parse(line.slice(0,i));
    const payload=JSON.parse(line.slice(i+2,line.endsWith('|')?-1:undefined));
    if (header.type==='DOCHEAD') {
      if (headerSeen || payload?.docType!=='PCB' || payload.uuid!==boardId) throw Error('Native PCB identity differs');
      headerSeen=true;
      continue;
    }
    if (typeof header.type!=='string' || header.id==null) throw Error('Native record identity missing');
    const key=canonical(header);
    if (records.has(key)) throw Error('Duplicate native record identity');
    // Match the extension's copy check for four editor display overlays. Keep META, rules, and all design payloads.
    if (header.type==='PRIMITIVE' && overlays.has(header.id) && payload?.display===true) delete payload.display;
    records.set(key,canonical(payload));
  }
  if (!headerSeen || !records.size) throw Error('Incomplete native PCB document');
  return records;
}

export function compareScope(before,after,nets,layers,physical,offset,limit) {
  const allowedNets=new Set(nets), allowedLayers=new Set(layers ?? physical.filter(l=>l.type==='SIGNAL'&&!l.locked).map(l=>l.id));
  const allThrough=physical.every(l=>!l.locked && (!layers || allowedLayers.has(l.id)));
  const disposition=(type,payload)=>{
    if (!['LINE','ARC','VIA'].includes(type)) return 'outside';
    if (typeof payload?.netName!=='string' || !payload.netName) return 'unknown';
    if (!allowedNets.has(payload.netName) || payload.locked===true) return 'outside';
    if (payload.locked!==false) return 'unknown';
    if (type==='VIA') {
      if (payload.viaType!=='NORMAL' || !Array.isArray(payload.unusedInnerLayers) || payload.unusedInnerLayers.length ||
          ![payload.centerX,payload.centerY,payload.holeDiameter,payload.viaDiameter].every(Number.isFinite) ||
          !(payload.holeDiameter>0 && payload.viaDiameter>payload.holeDiameter)) return 'unknown';
      return allThrough?'allowed':'outside';
    }
    if (!Number.isSafeInteger(payload.layerId) || ![payload.startX,payload.startY,payload.endX,payload.endY,payload.width].every(Number.isFinite) ||
        !(payload.width>0) || (payload.startX===payload.endX && payload.startY===payload.endY) ||
        (type==='ARC' && (!Number.isFinite(payload.angle) || payload.angle===0 || Math.abs(payload.angle)>=360))) return 'unknown';
    return allowedLayers.has(payload.layerId) && physical.some(l=>l.id===payload.layerId && l.type==='SIGNAL'&&!l.locked)?'allowed':'outside';
  };
  const counts={added:0,modified:0,removed:0,allowed:0,outside:0,unknown:0};
  const group=new Map(), items=[];
  let total=0;
  for (const key of [...new Set([...before.keys(),...after.keys()])].sort()) {
    if (before.get(key)===after.get(key)) continue;
    const {type,id}=JSON.parse(key);
    const prev=before.has(key)?JSON.parse(before.get(key)):null, next=after.has(key)?JSON.parse(after.get(key)):null;
    const change=!before.has(key)?'added':!after.has(key)?'removed':'modified';
    const scope=change!=='added'?'outside':typeof id!=='string'||!id?'unknown':disposition(type,next);
    const previousNet=prev?.netName ?? null, newNet=next?.netName ?? null;
    const summary={change,scope,type,previousNet,newNet};
    const g=canonical(summary);
    group.set(g,(group.get(g)??0)+1);
    counts[change]++; counts[scope]++;
    if (total>=offset && items.length<limit) items.push({...summary,id,
      previousLayer:prev?.layerId??null,newLayer:next?.layerId??null,wasLocked:prev?.locked??null,locked:next?.locked??null});
    total++;
  }
  return {verdict:counts.outside?'out-of-scope':counts.unknown?'unknown':'in-scope',counts,
    groups:[...group].map(([key,count])=>({...JSON.parse(key),count})),items,offset,total,hasMore:offset+items.length<total};
}

export async function nativeScopeHost(action,args,sha256,eda,bridge) {
  const fail=reason=>{throw Error(reason);};
  const current=()=>eda.dmt_SelectControl.getCurrentDocumentInfo();
  const matches=(d,id,project,tab)=>d?.documentType===3 && d.uuid===id && d.parentProjectUuid===project && d.tabId===tab;
  const guard=async(id,project,tab)=>matches(await current(),id,project,tab)||fail('Active PCB, project or tab changed');
  async function read(id,project,tab) {
    await guard(id,project,tab);
    const records=parseCanvas(await eda.sys_FileManager.getDocumentSource(),id);
    await guard(id,project,tab);
    const digest=sha256(JSON.stringify([...records.keys()].sort().map(key=>[key,records.get(key)])));
    return {records,digest};
  }
  const result={status:'unknown',saved:null};
  let dispatch=false;
  try {
    const info=await bridge.bridgeInfo();
    if (info.protocolVersion!==1 || !['routeCopy','routeStatus','saveRouteCopy','inspectBoard'].every(n=>info.tools?.includes(n))) fail('Unsupported bridge');
    const doc=await current();
    if (!doc?.tabId || doc.documentType!==3 || doc.uuid!==args.boardId || !doc.parentProjectUuid) fail('Expected active PCB not found');
    const project=doc.parentProjectUuid;
    if (action==='capture') {
      const view=await bridge.inspectBoard({boardId:doc.uuid,limit:1});
      const pcbs=await eda.dmt_Pcb.getAllPcbsInfo();
      if (!pcbs.length || !pcbs.every(p=>p.parentProjectUuid===project && typeof p.uuid==='string' && p.uuid) ||
          new Set(pcbs.map(p=>p.uuid)).size!==pcbs.length || !pcbs.some(p=>p.uuid===doc.uuid) ||
          view.projectId!==project || view.boardId!==doc.uuid || !Array.isArray(view.copperLayers) || !view.copperLayers.length ||
          !view.copperLayers.every(l=>Number.isSafeInteger(l.id) && ['SIGNAL','PLANE'].includes(l.type) && typeof l.locked==='boolean') ||
          new Set(view.copperLayers.map(l=>l.id)).size!==view.copperLayers.length) fail('Incomplete source project or copper layer inventory');
      const source=await read(doc.uuid,project,doc.tabId);
      return {status:'captured',sourceBoardId:doc.uuid,sourceTab:doc.tabId,projectId:project,sourceDigest:source.digest,
        sourceRecords:source.records.size,existingPcbIds:pcbs.map(p=>p.uuid).sort(),physical:view.copperLayers.map(({id,type,locked})=>({id,type,locked})),
        pluginVersion:info.version,hostVersion:info.hostVersion};
    }
    const b=args.baseline;
    const job=await bridge.routeStatus({jobId:args.jobId});
    if (info.version!==b.pluginVersion || info.hostVersion!==b.hostVersion || b.projectId!==project ||
        b.sourceBoardId===doc.uuid || b.existingPcbIds.includes(doc.uuid) ||
        job.jobId!==args.jobId || job.copyId!==doc.uuid || job.sourceBoardId!==b.sourceBoardId || job.requestId!==b.routeRequestId ||
        !Array.isArray(job.nets) || canonical([...job.nets].sort())!==canonical(b.nets) ||
        canonical(job.options?.layers?.slice().sort((a,c)=>a-c)??null)!==canonical(b.layers)) fail('Job, source, copy or authorized scope differs from the baseline');
    Object.assign(result,{jobState:job.state,jobId:job.jobId,saved:job.saved,sourceBoardId:b.sourceBoardId,copyId:doc.uuid,projectId:project});
    if (job.state!=='completed' || job.partial || job.cancellation || typeof job.saved!=='boolean') fail('Job is incomplete, partial, canceled or has unknown save state');
    result.evidenceTiming=job.saved?'after-host-save':'before-host-save';
    const sourceMeta=await eda.dmt_Pcb.getPcbInfo(b.sourceBoardId), copyMeta=await eda.dmt_Pcb.getPcbInfo(doc.uuid);
    if (sourceMeta?.uuid!==b.sourceBoardId || copyMeta?.uuid!==doc.uuid ||
        sourceMeta.parentProjectUuid!==project || copyMeta.parentProjectUuid!==project) fail('Cannot verify both project PCB entries');
    // Activate only the existing tabs. Never create, close, reopen or save a tab to obtain evidence.
    await guard(doc.uuid,project,doc.tabId);
    if (!await eda.dmt_EditorControl.activateDocument(b.sourceTab)) fail('Original source tab is unavailable');
    const wantsLine=action==='review' && args.inspectTargetLine===true;
    let source, gap;
    try {
      source=await read(b.sourceBoardId,project,b.sourceTab);
      if (wantsLine && b.nets.length===1 && !job.saved && info.unit==='mil') {
        try { gap=await sourceGap(eda,b.nets[0]); }
        catch (error) { gap={reason:error.message}; }
        if ((await read(b.sourceBoardId,project,b.sourceTab)).digest!==source.digest) fail('Source changed while reading its ratline');
      }
    } finally {
      // A user moving to a third tab takes precedence over restoring our original selection.
      if (matches(await current(),b.sourceBoardId,project,b.sourceTab)) {
        if (!await eda.dmt_EditorControl.activateDocument(doc.tabId)) fail('Could not restore the result tab');
      }
    }
    await guard(doc.uuid,project,doc.tabId);
    result.sourceUnchanged=source.digest===b.sourceDigest;
    if (!result.sourceUnchanged) fail('Source records changed since baseline');
    const copy=await read(doc.uuid,project,doc.tabId);
    const audit=compareScope(source.records,copy.records,b.nets,b.layers,b.physical,args.offset??0,args.limit??40);
    const reviewId=sha256(canonical([args.baselineId,args.jobId,doc.uuid,doc.tabId,source.digest,copy.digest]));
    Object.assign(result,{status:audit.verdict,reviewId,audit,copyDigest:copy.digest,sourceDigest:source.digest,
      sourceRecords:source.records.size,copyRecords:copy.records.size,verifiedOnly:'native-write-scope'});
    if (action==='review') {
      if (wantsLine) {
        try {
          if (!gap) fail('Requires an unsaved result, one authorized net and mil units');
          result.targetLine=await inspectTargetLine(eda,source.records,copy.records,audit,b.nets[0],gap);
          const checked=await bridge.routeStatus({jobId:args.jobId});
          if (checked.jobId!==job.jobId || checked.copyId!==doc.uuid || checked.sourceBoardId!==b.sourceBoardId ||
              checked.saved!==false || checked.state!=='completed' || (await read(doc.uuid,project,doc.tabId)).digest!==copy.digest) {
            fail('Result changed while inspecting target copper');
          }
        } catch (error) { result.targetLine={status:'unknown',reason:error.message}; }
      }
      return result;
    }
    if (audit.verdict!=='in-scope') return {...result,saveDisposition:'refused-scope'};
    if (args.reviewId!==reviewId) return {...result,saveDisposition:'refused-stale-review'};
    if (job.saved) return {...result,saveDisposition:'already-saved-before-this-check'};
    const finalJob=await bridge.routeStatus({jobId:args.jobId});
    if (finalJob.saved!==false || finalJob.state!=='completed' || finalJob.jobId!==job.jobId ||
        finalJob.copyId!==doc.uuid || finalJob.sourceBoardId!==b.sourceBoardId) fail('Native job changed before save');
    await guard(doc.uuid,project,doc.tabId);
    dispatch=true;
    const saved=await bridge.saveRouteCopy({jobId:args.jobId});
    await guard(doc.uuid,project,doc.tabId);
    if (saved.jobId!==args.jobId || saved.sourceBoardId!==b.sourceBoardId || saved.copyId!==doc.uuid ||
        saved.state!=='completed' || saved.saved!==true) fail('Save reply does not identify the expected completed job');
    const after=await read(doc.uuid,project,doc.tabId);
    if (after.digest!==copy.digest) fail('Saved readback differs from the reviewed copy');
    return {...result,saved:true,saveDisposition:'saved-and-read-back'};
  } catch (error) {
    return {...result,status:'unknown',reason:error.message,...(action==='save'?{saveDisposition:dispatch?'outcome-unknown':'refused-insufficient-evidence'}:{}),
      ...(dispatch?{saved:null}:{})};
  }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href===import.meta.url) {
  const {session,action,args}=JSON.parse(readFileSync(0,'utf8'));
  if (!['capture','review','save'].includes(action)) throw Error('Unknown native route action');
  const lib=await readFile(new URL(import.meta.resolve('js-sha256/build/sha256.min.js')),'utf8');
  const script='const hash=(()=>{const module={exports:{}},process=undefined;\n'+lib+'\nreturn module.exports.sha256;})();\n'+
    'const anchorTipToleranceMil='+anchorTipToleranceMil+';\n'+
    [canonical,parseCanvas,compareScope,samePoint,traceGapWidth,sdkLines,sourceGap,inspectTargetLine].map(fn=>fn.toString()).join('\n')+
    '\nreturn await ('+nativeScopeHost.toString()+')('+JSON.stringify(action)+',__CLI__.args,hash,eda,external.chatElectra);';
  const client=connect('lceda-pro',90000);
  try {
    await initialize(client,'chatelectra-native-scope');
    console.log(JSON.stringify(await invokeExternal(client,session,90000,script,args)));
  } finally { await client.close(); }
}
