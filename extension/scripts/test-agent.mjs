import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {readFile} from 'node:fs/promises';
import {createInterface} from 'node:readline';
import {setTimeout as wait} from 'node:timers/promises';
import vm from 'node:vm';
import {createHash} from 'node:crypto';
import JSZip from 'jszip';

const root=new URL('../../',import.meta.url);
const zip=await JSZip.loadAsync(await readFile(new URL('extension/build/chatelectra-bridge-0.13.0-private.eext',root)));
const code=await zip.file('dist/index.js').async('string');
const sockets=new Map();
let creates=0,online=false,lines=0,legacyServer=false;
let current={uuid:'pcb',documentType:3,parentProjectUuid:'p',tabId:'tab'};
const highlighted=new Set();
const pixel='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=';
class FileReader {
  async readAsDataURL(blob) {
    this.result='data:'+blob.type+';base64,'+Buffer.from(await blob.arrayBuffer()).toString('base64');
    this.onload();
  }
}
const eda={
  sys_Environment:{getEditorCurrentVersion:()=> 'fixture',isOnlineMode:()=>online},
  sys_WebSocket:{
    register(id,url,receive) {
      assert.equal(url,'ws://127.0.0.1:18766/agent');
      const socket=new WebSocket(url.replace(':18766/',':'+testPort+'/'));
      sockets.set(id,socket);
      socket.onmessage=event=>{
        if (!legacyServer) return receive(event);
        const msg=JSON.parse(event.data);
        delete msg.canvasImages;
        return receive({data:JSON.stringify(msg)});
      };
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
  dmt_SelectControl:{getCurrentDocumentInfo:()=>current},
  dmt_EditorControl:{
    getCurrentRenderedAreaImage(tabId){
      assert.equal(tabId,current.tabId);
      return new Blob([Buffer.from(pixel,'base64')],{type:'image/png'});
    }
  },
  pcb_Net:{
    getNet(net){return net==='N' ? {net} : undefined;},
    highlightNet(net){highlighted.add(net);return true;},
    unhighlightNet(net){return highlighted.delete(net);}
  },
  sys_FileManager:{getDocumentSource:()=>source,setDocumentSource:s=>{source=s;return true;},
    importProjectByProjectFile(file,format,options,dest){
      assert.equal(file.name,'sample.epro2');
      assert.equal(dest.existingProjectUuid,'p');
      assert.equal(dest.operation,'Existing Project');
      return true;
    }},
  pcb_MathPolygon:{createPolygon:arr=>({getSource:()=>arr}),calculateWidth:poly=>poly.getSource()[3]},
  pcb_PrimitiveLine:{create(){lines++;return {id:'L1'};}}
};
const plugin=vm.runInNewContext(code+'\nedaEsbuildExportName',{
  eda,crypto,File,FileReader,Blob,atob, setTimeout:(fn,delay)=>setTimeout(fn,delay).unref()
},{filename:'private-agent'});
let source='{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"pcb"}|';
const server=spawn('python',['-c',"import sys;sys.path.insert(0,'.agents/skills/chatelectra-agent/scripts');import server;server.PORT=0;server.main()"],
  {cwd:root,windowsHide:true,stdio:['pipe','pipe','inherit']});
const reader=createInterface({input:server.stdout})[Symbol.asyncIterator]();
let id=0;
async function content(name,args={}) {
  server.stdin.write(JSON.stringify({jsonrpc:'2.0',method:'tools/call',id:++id,params:{name,arguments:args}})+'\n');
  const reply=JSON.parse((await reader.next()).value);
  assert.equal(reply.id,id);
  if(reply.result.isError) throw Error(reply.result.content[0].text);
  return reply.result.content;
}
async function call(name,args={}) {
  return JSON.parse((await content(name,args))[0].text);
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
  const initial=await call('online_sessions');
  assert.equal(initial.serverVersion,'0.13.0');
  var testPort=initial.port;
  assert.ok(testPort>0 && testPort!==18766);
  plugin.activate();
  let sid=await session(false);
  const invoke=(method,args)=>call('online_call',{session:sid,method,args});
  const native=(path,args=[],extra={})=>invoke('apiCall',{path,args,...extra});
  const list=await invoke('apiSearch',{query:'dmt_Project.createProject'});
  assert.equal(list.items[0].available,true);
  assert.ok((await invoke('apiSearch',{})).total>1000);
  assert.equal((await invoke('bridgeInfo')).version,'0.13.0');
  const target={projectId:'p',documentId:'pcb'};
  const capture=async args=>{
    const result=await content('online_call',{session:sid,method:'captureCanvas',args});
    assert.equal(result.length,2);
    assert.deepEqual(result[1],{type:'image',mimeType:'image/png',data:pixel});
    assert.ok(!result[0].text.includes(pixel));
    return JSON.parse(result[0].text);
  };
  const frame=await capture({...target,net:'N'});
  assert.equal(frame.kind,'PCB');
  assert.equal(frame.frameChanged,false);
  assert.equal(highlighted.size,0);
  const pcb=current;
  current={...pcb,uuid:'sheet',documentType:1,tabId:'sch-tab'};
  await assert.rejects(capture(target),/不符/);
  const sheet=await capture({...target,documentId:'sheet'});
  assert.equal(sheet.kind,'SCH_PAGE');
  assert.equal(sheet.unit,'0.01in');
  current=pcb;
  const snapshot=await invoke('nativeSnapshot',target);
  const prepared=await invoke('nativePrepare',{...target,sourceId:'original',
    source:source.replace('pcb','original')+'\n{"type":"NET","id":"N"}||{"name":"GND"}|'});
  assert.equal(prepared.expected,snapshot.guard);
  assert.ok(prepared.source.includes('pcb') && prepared.source.includes('GND'));
  const comparison=await invoke('nativeCompare',{...target,sourceId:'original',
    source:prepared.source.replace('pcb','original')});
  assert.equal(comparison.equal,false);
  assert.deepEqual(Object.keys(comparison.changes),['NET']);
  const copy={...target,requestId:'copy',expected:snapshot.guard,source:source+'\n{"type":"META","id":"META"}||{}|'};
  source=source.replace('"uuid"', '"client":"other","updateTime":42,"version":"42","uuid"');
  const refreshed=await invoke('nativeSnapshot',target);
  assert.notEqual(refreshed.sha256,snapshot.sha256);
  assert.equal(refreshed.guard,snapshot.guard);
  await assert.rejects(invoke('nativeReplace',copy));
  assert.equal((await native('dmt_Project.getCurrentProjectInfo')).result.uuid,'p');
  const create=()=>native('dmt_Project.createProject',['sample',{$undefined:true},'team1'],{requestId:'new1'});
  await assert.rejects(create(),/未授权/);
  plugin.pairWrites();
  sid=await session(true);
  await assert.rejects(invoke('nativeReplace',{...copy,source:source.replace('pcb','wrong')}),/文档头/);
  await assert.rejects(invoke('nativeReplace',{...copy,expected:'old'}),/摘要/);
  const ack=await invoke('nativeReplace',copy);
  assert.ok(ack.accepted && ack.after===ack.submitted && ack.before!==ack.after);
  await assert.rejects(invoke('nativeReplace',{...copy,requestId:'changed'}),/摘要/);
  const archive=await new JSZip().file('project2.json','{}').generateAsync({type:'nodebuffer'});
  const payload={projectId:'p',requestId:'import',name:'sample.epro2',base64:archive.toString('base64'),
    sha256:createHash('sha256').update(archive).digest('hex')};
  await assert.rejects(invoke('nativeImport',{...payload,sha256:'wrong'}),/摘要/);
  assert.equal((await invoke('nativeImport',payload)).result,true);
  await assert.rejects(invoke('nativeImport',payload),/requestId/);
  const poly=await native('pcb_MathPolygon.createPolygon',[['R',0,10,8,8,0,0]],{...target,requestId:'poly'});
  assert.equal((await native('pcb_MathPolygon.calculateWidth',[poly.result],{...target,requestId:'width'})).result,8);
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
  legacyServer=true;
  plugin.pairReadOnly();
  sid=await session(false);
  await assert.rejects(capture(target),/重新加载/);
  const oldFrame=await content('online_call',{session:sid,method:'captureBoard',args:{boardId:'pcb'}});
  assert.equal(oldFrame[1].type,'image');
  plugin.deactivate();
  await session(null);
  console.log('Agent EEXT + MCP auto startup, discovery, canvas images, highlight, authentication, SDK, write scope and readback OK');
} finally {
  clearTimeout(timer);
  for(const s of sockets.values()) s.close();
  server.stdin.end();
}
