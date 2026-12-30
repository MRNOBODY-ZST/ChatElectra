import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {readFile} from 'node:fs/promises';
import {createInterface} from 'node:readline';
import {setTimeout as wait} from 'node:timers/promises';
import vm from 'node:vm';
import {createHash} from 'node:crypto';
import JSZip from 'jszip';
import {serviceCommand} from './start-mcp.mjs';

const root=new URL('../../',import.meta.url);
const version='0.16.1';
const zip=await JSZip.loadAsync(await readFile(new URL(`extension/build/chatelectra-bridge-${version}-private.eext`,root)));
const manifest=JSON.parse(await zip.file('extension.json').async('string'));
assert.equal(manifest.version,version);
const code=await zip.file('dist/index.js').async('string');
const sockets=new Map();
const settings=new Map();
let confirm,notice,retry,pulse,elapsed=0;
class Clock extends Date {
  static now(){return Date.now()+elapsed;}
}
let creates=0,online=false,lines=0,legacyServer=false;
let current={uuid:'pcb',documentType:3,parentProjectUuid:'p',tabId:'pcb@p'};
const highlighted=new Set();
const pixel='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=';
class FileReader {
  async readAsDataURL(blob) {
    this.result='data:'+blob.type+';base64,'+Buffer.from(await blob.arrayBuffer()).toString('base64');
    this.onload();
  }
}
const menu={getAttribute:()=> 'Edit', __reactFiber$fixture:{memoizedProps:{
  menuMode:'16',menuConfig:{menuId:'mm-common-edit',defaultConfig:[{id:'Undo',command:'undo'}]}
}}};
const frame={contentWindow:{},getAttribute:key=>key==='c_dbid'?'pcb@p':'3'};
const document={
  getElementById:id=>id==='frame_pcb@p'?frame:null,
  querySelectorAll:selector=>selector.startsWith('#top-bar-react')?[menu]:[]
};
let pour=true;
const dispatched=[];
const gVars={
  messageBus:{publish:(topic,args)=>dispatched.push([topic,...args])},
  windowBridge:{
    rpcCall(topic,_,target){
      assert.equal(target,frame.contentWindow);
      const responses={
        getTabIdAndDocType:{tabId:'pcb@p',docType:3},
        'pcb/editor/getPrimitiveObj':{COPPEROUTLINE:{primitive:'COPPEROUTLINE',isVisible:pour,isPick:true}},
        'pcb/getFilterConfig':{CopperOutline:pour,CopperFilled:pour},
        getPcbScene:[2]
      };
      assert.ok(Object.hasOwn(responses,topic));
      return {message:responses[topic]};
    },
    publish(topic,args,target){
      assert.equal(target,frame.contentWindow);
      assert.equal(topic,'applyFilter');
      const [item]=args[0][0].lists;
      assert.equal(item.key,'POUR');
      pour=item.visible;
    }
  }
};
const eda={
  sys_Storage:{
    getExtensionUserConfig:key=>settings.get(key),
    async setExtensionUserConfig(key,value){settings.set(key,value);return true;}
  },
  sys_Dialog:{
    showConfirmationMessage(message,title,ok,cancel,callback){confirm=callback;},
    showInformationMessage(message,title){notice={message,title};}
  },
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
    getCurrentProjectInfo(){return {uuid:current.parentProjectUuid};}
  },
  dmt_Board:{getAllBoardsInfo:()=>[]},
  dmt_Schematic:{getAllSchematicsInfo:()=>[]},
  dmt_Pcb:{getAllPcbsInfo:()=>[{uuid:'pcb',name:'test',parentProjectUuid:'p'}]},
  dmt_SelectControl:{getCurrentDocumentInfo:()=>current},
  dmt_EditorControl:{
    getSplitScreenTree:()=>({id:'one',tabs:[current]}),
    getCurrentRenderedAreaImage(tabId){
      assert.equal(tabId,current.tabId);
      return new Blob([Buffer.from(pixel,'base64')],{type:'image/png'});
    }
  },
  pcb_Net:{
    getAllNets:()=>[{net:'P',length:42},{net:'N',length:49}],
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
  pcb_Layer:{getAllLayers:()=>[{id:1,type:'SIGNAL',layerStatus:1,locked:false}]},
  pcb_Drc:{getAllEqualLengthNetGroups:()=>[],getAllDifferentialPairs:()=>[{name:'DIFF',positiveNet:'P',negativeNet:'N'}]},
  pcb_Primitive:{findPrimitives:()=>({items:[],hasMore:false,total:0})},
  pcb_PrimitiveLine:{create(){lines++;return {id:'L1'};}}
};
function loadPlugin() {
  return vm.runInNewContext(code+'\nedaEsbuildExportName',{
    eda,crypto,File,FileReader,Blob,atob,Date:Clock,document,gVars,clearTimeout,
    setTimeout(fn,delay){
      if(delay===5000)retry=fn;
      else if(delay===10000)pulse=fn;
      else return setTimeout(fn,delay).unref();
    }
  },{filename:'private-agent'});
}
const plugin=loadPlugin();
for(const view of ['home','pcb','sch']){
  const items=manifest.headerMenus[view][0].menuItems;
  for(const name of ['allowAlways','revokeAlways','pairReadOnly','pairWrites']){
    assert.ok(items.some(item=>item.registerFn===name));
    assert.equal(typeof plugin[name],'function');
  }
}
let source='{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"pcb"}|';
const clients=[];
function client(port) {
  const python=serviceCommand(['.agents/skills/chatelectra-agent/scripts/server.py']);
  const server=spawn(python,['-c',"import sys;sys.path.insert(0,'.agents/skills/chatelectra-agent/scripts');import server;server.PORT=int(sys.argv[1]);server.main()",String(port)],
    {cwd:root,windowsHide:true,stdio:['pipe','pipe','inherit']});
  clients.push(server);
  const reader=createInterface({input:server.stdout})[Symbol.asyncIterator]();
  let id=0;
  async function content(name,args={}) {
    server.stdin.write(JSON.stringify({jsonrpc:'2.0',method:'tools/call',id:++id,params:{name,arguments:args}})+'\n');
    const reply=JSON.parse((await reader.next()).value);
    assert.equal(reply.id,id);
    if(reply.result.isError) throw Error(reply.result.content[0].text);
    return reply.result.content;
  }
  return {content,call:async(name,args)=>JSON.parse((await content(name,args))[0].text)};
}
const {content,call}=client(0);
async function session(write,previous) {
  for(let i=0;i<80;i++){
    const list=(await call('online_sessions')).sessions;
    if(write===null && !list.length)return;
    if(list.length===1 && list[0].write===write && list[0].session!==previous)return list[0].session;
    await wait(40);
  }
  assert.fail('session did not converge');
}
async function loseConnection(){
  retry=undefined;
  Array.from(sockets.values()).at(-1).close();
  await session(null);
  // Advance past the heartbeat deadline without waiting 30 s per disconnect.
  elapsed+=30000;
  pulse();
  assert.equal(typeof retry,'function');
  return retry;
}
const timer=setTimeout(()=>clients.forEach(server=>server.kill()),20000);
try {
  const initial=await call('online_sessions');
  assert.equal(initial.serverVersion,'0.16.0');
  assert.equal(initial.multiAgent,true);
  var testPort=initial.port;
  assert.ok(testPort>0 && testPort!==18766);
  plugin.activate();
  let sid=await session(false);
  const peer=client(testPort);
  assert.equal((await peer.call('online_sessions')).sessions[0].session,sid);
  const invoke=(method,args)=>call('online_call',{session:sid,method,args});
  const native=(path,args=[],extra={})=>invoke('apiCall',{path,args,...extra});
  const list=await invoke('apiSearch',{query:'dmt_Project.createProject'});
  assert.equal(list.items[0].available,true);
  assert.ok((await invoke('apiSearch',{})).total>1000);
  const info=await invoke('bridgeInfo');
  assert.equal(info.version,version);
  const filtered=await call('online_sessions',{session:sid,methods:['previewPlacement','applyPlacementCopy']});
  assert.equal(filtered.sessions.length,1);
  assert.deepEqual(filtered.sessions[0].unavailableMethods,['applyPlacementCopy']);
  assert.deepEqual(filtered.sessions[0].methods.map(m=>m.name),['previewPlacement']);
  assert.match(filtered.sessions[0].methods[0].description,/projectId.*unit.*axes/);
  assert.equal(info.authorization,'readOnly');
  assert.ok(['inspectLengthGroup','inspectLengthDelay','previewLengthTune'].every(n=>info.tools.includes(n)));
  assert.ok(!info.tools.includes('applyLengthTuneCopy') && info.capabilities.lengthTuneCopy===false);
  assert.ok(!info.tools.includes('allowAlways'));
  const target={projectId:'p',documentId:'pcb'};
  const editorReads=['listEditorPages','switchEditorPage','openPcbPreview','listEditorCommands',
    'inspectPcbFilters','inspectSchematicFilters','inspectPcbLayers'];
  const editorWrites=['setPcbFilters','setSchematicFilters','setPourVisibility','setPcbLayers','pcbTuning','runEditorCommand'];
  assert.ok(editorReads.every(name=>info.tools.includes(name)));
  for (const name of editorWrites) {
    assert.ok(!info.tools.includes(name));
    await assert.rejects(invoke(name,{}),/未开放/);
  }
  assert.equal((await invoke('listEditorPages',{})).active.documentId,'pcb');
  assert.equal((await invoke('listEditorCommands',target)).commands[0].requiresConfirmation,true);
  assert.equal((await invoke('inspectPcbFilters',{boardId:'pcb'})).filters[0].visible,true);
  const header=source;
  for (const [id,y] of [['P',0],['N',12]]) {
    source+='\n'+JSON.stringify({type:'LINE',id})+'||'+JSON.stringify({
      netName:id,layerId:1,startX:0,endX:300,startY:y,endY:y,width:4,locked:false
    })+'|';
  }
  const preview=await invoke('previewLengthTune',{...target,lineIds:['P','N'],addMil:20,
    side:'left',maxHeightMil:40,spacingMil:10,lobes:1,clearanceMil:5});
  assert.equal(preview.canApply,false);
  assert.equal(preview.previewId,undefined);
  assert.equal(preview.paths.length,2);
  assert.ok(preview.paths.every(p=>Math.abs(p.addedMil-20)<1e-5));
  assert.equal(lines,0);
  source=header;
  const capture=async args=>{
    const result=await content('online_call',{session:sid,method:'captureCanvas',args});
    assert.equal(result.length,2);
    assert.deepEqual(result[1],{type:'image',mimeType:'image/png',data:pixel});
    assert.ok(!result[0].text.includes(pixel));
    return JSON.parse(result[0].text);
  };
  const [frame,otherInfo]=await Promise.all([
    capture({...target,net:'N'}),peer.call('online_call',{session:sid,method:'bridgeInfo'})
  ]);
  assert.equal(otherInfo.authorization,'readOnly');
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
  assert.equal((await invoke('bridgeInfo')).authorization,'once');
  const granted=(await invoke('bridgeInfo')).tools;
  assert.ok([...editorReads,...editorWrites,'applyLengthTuneCopy'].every(name=>granted.includes(name)));
  const hidden=await invoke('setPourVisibility',{boardId:'pcb',visible:false});
  assert.deepEqual(hidden.pourDisplay,{outline:false,filled:false});
  assert.equal(hidden.filters[0].selectable,true);
  assert.equal(pour,false);
  const measured=await invoke('pcbTuning',{boardId:'pcb',action:'inspect'});
  assert.equal(measured.differentialPairs[0].differenceMil,7);
  const command={...target,command:'undo'};
  await assert.rejects(invoke('runEditorCommand',command),/requestId/);
  await assert.rejects(invoke('runEditorCommand',{...command,requestId:'missing-confirm'}),/CONFIRM_EDIT/);
  assert.equal(dispatched.length,0);
  const confirmed={...command,confirm:'undo',requestId:'undo-1'};
  const dispatchedOnce=await invoke('runEditorCommand',confirmed);
  assert.equal(dispatchedOnce.state,'dispatched');
  assert.equal(dispatchedOnce.verified,false);
  assert.equal(dispatchedOnce.requestId,confirmed.requestId);
  await assert.rejects(invoke('runEditorCommand',confirmed),/requestId/);
  assert.deepEqual(dispatched,[['doCommand_ui','undo',undefined]]);
  await assert.rejects(invoke('applyLengthTuneCopy',{...target,previewId:'missing',requestId:'test-copy'}),/预览/);
  await assert.rejects(native('sys_Storage.setExtensionUserConfig',['key',true]),/未授权/);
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
  await assert.rejects(peer.call('online_call',{session:sid,method:'apiCall',args:{
    path:'dmt_Project.createProject',args:['sample',{$undefined:true},'team1'],requestId:'new1'
  }}),/requestId/);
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
  assert.equal(settings.size,0);
  (await loseConnection())();
  sid=await session(false);
  await assert.rejects(create(),/未授权/);

  plugin.allowAlways();
  await confirm(false);
  assert.equal(settings.size,0);
  assert.equal(await session(false),sid);
  plugin.allowAlways();
  (await loseConnection())();
  sid=await session(false);
  await confirm(true);
  sid=await session(true);
  assert.equal((await invoke('bridgeInfo')).authorization,'persistent');
  await assert.rejects(invoke('runEditorCommand',confirmed),/requestId/);
  assert.equal(settings.size,1);
  const [[key,grant]]=settings;
  plugin.showStatus();
  assert.match(notice.message,/已开启/);
  await assert.rejects(native('sys_Storage.setExtensionUserConfig',[key,false]),/未授权/);
  (await loseConnection())();
  sid=await session(true);
  await assert.rejects(line('pcb'),/requestId/);
  plugin.pairReadOnly();
  sid=await session(false);
  (await loseConnection())();
  sid=await session(false);
  await assert.rejects(create(),/未授权/);
  plugin.deactivate();
  await session(null);
  plugin.activate();
  sid=await session(true);
  const staleRetry=await loseConnection();
  plugin.disconnectOnline();
  staleRetry();
  await session(null);

  // A fresh extension instance in a different project shares only user settings.
  const other=loadPlugin();
  current={...pcb,parentProjectUuid:'p2',uuid:'pcb2'};
  other.activate();
  sid=await session(true);
  assert.equal((await invoke('bridgeInfo')).authorization,'persistent');
  await assert.rejects(line('pcb'),/工程 UUID/);
  const draw=()=>native('pcb_PrimitiveLine.create',['SIG',1,0,0,10,10,6],
    {projectId:'p2',documentId:'pcb2',requestId:'new-project'});
  assert.equal((await draw()).result.id,'L1');
  // Revocation in another window must stop the next request before it reaches EDA.
  settings.set(key,false);
  await assert.rejects(native('pcb_PrimitiveLine.create',['SIG',1,0,0,10,10,6],
    {projectId:'p2',documentId:'pcb2',requestId:'after-revoke'}),/连接中断/);
  sid=await session(false);
  assert.equal(lines,2);
  other.allowAlways();
  await confirm(true);
  sid=await session(true);
  await other.revokeAlways();
  sid=await session(false);
  assert.equal(settings.get(key),false);
  other.deactivate();
  await session(null);
  current=pcb;

  settings.set(key,'true');
  plugin.deactivate();
  plugin.activate();
  sid=await session(false);
  const storage=eda.sys_Storage;
  eda.sys_Storage={...storage,setExtensionUserConfig:async()=>false};
  plugin.allowAlways();
  await confirm(true);
  sid=await session(false,sid);
  assert.match(notice.title,/未能确认始终允许/);
  eda.sys_Storage={...storage,setExtensionUserConfig:async()=>true};
  plugin.allowAlways();
  await confirm(true);
  sid=await session(false,sid);
  assert.match(notice.title,/未能确认始终允许/);
  settings.set(key,grant);
  eda.sys_Storage=undefined;
  plugin.deactivate();
  plugin.activate();
  sid=await session(false,sid);
  await plugin.revokeAlways();
  sid=await session(false,sid);
  assert.match(notice.title,/未能确认撤销/);
  eda.sys_Storage=storage;
  await plugin.revokeAlways();
  sid=await session(false,sid);
  plugin.allowAlways();
  const pending=confirm(true);
  plugin.disconnectOnline();
  await pending;
  await session(null);
  assert.equal(settings.get(key),grant);
  plugin.allowAlways();
  const enabling=confirm(true);
  const revoking=plugin.revokeAlways();
  await Promise.all([enabling,revoking]);
  sid=await session(false);
  assert.equal(settings.get(key),false);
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
  console.log('Agent EEXT + MCP startup, canvas, authentication, SDK, one-time/persistent grants, reconnect, revocation and failure handling OK');
} finally {
  clearTimeout(timer);
  for(const s of sockets.values()) s.close();
  for(const server of clients) server.stdin.end();
}
