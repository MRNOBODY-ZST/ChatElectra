// Real GUI probe. Only session.list is unscoped; every other operation is bound
// to the newly opened temporary folder project or creates that project.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import { access, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { setTimeout as pause } from 'node:timers/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { connect, initialize, invokeExternal, parseToolReply } from '../extension/scripts/official-mcp.mjs';
import { createLockedGuardProject, designHash, snapshot } from '../extension/scripts/routing-benchmark.mjs';
import { runCli } from '../extension/scripts/fixture-project.mjs';

const root = fileURLToPath(new URL('../', import.meta.url));
const require = createRequire(new URL('../extension/package.json', import.meta.url));
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const expectedVersion = '0.7.0';
const cli = process.env.CHATELECTRA_LCEDA_CLI || 'lceda-pro';
const samePath = (a,b) => typeof a === 'string' && path.relative(path.resolve(a),path.resolve(b)) === '';

async function command(client, name, input) {
  const response = await client.request('tools/call', {name:'lceda-pro.call', arguments:{path:name,input}});
  const result = parseToolReply(response);
  assert.equal(result.path,name);
  assert.equal(result.ok,true);
  return result.data;
}

export async function packagedBridge() {
  const bytes = await readFile(path.join(root,'extension/build/chatelectra-bridge-0.7.0.eext'));
  const zip = await require('jszip').loadAsync(bytes);
  const manifest = JSON.parse(await zip.file('extension.json').async('string'));
  assert.equal(manifest.version,expectedVersion);
  const bundle = await zip.file(manifest.entry.replace(/^\.\//,'')+'.js').async('string');
  return {bundle, packageSha256:sha(bytes), entrySha256:sha(Buffer.from(bundle))};
}

export async function setupBridge(invoke, native, pkg) {
  const installedCode = 'return await external.chatElectra.bridgeInfo();';
  let installed;
  try { installed = await invoke(installedCode); }
  catch (error) {
    if (!/未注册|未被注册|未加载|not registered|not a function/i.test(error.message)) throw error;
  }
  let group = 'chatElectra';
  if (installed?.version !== expectedVersion) {
    group = 'chatElectraQa' + randomUUID().replaceAll('-','');
    // Only substitute the namespace argument on this local EDA facade. The
    // packaged code, other SDK classes and existing GUI registrations stay intact.
    const wrapper = [
      'const group = '+JSON.stringify(group)+';',
      'const externalApi = {};',
      "for (const op of ['register','unregister']) externalApi[op] = (source,...args) => {",
      "  if (source !== 'chatElectra') throw Error('unexpected namespace');",
      '  return eda.sys_ExternalApi[op](group,...args);',
      '};',
      "const facade = new Proxy({}, { get: (_,key) => key === 'sys_ExternalApi' ? externalApi : eda[key] });",
      'return edaEsbuildExportName.registerBridge(facade);',
    ].join('\n');
    assert.ok((await native(pkg.bundle+'\n'+wrapper)).includes('openProjectBoard'));
  }
  const call = (method,args={}) => invoke('return await external.'+group+'.'+method+'(__CLI__.args);',args);
  const info = await call('bridgeInfo');
  assert.equal(info.version,expectedVersion);
  for (const name of ['listProjectBoards','openProjectBoard','locateObject','captureBoard']) assert.ok(info.tools.includes(name));
  if (installed) assert.deepEqual(await invoke(installedCode),installed);
  return {call, installed, evidence:{source:group==='chatElectra'?'installed':'packaged-private-namespace',group,
    version:info.version, installedVersion:installed?.version ?? null, host:info.hostVersion,
    localPackageSha256:pkg.packageSha256, localEntrySha256:pkg.entrySha256}};
}

export function pngBytes(frame) {
  assert.equal(frame.image.mimeType,'image/png');
  const bytes = Buffer.from(frame.image.base64,'base64');
  assert.equal(bytes.length,frame.image.byteLength);
  assert.equal(bytes.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
  return bytes;
}

function measureImages(images) {
  // Selection highlighting and time-varying editor overlays can change pixels
  // between captures of the same target. Measure the A/B/A control, too.
  const decoder = [
    'import base64, hashlib, io, json, sys',
    'from PIL import Image, ImageChops',
    'ims = [Image.open(io.BytesIO(base64.b64decode(s))).convert("RGBA") for s in json.load(sys.stdin)]',
    'assert len({im.size for im in ims}) == 1',
    'def changed(a,b):',
    '    bands = ImageChops.difference(a,b).split()',
    '    maximum = ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), ImageChops.lighter(bands[2], bands[3]))',
    '    return sum(maximum.histogram()[1:])',
    'print(json.dumps({"images":[{"width":im.width,"height":im.height,"rgbaSha256":hashlib.sha256(im.tobytes()).hexdigest()} for im in ims],',
    '    "changedPixels":{"firstToSecond":changed(ims[0],ims[1]),"secondToReturn":changed(ims[1],ims[2]),"firstToReturn":changed(ims[0],ims[2])}}))',
  ].join('\n');
  const input = JSON.stringify(images.map(bytes=>bytes.toString('base64')));
  const result = JSON.parse(execFileSync('python',['-c',decoder],{input,encoding:'utf8',windowsHide:true}));
  return {...result,images:result.images.map((row,i)=>({...row,pngSha256:sha(images[i]),bytes:images[i].length}))};
}

async function exercise(project, invoke, native, pkg) {
  const boardId = project.pcbId;
  // New visible windows can accept requests while the project tree is loading.
  let ready = false;
  for (let i=0; i<50 && !ready; i++) {
    ready = await native('return (await eda.dmt_Pcb.getAllPcbsInfo())?.some(b => b.uuid === __CLI__.args.boardId) ?? false;', {boardId});
    if (!ready) await pause(300);
  }
  assert.ok(ready,'fixture tree still missing');
  const doc = () => native('const d = await eda.dmt_SelectControl.getCurrentDocumentInfo(); return d ? {uuid:d.uuid,tabId:d.tabId,documentType:d.documentType,projectId:d.parentProjectUuid} : null;');
  const home = await doc();
  assert.ok(!home?.uuid,'expected a project home with no active design');
  const {call,installed,evidence:bridge} = await setupBridge(invoke,native,pkg);
  const inventory = await call('listProjectBoards');
  const projectId = inventory.projectId;
  assert.ok(projectId);
  assert.deepEqual(inventory.pcbs.map(p=>p.boardId),[boardId]);
  assert.equal(inventory.boards[0].boardId,boardId);
  assert.equal(inventory.schematics[0].pages.length,1);
  await assert.rejects(call('openProjectBoard',{projectId:randomUUID(),boardId}), /PROJECT_CHANGED/);
  assert.deepEqual(await doc(),home);
  const opened = await call('openProjectBoard',{projectId,boardId});
  const focus = {uuid:boardId,tabId:opened.tabId,documentType:3,projectId};
  assert.equal(opened.projectId,projectId);
  assert.equal(opened.boardId,boardId);
  assert.deepEqual(await doc(),focus);
  const counts = (await call('inspectBoard',{boardId})).counts;
  const before = await snapshot(native,boardId);
  assert.equal(before.pads.length,2);
  assert.equal(before.lines.length,1);
  const first = before.pads.find(p => p.number === 'P1');
  const guard = before.lines[0];
  assert.deepEqual(first.center,[200,500]);
  assert.equal(guard.locked,true);
  assert.deepEqual(guard.a,[500,420]);
  assert.deepEqual(guard.b,[500,580]);
  assert.equal(await native('return await eda.pcb_SelectControl.doSelectPrimitives([__CLI__.args.id]);',{id:first.id}),true);
  const selection = async () => {
    const selected = await call('inspectSelection',{boardId});
    assert.equal(selected.total,1);
    const ids = selected.items.map(row => row.id);
    assert.deepEqual(ids,[first.id]);
    return ids;
  };
  await selection();
  const samples = [], images = [];
  for (const target of [{id:first.id,ref:'P1',center:first.center},{id:guard.id,ref:'LOCKED_GUARD',center:[500,500]},
                        {id:first.id,ref:'P1',center:first.center}]) {
    const scaleRatio = 80;
    const result = await call('locateObject',{boardId,id:target.id,scaleRatio});
    assert.equal(result.boardId,boardId);
    assert.equal(result.id,target.id);
    assert.equal(result.located,true);
    const b = result.nativeViewportBounds;
    assert.ok([b.left,b.right,b.bottom,b.top].every(Number.isFinite) && b.left<b.right && b.bottom<b.top);
    await pause(400);
    const frame = await call('captureBoard',{boardId});
    assert.equal(frame.boardId,boardId);
    images.push(pngBytes(frame));
    samples.push({...target,scaleRatio,nativeViewportBounds:b,selectionIds:await selection()});
    assert.deepEqual(await doc(),focus);
  }
  const measured = measureImages(images);
  samples.forEach((s,i) => { s.image = measured.images[i]; });
  const {firstToSecond,secondToReturn,firstToReturn} = measured.changedPixels;
  assert.deepEqual(samples[0].nativeViewportBounds,samples[2].nativeViewportBounds);
  assert.ok(samples[0].nativeViewportBounds.right < samples[1].nativeViewportBounds.left,
    'the two samples should have disjoint viewports: '+JSON.stringify(samples.map(s=>s.nativeViewportBounds)));
  assert.ok(Math.min(firstToSecond,secondToReturn) > firstToReturn,
    'between-target pixel differences must exceed same-view changes: '+JSON.stringify(measured.changedPixels));
  const after = await snapshot(native,boardId);
  assert.equal(designHash(after.raw),designHash(before.raw));
  assert.deepEqual(after.pads,before.pads);
  assert.deepEqual(after.lines,before.lines);
  assert.equal(after.ratlines,before.ratlines);
  if (installed) assert.deepEqual(await invoke('return await external.chatElectra.bridgeInfo();'),installed);
  return {bridge,home,inventory:{projectId,boards:inventory.boards,pcbs:inventory.pcbs,schematics:inventory.schematics},
    rejectedWrongProject:'PROJECT_CHANGED',opened,counts,samples,changedPixels:measured.changedPixels,
    focusPreserved:true,existingBridgeUnchanged:installed?true:null,
    design:{before:designHash(before.raw),after:designHash(after.raw),ratlines:after.ratlines}};
}

// Bind the official MCP client and every native call to the newly created GUI window.
export async function withVisibleProject(projectPath,clientName,lifecycle,operation) {
  const client = connect(cli,65000);
  let owned, result;
  try {
    await initialize(client,clientName);
    const list = () => command(client,'session.list',{});
    const prior = await list();
    lifecycle.disposable = false;
    const opened = await command(client,'open',{path:projectPath,headless:false});
    assert.ok(opened.sessionId && !prior.some(s=>s.sessionId === opened.sessionId));
    assert.ok(samePath(opened.path,projectPath) && opened.headless === false,'open returned unexpected window');
    owned = opened.sessionId;
    const assertOwned = async () => {
      const own = (await list()).find(s => s.sessionId === owned);
      assert.ok(own?.headless === false && own.status === 'alive' && samePath(own.path,projectPath),
        'fixture session no longer owns this temporary path');
    };
    try {
      await assertOwned();
      const invoke = (code,args) => invokeExternal(client,owned,45000,code,args);
      const file = path.join(path.dirname(projectPath),'probe.js');
      const native = async (code,args={}) => {
        await writeFile(file,code);
        return runCli(cli,'invoke','--session',owned,'--code-file',file,'--args',JSON.stringify(args),'--timeout','45000');
      };
      result = await operation(invoke,native,owned);
    } finally {
      await assertOwned();
      const closed = await command(client,'session.close',{session:owned,destroy:true});
      assert.equal(closed.sessionId,owned);
      assert.equal(closed.status,'closed');
      assert.ok(!(await list()).some(s=>s.sessionId===owned && s.status==='alive'));
      lifecycle.disposable = true;
    }
    return {owned,result};
  } finally { await client.close(); }
}

async function main(output) {
  try { await access(output); throw Error('Choose a new receipt path'); }
  catch (error) { if (error.code !== 'ENOENT') throw error; }
  const pkg = await packagedBridge();
  const temporary = await mkdtemp(path.join(tmpdir(),'ce-visible-navigation-'));
  assert.equal(path.dirname(temporary),path.resolve(tmpdir()));
  assert.ok(path.basename(temporary).startsWith('ce-visible-navigation-'));
  const project = await createLockedGuardProject(temporary);
  const pcb = path.join(temporary,'pcb','Probe-'+project.pcbId+'.epcb2');
  const diskBefore = sha(await readFile(pcb));
  const lifecycle = {disposable:true};
  try {
    const {owned,result:report} = await withVisibleProject(project.projectPath,'chatelectra-visible-navigation',lifecycle,
      (invoke,native) => exercise(project,invoke,native,pkg));
    assert.equal(sha(await readFile(pcb)),diskBefore,'fixture source PCB changed on disk');
    const receipt = {schema:'chatelectra.visible-navigation/1',status:'passed',at:new Date().toISOString(),
      scriptSha256:sha(await readFile(fileURLToPath(import.meta.url))),mode:'visible',fixture:'locked-guard',
      sessionId:owned,projectPathMatched:true,closedOwnedWindow:lifecycle.disposable,pcbFileSha256:diskBefore,
      pcbFileUnchanged:true,...report};
    await writeFile(output,JSON.stringify(receipt,null,2)+'\n',{flag:'wx'});
    console.log(JSON.stringify({status:receipt.status,bridge:report.bridge,samples:report.samples.map(s=>s.image)}));
  } finally {
    if (lifecycle.disposable) await rm(temporary,{recursive:true,force:true,maxRetries:4});
  }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  if (process.argv.length > 3) throw Error('node evaluation/probe-visible-navigation.mjs [new-receipt.json]');
  await main(process.argv[2] || path.join(root,'docs/evidence/visible-navigation-070.json'));
}
