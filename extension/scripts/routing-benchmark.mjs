import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import JSZip from 'jszip';
import { createFixtureProject, runCli } from './fixture-project.mjs';
import { connect, initialize, invokeExternal } from './official-mcp.mjs';

const here = new URL('./', import.meta.url);
const fixtureText = (await readFile(new URL('../../tests/cases/locked-guard/board.json', here), 'utf8')).replace(/\r\n/g, '\n');
const board = JSON.parse(fixtureText);
const sha256 = data => createHash('sha256').update(data).digest('hex');

export function nativeFixture(pads, guards, layer) {
  const names = new Set([...pads, ...guards].map(item => item.net));
  const records = [...names].flatMap(net => [
    { type: 'NET', recordId: JSON.stringify(['NET', net]), payload: {
      netType: null, specialColor: null, retLine: true, differentialName: null, isPositiveNet: false, equalLengthGroupName: null } },
    { type: 'RULE_SELECTOR', recordId: JSON.stringify(['RULE_SELECTOR', ['NET', net]]), payload: {
      ruleOrder: 4, ruleKeyValue: {}, copperValue: {}, innerPlaneValue: {}, parent: null } },
  ]);
  for (const pad of pads) records.push({ type: 'PAD', payload: { partitionId: '', groupId: 0,
    netName: pad.net, layerId: layer, num: pad.number, centerX: pad.x, centerY: pad.y, padAngle: 0,
    hole: null, defaultPad: { padType: 'ELLIPSE', width: pad.diameter, height: pad.diameter }, specialPad: [],
    padOffsetX: 0, padOffsetY: 0, relativeAngle: null, plated: false, padType: 'NORMAL',
    topSolderExpansion: null, bottomSolderExpansion: null, topPasteExpansion: null, bottomPasteExpansion: null,
    locked: false, zIndex: -1, connectMode: null, spokeSpace: null, spokeWidth: null, spokeAngle: null,
    unusedInnerLayers: [], padLen: 0, propagationDelay: 0, attrsMap: {} } });
  for (const g of guards) records.push({ type: 'LINE', payload: { partitionId: '', groupId: 0, netName: g.net,
    layerId: layer, startX: g.start.x, startY: g.start.y, endX: g.end.x, endY: g.end.y,
    width: g.width, locked: g.locked, zIndex: -1 } });
  return records;
}

export function createLockedGuardProject(directory) {
  return createFixtureProject(directory,nativeFixture(board.pads.map(p => ({ ...p, net: board.net })), [board.guard], board.layer));
}

export async function focus(native, boardId, reopen = false) {
  return native(`const {boardId, reopen} = __CLI__.args;
    if (reopen) {
      const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
      if (doc?.uuid !== boardId || !await eda.dmt_EditorControl.closeDocument(doc.tabId)) throw Error('reopen target mismatch');
    }
    let tab;
    for (let i=0; i<40 && !tab; i++) {
      tab = await eda.dmt_EditorControl.openDocument(boardId);
      if (!tab) await new Promise(r=>setTimeout(r,250));
    }
    if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab,15000) ||
      (await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('fixture PCB is not ready');
    return true;`, { boardId, reopen });
}

