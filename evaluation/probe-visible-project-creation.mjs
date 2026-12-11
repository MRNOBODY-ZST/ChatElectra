// Exercise the release payload over official MCP in windows owned by this run.
import assert from 'node:assert/strict';
import {createHash, randomUUID} from 'node:crypto';
import {mkdtemp, readFile, writeFile, rm, stat} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {createFixtureProject} from '../extension/scripts/fixture-project.mjs';
import {boardView, openLocalProject} from '../extension/scripts/board-view.mjs';
import {connect,initialize,invokeExternal,parseToolReply} from '../extension/scripts/official-mcp.mjs';

const [out, parent] = process.argv.slice(2);
if (!out) throw Error('node evaluation/probe-visible-project-creation.mjs new-receipt.json [existing-parent-for-visible-demo]');
await assert.rejects(stat(out),{code:'ENOENT'});
if (parent) assert.ok(path.isAbsolute(parent) && (await stat(parent)).isDirectory());
const require=createRequire(new URL('../extension/package.json',import.meta.url));
const pkg=await readFile(new URL('../extension/build/chatelectra-bridge-0.8.0.eext',import.meta.url));
const archive=await require('jszip').loadAsync(pkg);
const manifest=JSON.parse(await archive.file('extension.json').async('string'));
assert.equal(manifest.version,'0.8.0');
const entry=await archive.file(manifest.entry.replace(/^\.\//,'')+'.js').async('string');
const sha=b=>createHash('sha256').update(b).digest('hex');
const tmp=await mkdtemp(path.join(tmpdir(),'ce-visible-create-'));
const seed=await createFixtureProject(tmp);
const client=connect('lceda-pro',60000);
const owned=new Map();
let keep;
const call=async (name,input)=>parseToolReply(await client.request('tools/call',{name:'lceda-pro.call',arguments:{path:name,input}})).data;
async function enter(projectPath) {
  const prior=await call('session.list',{});
  const window=await openLocalProject(client,projectPath);
  assert.ok(!prior.some(s=>s.status==='alive' && s.sessionId===window.session));
  owned.set(window.session,projectPath);
  const invoke=(code,args={})=>invokeExternal(client,window.session,45000,code,args);
  // The window registry can report "alive" before the extension host starts.
  await delay(1800);
  let ready=false;
  for (let i=0;i<40&&!ready;i++) {
    const r=await invoke('return {count:(await eda.dmt_Pcb.getAllPcbsInfo())?.length??0};');
    ready=r.count>0;
    if (!ready) await delay(200);
  }
  assert.ok(ready);
  console.log('Project tree ready');
  let installed;
  try { installed=await invoke('return await external.chatElectra.bridgeInfo();'); }
  catch(e) { if (!/未注册|未被注册|未加载|not registered|not a function/i.test(e.message)) throw e; }
  const group=installed?.version===manifest.version?'chatElectra':'chatElectraTest'+randomUUID().replaceAll('-','');
  if (group!=='chatElectra') {
    // Capture the private group in this invocation. __CLI__.args belongs to
    // each individual call and can change after the registration returns.
    const result=await invoke(entry+'\n'+`
      const group=__CLI__.args.group;
      const replacement={}; for(const op of ['register','unregister']) replacement[op]=(ns,...args)=>{
        if(ns!=='chatElectra') throw Error('unexpected namespace');return eda.sys_ExternalApi[op](group,...args);
      };
      const facade=new Proxy({}, {get:(_,key)=>key==='sys_ExternalApi'?replacement:eda[key]});
      return edaEsbuildExportName.registerBridge(facade);`,{group});
    assert.ok(result.includes('createLocalProject') && result.includes('createProjectBoard'));
  }
  const pluginInvoke=(code,args)=>invoke(code.replaceAll('external.chatElectra.', 'external.'+group+'.'),args);
  const bridge=await pluginInvoke('return await external.chatElectra.bridgeInfo();',{});
  console.log('Packaged plugin ready',bridge.version);
  assert.equal(bridge.version,manifest.version);
  return {window,version:bridge.version,host:bridge.hostVersion,installed:installed?.version??null,group,
    action:(action,args)=>boardView(pluginInvoke,action,args),
    inspect:boardId=>pluginInvoke('return await external.chatElectra.inspectBoard(__CLI__.args);',{boardId,limit:1})};
}
async function close(session) {
  const projectPath=owned.get(session);
  assert.ok(projectPath);
  const row=(await call('session.list',{})).find(s=>s.sessionId===session);
  assert.ok(row?.status==='alive' && row.headless===false && path.relative(projectPath,row.path)==='');
  const result=await call('session.close',{session,destroy:true});
  assert.equal(result.status,'closed');
  assert.equal(result.sessionId,session);
  owned.delete(session);
}
try {
  await initialize(client,'chatelectra-visible-create-probe');
  const source=await enter(seed.projectPath);
  const tree=await source.action('list_project_boards',{});
  const name='ChatElectra-Workbench-'+new Date().toISOString().replace(/\D/g,'').slice(0,17);
  const args={folderPath:parent??tmp,name,requestId:randomUUID()};
  const project=await source.action('create_local_project',args);
  assert.deepEqual(await source.action('create_local_project',args),project);
  assert.deepEqual(await source.action('list_project_boards',{projectId:tree.projectId}),tree);
  assert.ok((await stat(project.projectPath)).isFile());
  await close(source.window.session);
  const target=await enter(project.projectPath);
  const initial=await target.action('list_project_boards',{});
  assert.equal(initial.boards.length,1);
  assert.equal(initial.schematics[0].pages.length,1);
  const first=initial.boards[0];
  const projectId=initial.projectId;
  await target.action('open_project_board',{projectId,boardId:first.boardId});
  const firstBoard=await target.inspect(first.boardId);
  const makeBoard={projectId,requestId:randomUUID()};
  await assert.rejects(target.action('create_project_board',{...makeBoard,projectId:randomUUID()}),/PROJECT_CHANGED/);
  const added=await target.action('create_project_board',makeBoard);
  assert.deepEqual(await target.action('create_project_board',makeBoard),added);
  const after=await target.action('list_project_boards',{projectId});
  assert.equal(after.boards.length,2);
  assert.ok(after.boards.some(b=>b.boardId===first.boardId && b.schematicId===first.schematicId));
  assert.ok(added.boardId!==first.boardId && added.schematicId!==first.schematicId);
  await close(target.window.session);
  const reopened=await enter(project.projectPath);
  const cold=await reopened.action('list_project_boards',{projectId});
  assert.deepEqual(cold.boards,after.boards);
  assert.deepEqual(cold.schematics,after.schematics);
  const active=await reopened.action('open_project_board',{projectId,boardId:added.boardId});
  const board=await reopened.inspect(added.boardId);
  assert.equal(board.counts.components,0);
  const frame=await reopened.action('capture_board_view',{boardId:added.boardId});
  if (parent) keep=reopened.window.session;
  const receipt={status:'passed',mode:'visible',host:source.host,plugin:source.version,installed:source.installed,
    entryUsed:source.group==='chatElectra'?'installed':'packaged-private-namespace',packageSha256:sha(pkg),
    importedProjectId:project.projectId,openedProjectId:projectId,initial:first,firstCounts:firstBoard.counts,created:added,
    cold:{boards:cold.boards,schematics:cold.schematics,active,counts:board.counts},
    frame:{mimeType:frame.mimeType,byteLength:frame.byteLength,sha256:frame.sha256},
    duplicateRequestsReused:true,wrongProjectRejected:true,sourceTreeUnchanged:true};
  await writeFile(out,JSON.stringify(receipt,null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify({project,window:reopened.window,active,kept:!!keep}));
} finally {
  try {
    for (const session of owned.keys()) if (session!==keep) await close(session);
    assert.equal(path.dirname(tmp),path.resolve(tmpdir()));
    await rm(tmp,{recursive:true,force:true,maxRetries:4});
  } finally {await client.close();}
}
