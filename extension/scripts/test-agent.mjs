import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {readFile} from 'node:fs/promises';
import {createInterface} from 'node:readline';
import {setTimeout as wait} from 'node:timers/promises';
import vm from 'node:vm';
import JSZip from 'jszip';

const root=new URL('../../',import.meta.url);
const zip=await JSZip.loadAsync(await readFile(new URL('extension/build/chatelectra-bridge-0.11.0-private.eext',root)));
const code=await zip.file('dist/index.js').async('string');
const sockets=new Map();
let creates=0,online=false,lines=0;
const eda={
  sys_Environment:{getEditorCurrentVersion:()=> 'fixture',isOnlineMode:()=>online},
  sys_WebSocket:{
    register(id,url,receive) {
      const socket=new WebSocket(url);
      sockets.set(id,socket);
      socket.onmessage=receive;
    },
    send(id,data){sockets.get(id).send(data);},
    close(id){sockets.get(id).close();}
  },
  dmt_Project:{
    openProject(uuid){return uuid==='uuid';},
    createProject(name,slug,team){assert.equal(team,'team1');assert.equal(slug,undefined);creates++;return 'uuid';},
    waitForReady(){return true;},
    getProjectInfo(uuid){return {uuid,friendlyName:'sample'};},
    getCurrentProjectInfo(){return {uuid:'p'};}
  },
  dmt_SelectControl:{getCurrentDocumentInfo:()=>({uuid:'pcb'})},
  pcb_PrimitiveLine:{create(){lines++;return {id:'L1'};}}
};
const plugin=vm.runInNewContext(code+'\nedaEsbuildExportName',{
  eda,crypto, setTimeout:(fn,delay)=>setTimeout(fn,delay).unref()
},{filename:'private-agent'});
const server=spawn('python',['.agents/skills/chatelectra-agent/scripts/server.py'],
  {cwd:root,windowsHide:true,stdio:['pipe','pipe','inherit']});
const reader=createInterface({input:server.stdout})[Symbol.asyncIterator]();
let id=0;
async function call(name,args={}) {
  server.stdin.write(JSON.stringify({jsonrpc:'2.0',method:'tools/call',id:++id,params:{name,arguments:args}})+'\n');
  const reply=JSON.parse((await reader.next()).value);
  assert.equal(reply.id,id);
  if(reply.result.isError) throw Error(reply.result.content[0].text);
  return JSON.parse(reply.result.content[0].text);
}
async function session(write) {
  for(let i=0;i<80;i++){
    const list=(await call('online_sessions')).sessions;
    if(write===null && !list.length)return;
    if(list.length===1 && list[0].write===write)return list[0].session;
    await wait(40);
  }
  assert.fail('session did not converge');
}
const timer=setTimeout(()=>server.kill(),20000);
try {
  assert.equal((await call('online_sessions')).port,18766);
  plugin.activate();
  let sid=await session(false);
  const invoke=(method,args)=>call('online_call',{session:sid,method,args});
  const native=(path,args=[],extra={})=>invoke('apiCall',{path,args,...extra});
  const list=await invoke('apiSearch',{query:'dmt_Project.createProject'});
  assert.equal(list.items[0].available,true);
  assert.ok((await invoke('apiSearch',{})).total>1000);
  assert.equal((await invoke('bridgeInfo')).version,'0.11.0');
  assert.equal((await native('dmt_Project.getCurrentProjectInfo')).result.uuid,'p');
  const create=()=>native('dmt_Project.createProject',['sample',{$undefined:true},'team1'],{requestId:'new1'});
  await assert.rejects(create(),/未授权/);
  plugin.pairWrites();
  sid=await session(true);
  await assert.rejects(create(),/在线模式/);
  online=true;
  assert.equal((await create()).verified,true);
  await assert.rejects(create(),/requestId/);
  assert.equal(creates,1);
  const open=projectId=>native('dmt_Project.openProject',['uuid'],{projectId,requestId:'open1'});
  await assert.rejects(open('other'),/目标工程/);
  assert.equal((await open('uuid')).result,true);
  await assert.rejects(native('constructor.constructor'),/未知/);
  await assert.rejects(native('sys_WebSocket.send'),/未授权/);
  const line=documentId=>native('pcb_PrimitiveLine.create',['SIG',1,0,0,10,10,6],{projectId:'p',documentId,requestId:'line'});
  await assert.rejects(line('other'),/文档/);
  assert.equal((await line('pcb')).result.id,'L1');
  assert.equal(lines,1);
  plugin.deactivate();
  await session(null);
  console.log('Agent EEXT + MCP auto startup, discovery, authentication, SDK, write scope and readback OK');
} finally {
  clearTimeout(timer);
  for(const s of sockets.values()) s.close();
  server.stdin.end();
}