export async function activateBridge(invoke, native) {
  const query = () => invoke('return await external.chatElectra.bridgeInfo();');
  let source = 'installed', info, packageSha256;
  try { info = await query(); }
  catch (error) {
    if (!/未注册|未被注册|未加载|not registered|not a function/i.test(error.message)) throw error;
    // Hidden editor sessions may start without GUI extensions enabled. Load the
    // archive entry only into our own disposable session and record the source.
    const pkg = JSON.parse(await readFile(new URL('../package.json', here), 'utf8'));
    const bytes = await readFile(new URL('../build/' + pkg.name + '-' + pkg.version + '.eext', here));
    const archive = await JSZip.loadAsync(bytes);
    packageSha256 = sha256(bytes);
    const manifest = JSON.parse(await archive.file('extension.json').async('string'));
    const bundle = await archive.file(manifest.entry.replace(/^\.\//, '') + '.js').async('string');
    await native(bundle + '\nedaEsbuildExportName.activate(); return true;');
    source = 'packaged-entry';
    info = await query();
  }
  assert.equal(info.name, 'ChatElectra');
  assert.equal(info.protocolVersion, 1);
  assert.ok(info.tools.includes('routePathCopy'));
  return { source, version: info.version, host: info.hostVersion, ...(packageSha256 ? { packageSha256 } : {}) };
}

// Use the native SDK independently from the planning snapshot and write receipt.
export async function snapshot(native, boardId, net = board.net) {
  return native(`const {boardId,net} = __CLI__.args;
    if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('wrong readback board');
    const lines = (await eda.pcb_PrimitiveLine.getAll()).map(l => ({id:l.getState_PrimitiveId(), net:l.getState_Net(),
      layer:l.getState_Layer(), width:l.getState_LineWidth(), locked:l.getState_PrimitiveLock(),
      a:[l.getState_StartX(), l.getState_StartY()], b:[l.getState_EndX(), l.getState_EndY()]})).sort((a,b)=>a.id.localeCompare(b.id));
    const pads = (await eda.pcb_PrimitivePad.getAll()).map(p=>({id:p.getState_PrimitiveId(),number:p.getState_PadNumber(),
      layer:p.getState_Layer(),net:p.getState_Net(),center:[p.getState_X(),p.getState_Y()],shape:p.getState_Pad(),
      locked:p.getState_PrimitiveLock()})).sort((a,b)=>a.number.localeCompare(b.number));
    const rats = await eda.pcb_Document.getRatlines({net,limit:100});
    if (rats.hasMore || (await eda.pcb_Document.getCalculatingRatlineStatus())!=='active') throw Error('ratline read incomplete');
    const raw = await eda.sys_FileManager.getDocumentSource();
    if (!raw || (await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('readback changed');
    return {lines,pads,ratlines:rats.items.length,raw};`, { boardId, net });
}

function canonical(object) {
  return JSON.stringify(object, (_, v) => v && typeof v === 'object' && !Array.isArray(v)
    ? Object.fromEntries(Object.entries(v).sort(([a],[b]) => a.localeCompare(b))) : v);
}

// Compare source/native geometry, net assignments, rule selectors and board
// outline. The editor can reorder JSON fields, tickets and presentation metadata.
export function designHash(raw, writableNets = [], writableLayer) {
  const records = [];
  for (const line of raw.split(/\r?\n/).filter(Boolean)) {
    const split = line.indexOf('||'), head = JSON.parse(line.slice(0, split));
    if (['DOCHEAD','META','PRIMITIVE'].includes(head.type)) continue;
    const payload = JSON.parse(line.slice(split + 2, line.endsWith('|') ? -1 : undefined));
    if (head.type === 'LINE' && writableNets.includes(payload.netName) && !payload.locked && payload.layerId === writableLayer) continue;
    records.push(canonical([head.type,head.id,payload]));
  }
  assert.ok(records.length > 4, 'missing fixture records');
  return sha256(records.sort().join('\n'));
}

export async function violations(invoke, boardId) {
  const inspect = args => invoke('return await external.chatElectra.runDrc(__CLI__.args);', args);
  let page = await inspect({ boardId, limit: 100 });
  const { checkedAt, totalCount } = page, all = [];
  for (;;) {
    assert.equal(page.failedItems, 0);
    assert.ok(['passed','failed'].includes(page.state));
    assert.equal(page.checkedAt, checkedAt);
    assert.equal(page.totalCount, totalCount);
    all.push(...page.violations);
    if (!page.truncated) break;
    assert.ok(page.violations.length);
    page = await inspect({ boardId, limit: 100, offset: all.length, expectedCheckedAt: checkedAt });
  }
  assert.equal(all.length, totalCount);
  return all.map(v => canonical({ rule: v.ruleName, kind: v.errorType, layers: [...v.layerIds].sort((a,b)=>a-b),
    objects: [[v.obj1Type,v.obj1], ...(v.obj2 ? [[v.obj2Type,v.obj2]] : [])].sort(), position: v.position,
    clearance: v.clearance, minDistance: v.minDistance })).sort();
}

export function newlyIntroduced(before, after) {
  const remaining = [...before];
  return after.filter(key => {
    const i = remaining.indexOf(key);
    if (i < 0) return true;
    remaining.splice(i, 1);
    return false;
  });
}

export function verifyChain(lines, width, lengths, bounds, pads = board.pads, layer = board.layer) {
  // For this two-pad fixture the requested single-net path has no branches.
  const graph = new Map();
  let total = 0;
  for (const line of lines) {
    assert.equal(line.layer, layer);
    assert.equal(line.width, width);
    const [a,b] = [line.a,line.b].map(p => p.join(','));
    assert.notEqual(a,b);
    if (!graph.has(a)) graph.set(a,[]);
    if (!graph.has(b)) graph.set(b,[]);
    graph.get(a).push(b);
    graph.get(b).push(a);
    const dx = Math.abs(line.a[0]-line.b[0]), dy = Math.abs(line.a[1]-line.b[1]);
    assert.ok(dx < 0.001 || dy < 0.001 || Math.abs(dx-dy)<0.001);
    for (const [x,y] of [line.a,line.b]) assert.ok(x-width/2 >= bounds.left-0.001 && x+width/2 <= bounds.right+0.001 &&
      y-width/2 >= bounds.bottom-0.001 && y+width/2 <= bounds.top+0.001, 'copper outside allowed window');
    total += Math.hypot(dx,dy);
  }
  const ends = pads.map(p => [p.x,p.y].join(','));
  assert.deepEqual([...graph.keys()].filter(k=>graph.get(k).length === 1).sort(), [...ends].sort());
  const seen = new Set(), stack = [ends[0]];
  while (stack.length) {
    const p = stack.pop();
    if (seen.has(p)) continue;
    seen.add(p);
    for (const q of graph.get(p)) stack.push(q);
  }
  assert.equal(seen.size, graph.size, 'disconnected copper');
  assert.equal(graph.size, lines.length+1, 'unexpected branch or cycle');
  assert.ok(Math.abs(total-lengths) < 0.01, 'persisted length differs from preview');
  return total;
}

// Independent Euclidean edge distance for the fixture's round-ended tracks.
export function edgeClearance(track, guard) {
  function pointToSegment(p,a,b) {
    const dx=b[0]-a[0], dy=b[1]-a[1];
    const t=dx===0 && dy===0 ? 0 : Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)));
    return Math.hypot(a[0]+t*dx-p[0],a[1]+t*dy-p[1]);
  }
  const side=(a,b,p)=>(b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]);
  const {a,b}=track, {a:c,b:d}=guard;
  const intersects=side(a,b,c)*side(a,b,d)<0 && side(c,d,a)*side(c,d,b)<0;
  const centerDistance=intersects ? 0 : Math.min(pointToSegment(a,c,d),pointToSegment(b,c,d),pointToSegment(c,a,b),pointToSegment(d,a,b));
  return centerDistance-(track.width+guard.width)/2;
}

