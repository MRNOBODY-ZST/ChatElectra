// Launch the shipped EEXT with a small SDK double and a real stdio + WebSocket server.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {readFile} from 'node:fs/promises';
import {createInterface} from 'node:readline';
import {setTimeout as wait} from 'node:timers/promises';
import vm from 'node:vm';
import JSZip from 'jszip';
import {serviceCommand} from './start-mcp.mjs';

const root = new URL('../../',import.meta.url);
const pkg = JSON.parse(await readFile(new URL('extension/package.json',root)));
const zip = await JSZip.loadAsync(await readFile(new URL('extension/build/'+pkg.name+'-'+pkg.version+'.eext',root)));
const bundle = await zip.file('dist/index.js').async('string');
const sockets = new Map();
let code;
const eda = {
  sys_Environment:{getEditorCurrentVersion:()=> 'test'},
  sys_Dialog:{showInputDialog(...args){args.at(-1)(code);}},
  sys_WebSocket:{
    register(id,url,receive,open){
      const socket = new WebSocket(url);
      sockets.set(id,socket);
      socket.onmessage = receive;
      socket.onopen = open;
    },
    send(id,data){sockets.get(id).send(data);},
    close(id){sockets.get(id).close();}
  },
  dmt_SelectControl:{getCurrentDocumentInfo:async()=>({uuid:'pcb',tabId:'tab',documentType:3})},
  dmt_EditorControl:{getCurrentRenderedAreaImage:async()=>({size:3,type:'image/png'})}
};
const plugin = vm.runInNewContext(bundle+'\nedaEsbuildExportName',{
  eda, setTimeout:(fn,delay)=>setTimeout(fn,delay).unref(),
  FileReader:class {readAsDataURL(){this.result='data:image/png;base64,YWJj';this.onload();}}
});
const server = spawn(serviceCommand(['companion/online_mcp.py','--board-only']),['companion/online_mcp.py'],
  {cwd:root,windowsHide:true,stdio:['pipe','pipe','inherit']});
const lines = createInterface({input:server.stdout})[Symbol.asyncIterator]();
let id = 0;
async function request(method,params){
  server.stdin.write(JSON.stringify({jsonrpc:'2.0',id:++id,method,params})+'\n');
  const answer = JSON.parse((await lines.next()).value);
  assert.equal(answer.id,id);
  assert.ok(answer.result,JSON.stringify(answer.error));
  return answer.result;
}
const call = (name,args={})=>request('tools/call',{name,arguments:args});
async function data(name,args){
  const result = await call(name,args);
  assert.ok(!result.isError,result.content[0].text);
  return JSON.parse(result.content[0].text);
}
async function sessions(n){
  for(let i=0;i<100;i++){
    const {sessions} = await data('online_sessions');
    if(sessions.length===n) return sessions;
    await wait(30);
  }
  assert.fail('session count never reached '+n);
}
const timer = setTimeout(()=>server.kill(),20000);
try {
  await request('initialize',{protocolVersion:'2025-06-18'});
  assert.ok((await request('tools/list',{})).tools.some(t=>t.name==='kb_search'));
  assert.ok((await data('kb_search',{scope:'am64x-am243x-ddr4',query:'DQ DQS'})).hits.length);
  code = (await data('online_pair')).code;
  plugin.pairReadOnly();
  const [{session,write}] = await sessions(1);
  assert.equal(write,false);
  const online = (method,args)=>call('online_call',{session,method,args});
  assert.equal((await data('online_call',{session,method:'bridgeInfo'})).version,pkg.version);
  assert.equal((await online('applyPlacementCopy',{})).isError,true);
  assert.equal((await online('captureBoard',{boardId:'wrong'})).isError,true);
  assert.equal((await online('captureBoard',{boardId:'pcb'})).content[1].data,'YWJj');
  plugin.disconnectOnline();
  await sessions(0);
  assert.equal((await online('bridgeInfo')).isError,true);
  plugin.pairCopies(); // A consumed pairing code cannot authorize a second session.
  await wait(250);
  await sessions(0);
  code = (await data('online_pair')).code;
  plugin.pairCopies();
  const [second] = await sessions(1);
  assert.notEqual(second.session,session);
  assert.ok(second.write && second.methods.some(m=>m.name==='applyPlacementCopy'));
  const allowed = new Set(second.methods.map(m=>m.name));
  assert.ok(allowed.has('inspectPcbFilters') && allowed.has('listEditorCommands'));
  for (const name of ['setPcbFilters','setSchematicFilters','setPourVisibility','setPcbLayers','pcbTuning','runEditorCommand']) {
    assert.ok(!allowed.has(name));
  }
  assert.equal((await online('bridgeInfo')).isError,true);
  plugin.deactivate();
  await sessions(0);
  console.log('EEXT, stdio, KB, loopback pairing, permissions, screenshot and session isolation OK');
} finally {
  clearTimeout(timer);
  for(const socket of sockets.values()) socket.close();
  server.stdin.end();
}