export async function captureEvidence(invoke, boardId, file, region = board.cases.detour) {
  const frame = await invoke('return await external.chatElectra.captureBoard(__CLI__.args);',
    { boardId, region });
  assert.equal(frame.boardId,boardId);
  assert.equal(frame.image.mimeType,'image/png');
  const bytes=Buffer.from(frame.image.base64,'base64');
  assert.equal(bytes.length,frame.image.byteLength);
  assert.equal(bytes.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
  const width=bytes.readUInt32BE(16),height=bytes.readUInt32BE(20);
  assert.ok(width > 0 && height > 0);
  await writeFile(file,bytes,{flag:'wx'});
  return {file:path.basename(file),sha256:sha256(bytes),width,height,bytes:bytes.length};
}

export async function withFixtureSession(project, executable, clientName, run) {
  const cli = (...args) => runCli(executable,...args);
  const opened = await cli('open','--path',project.projectPath,'--headless','true');
  assert.equal(opened.headless, true);
  assert.equal(path.resolve(opened.path), project.projectPath);
  const session = opened.sessionId;
  assert.ok(session);
  const client = connect(executable, 45000);
  const native = async (code,args = {}) => {
    const file = path.join(path.dirname(project.projectPath),'invoke.js');
    await writeFile(file, code);
    return cli('invoke','--session',session,'--code-file',file,'--args',JSON.stringify(args),'--timeout','45000');
  };
  const invoke = (code,args = {})=>invokeExternal(client,session,45000,code,args);
  try {
    await initialize(client, clientName);
    // A folder project can accept invoke before its PCB tree is populated.
    // Release the editor command between reads so startup can finish independently.
    const treeDeadline = Date.now() + 45000;
    let treeReady = false;
    while (!treeReady && Date.now() < treeDeadline) {
      treeReady = await native(
        'const boards = await eda.dmt_Pcb.getAllPcbsInfo(); return boards?.some(b => b.uuid === __CLI__.args.pcbId) ?? false;',
        { pcbId: project.pcbId }
      );
      if (!treeReady) await new Promise(resolve => setTimeout(resolve, 300));
    }
    assert.equal(treeReady,true,'fixture board missing from the loaded project');
    await focus(native,project.pcbId);
    const bridge = await activateBridge(invoke,native);
    await invoke('return await external.chatElectra.inspectBoard(__CLI__.args);',{boardId:project.pcbId});
    assert.equal(await native('return await eda.pcb_Document.save();'), true);
    await focus(native,project.pcbId,true);
    const ids = () => native('return (await eda.dmt_Pcb.getAllPcbsInfo()).map(p=>p.uuid).sort();');
    return await run({ session, native, invoke, bridge, ids });
  } finally {
    try { await client.close(); }
    finally {
      const closed = await cli('session','close','--session',session,'--destroy','true');
      assert.equal(closed.sessionId,session);
      assert.equal(closed.status,'closed');
    }
  }
}

async function evaluate(project, executable, report, images) {
  return withFixtureSession(project, executable, 'chatelectra-routing-benchmark', async ({ session, native, invoke, bridge, ids }) => {
    report.bridge = bridge;
    const original = await snapshot(native,project.pcbId);
    assert.equal(original.ratlines,1);
    assert.deepEqual(original.pads.map(p=>[p.number,...p.center,p.net]),board.pads.map(p=>[p.number,p.x,p.y,board.net]));
    assert.equal(original.lines.length,1);
    assert.equal(original.lines[0].locked,true);
    const sourceHash = designHash(original.raw), drcBefore = await violations(invoke,project.pcbId);
    const originalIds = await ids();
    assert.deepEqual(originalIds,[project.pcbId]);
    const {planSelectedNet,applySelectedNet} = await import('./plan-selected-net.mjs');
    const args = {session, invoke, boardId:project.pcbId, net:board.net, layer:board.layer, gridMil:board.gridMil};
    const blocked = await planSelectedNet({...args,bounds:board.cases.sealed});
    assert.equal(blocked.status,'blocked',JSON.stringify(blocked));
    assert.deepEqual(await ids(),originalIds);
    assert.equal(designHash((await snapshot(native,project.pcbId)).raw),sourceHash);
    report.sealed = {status:blocked.status,reason:blocked.reason,bounds:board.cases.sealed,additionalBoards:0,sourceDesignHash:sourceHash};
    const query = {...args,bounds:board.cases.detour};
    const preview = await planSelectedNet(query);
    assert.equal(preview.status,'planned',JSON.stringify(preview));
    assert.ok(preview.baselineId && preview.points.length >= 3 && preview.lengthMil > 600);
    assert.equal(preview.directProbe?.verdict,'clearance-conflict');
    assert.ok(preview.directProbe.conflictIds.includes(original.lines[0].id));
    assert.deepEqual(await ids(),originalIds);
    const request = {...query,baselineId:preview.baselineId,requestId:'locked-guard-'+project.pcbId};
    const receipt = await applySelectedNet(request);
    assert.equal(receipt.state,'completed',JSON.stringify(receipt));
    assert.ok(receipt.copyId && receipt.copyId !== project.pcbId && receipt.saved && receipt.geometryVerified && receipt.protectedRecordsVerified);
    await focus(native,receipt.copyId,true);
    const saved = await snapshot(native,receipt.copyId), drcAfter = await violations(invoke,receipt.copyId);
    const newDrc = newlyIntroduced(drcBefore,drcAfter);
    assert.deepEqual(newDrc, [], 'new violations after reopen');
    assert.equal(saved.ratlines,0);
    assert.deepEqual(saved.pads,original.pads);
    assert.deepEqual(saved.lines.filter(l=>l.net!==board.net),original.lines);
    assert.equal(designHash(saved.raw,[board.net],board.layer),designHash(original.raw,[board.net],board.layer),'out-of-scope records changed');
    const copper = saved.lines.filter(l=>l.net===board.net);
    const lengthMil = verifyChain(copper, preview.widthMil, preview.lengthMil, query.bounds);
    const minGuardGapMil = Math.min(...copper.map(l=>edgeClearance(l,original.lines[0])));
    assert.ok(minGuardGapMil >= preview.clearanceMil-0.001,'persisted copper violates guard clearance');
    await focus(native,project.pcbId);
    const again = await applySelectedNet(request);
    assert.equal(again.copyId,receipt.copyId);
    assert.deepEqual(await ids(),[receipt.copyId, project.pcbId].sort());
    const sourceAfter = await snapshot(native,project.pcbId);
    assert.equal(designHash(sourceAfter.raw),sourceHash);
    assert.equal(sourceAfter.ratlines,1);
    report.detour = {status:receipt.state,sourceBoardId:project.pcbId,copyBoardId:receipt.copyId,bounds:query.bounds,
      baselineId:preview.baselineId,sourceDesignHash:sourceHash,points:preview.points,layer:board.layer,widthMil:preview.widthMil,
      clearanceMil:preview.clearanceMil, minGuardGapMil, directProbe:preview.directProbe, ruleSources:preview.ruleSources,
      lengthMil,segments:copper.length,ratlinesBefore:original.ratlines,ratlinesAfter:saved.ratlines,
      drcBefore:drcBefore.map(JSON.parse),drcAfter:drcAfter.map(JSON.parse),introducedViolations:newDrc,
      protectedRecordsVerified:true,sourceUnchanged:true,additionalCopiesOnRetry:0};
    if (images) {
      const before=await captureEvidence(invoke,project.pcbId,path.join(images,'before.png'));
      await focus(native,receipt.copyId);
      const after=await captureEvidence(invoke,receipt.copyId,path.join(images,'after.png'));
      assert.notEqual(before.sha256,after.sha256,'source and routed PNGs were identical');
      report.images={region:query.bounds,before,after};
    }
  });
}

async function main() {
  const { values } = parseArgs({ options: {
    cli: { type: 'string', default: 'lceda-pro' }, export: { type: 'string' }, report: { type: 'string' },
    images: {type:'string'},
    help: { type: 'boolean', short: 'h' },
  } });
  if (values.help) return console.log('node extension/scripts/routing-benchmark.mjs [--cli <lceda-pro>] [--report <new.json>] [--images <new-directory>]\n--export <new-directory>  只生成可打开的 LCEDA 工程。');
  if (values.export) {
    if (values.report || values.images) throw Error('--export 和评测输出选项需要分开使用。');
    const dir = path.resolve(values.export);
    await mkdir(dir);
    console.log(JSON.stringify(await createLockedGuardProject(dir),null,2));
    return;
  }
  if (values.images) await mkdir(values.images);
  const dir = await mkdtemp(path.join(tmpdir(),'CE-routing-benchmark-'));
  const report = {ok:false,version:1,fixture:board.name,revision:board.revision,fixtureSha256:sha256(fixtureText)};
  try {
    await evaluate(await createLockedGuardProject(dir),values.cli,report,values.images);
    report.ok=true;
  } catch(error) {
    report.error=error.message;
    process.exitCode=1;
  } finally { await rm(dir,{recursive:true,force:true,maxRetries:3}); }
  const text = JSON.stringify(report,null,2);
  if (values.report) await writeFile(values.report,text+'\n',{flag:'wx'});
  console.log(text);
}

if (process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url) {
  main().catch(error => { console.error(error.message); process.exitCode=1; });
}
