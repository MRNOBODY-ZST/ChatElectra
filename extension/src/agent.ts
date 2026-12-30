import { sha256 } from 'js-sha256';
import { registerBridge } from './index';
import { createBoardReview } from './review';
import { nativeApi } from './agent-api';
import { createBoardWriteGate } from './board-copy';
import { onlineReads, type OnlineMethods } from './online';

declare const AGENT_KEY:string;
const sign=(s:string)=>sha256.hmac(AGENT_KEY,s);
// Extension user settings can outlive a build. A different local key needs a fresh opt-in.
const grantKey='chatElectraAgentWritesV1';
const grantToken=sign('ChatElectra:local-agent:remember-writes:v1');
function remembered():boolean|undefined {
  try { return eda.sys_Storage.getExtensionUserConfig(grantKey)===grantToken; }
  catch { return undefined; }
}
const all:OnlineMethods=new Map();
const writes=new Set(['createProjectBoard','createLocalProject','applyPlacementCopy','applyEcoRouteCopy',
  'routePathCopy','routePathsCopy','setSchematicFilters','setPcbFilters','setPourVisibility','setPcbLayers',
  'pcbTuning','runEditorCommand']);
// Some menu actions change the active document immediately. Keep the same
// replay guard across authenticated reconnects for this plugin instance.
const commandIds=new Set<string>();
let review:ReturnType<typeof createBoardReview>;
let addNative:ReturnType<typeof nativeApi>;
let active='', status='已断开', generation=0, busy=false;
let started=false, menuAction=0;
function initialize() {
  if (review) return;
  const nextReview=createBoardReview(eda);
  const gate=createBoardWriteGate();
  addNative=nativeApi(eda,gate);
  registerBridge(eda,nextReview,all,gate);
  review=nextReview;
}
function closeConnection() {
  generation++;
  const id=active;
  active='';
  status='已断开';
  if (id) try { eda.sys_WebSocket.close(id); } catch { /* disconnected */ }
}
function connect(mode:'auto'|'readOnly'|'once'='auto') {
  initialize();
  started=true;
  closeConnection();
  const persistent=mode!=='readOnly' && remembered()===true;
  const write=persistent || mode==='once';
  const authorization=persistent?'persistent':write?'once':'readOnly';
  const id=active='ChatElectra-'+Date.now()+'-'+generation;
  const allowed=new Map([...all].filter(([name])=>onlineReads.has(name)||(write && writes.has(name))));
  const command=allowed.get('runEditorCommand');
  if (command) allowed.set('runEditorCommand',{
    ...command,
    params:[...command.params,['requestId','string','本次命令的唯一编号，结果未知时先回读',true]],
    async invoke(input) {
      if (!input || typeof input!=='object' || Array.isArray(input)) throw Error('需要命令参数和 requestId');
      const {requestId,...args}=input as Record<string,unknown>;
      if (typeof requestId!=='string' || !requestId.trim() || commandIds.has(requestId)) {
        throw Error('需要新的命令 requestId，已发请求请先回读');
      }
      commandIds.add(requestId);
      return {...await command.invoke(args) as object,requestId};
    }
  });
  addNative(allowed,write);
  const send=(obj:unknown)=>{ if (id===active) eda.sys_WebSocket.send(id,JSON.stringify(obj)); };
  let challenge='', ready=false, canvasImages=false, sequence=0, last=Date.now();
  function retry() {
    if (active!==id) return;
    closeConnection();
    status='等待本机 MCP 自动重连';
    const epoch=generation;
    // A one-off grant expires on disconnect. A read-only override survives retries.
    setTimeout(()=>{ if (generation===epoch) connect(mode==='readOnly'?'readOnly':'auto'); },5000);
  }
  function expired() {
    if (!persistent || remembered()===true) return false;
    connect('readOnly');
    return true;
  }
  function pulse() {
    if (active!==id || expired()) return;
    if (Date.now()-last>25000) return retry();
    try { if (ready) send({ping:true}); } catch { return retry(); }
    setTimeout(pulse,10000);
  }
  status='连接本机 MCP 中';
  try {
    eda.sys_WebSocket.register(id,'ws://127.0.0.1:18766/agent',async event=>{
      if (active!==id || expired()) return;
      try {
        const msg=JSON.parse(event.data);
        if (!challenge) {
          if (!/^[0-9a-f]{64}$/.test(msg.nonce)) return retry();
          const salt=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
          challenge=msg.nonce+salt+Number(write);
          return send({salt,write,proof:sign('client'+challenge),
            methods:[...allowed].map(([name,{description,params}])=>({name,description,params}))});
        }
        if (!ready) {
          if (msg.proof!==sign('server'+challenge)) return retry();
          // An older MCP would send the entire Base64 string into the model's text context.
          canvasImages=msg.canvasImages===true;
          ready=true;
          status=persistent?'已连接，始终允许工程操作':write?'已连接，仅本次允许工程操作':'已连接，只读';
          return;
        }
        last=Date.now();
        if (msg.pong) return;
        if (msg.proof!==sign(challenge+msg.payload)) return retry();
        const req=JSON.parse(msg.payload);
        if (req.id!==++sequence) return retry();
        if (busy) return send({id:req.id,error:'上一请求尚未结束'});
        busy=true;
        try {
          const method=allowed.get(req.method);
          if (!method) throw Error('未授权方法');
          if (req.method==='captureCanvas' && !canvasImages) throw Error('请重新加载本机 Agent MCP 0.13.0 或以上版本');
          let data=await method.invoke(req.args);
          if (req.method==='bridgeInfo') data={...data as object,authorization,tools:[...allowed.keys()],
            capabilities:{regionPourState:true,schematicBoardCopy:write,pairedCopyBottomRefill:false,
              lengthInspection:true,lengthTunePreview:true,lengthTuneCopy:write}};
          send({id:req.id,data});
        } catch (error) { send({id:req.id,error:String(error)}); }
        finally { busy=false; }
      } catch { retry(); }
    });
    setTimeout(pulse,10000);
  } catch { retry(); }
}
// Serialize menu changes. Only the latest action may reconnect this window.
let saving=Promise.resolve(false);
async function setAlways(allow:boolean) {
  disconnectOnline();
  const epoch=generation;
  status='正在保存本机 Agent 设置';
  saving=saving.then(async()=>{
    const value=allow?grantToken:false;
    try {
      return await eda.sys_Storage.setExtensionUserConfig(grantKey,value)===true &&
        eda.sys_Storage.getExtensionUserConfig(grantKey)===value;
    } catch { return false; }
  });
  const saved=await saving;
  if (generation===epoch) {
    connect(saved && allow?'auto':'readOnly');
    if (saved) eda.sys_Message?.showToastMessage(allow?'已开启始终允许本机 Agent 操作工程':'已撤销始终允许，本窗口已切换为只读');
  }
  if (!saved) eda.sys_Dialog.showInformationMessage(
    '无法确认已保存设置。请检查 EDA 登录状态和扩展配置，重试后再核对桥接状态。其他窗口和下次启动可能仍沿用原设置。',
    allow?'未能确认始终允许':'未能确认撤销');
}
export function allowAlways() {
  // Background retries must not dismiss a confirmation while the user is reading it.
  const action=++menuAction;
  eda.sys_Dialog.showConfirmationMessage(
    '允许通过当前密钥验证的本机 Agent 操作所有工程，包括新建和以后打开的工程。断线重连后仍有效，在线工程的修改可能同步到云端。\n可在 ChatElectra 菜单撤销。',
    '始终允许本机 Agent 操作工程？','始终允许','取消',confirmed=>{
      if (confirmed===true && menuAction===action) return setAlways(true);
    });
}
export function revokeAlways(){return setAlways(false);}
export function activate(){if (!started) connect();}
export function disconnectOnline(){menuAction++;closeConnection();}
export function deactivate(){started=false;disconnectOnline();}
export function pairReadOnly(){menuAction++;connect('readOnly');}
export function pairWrites(){menuAction++;connect('once');}
export function showStatus(){
  const enabled=remembered();
  eda.sys_Dialog.showInformationMessage(status+'\n始终允许本机 Agent 操作工程'+
    (enabled===undefined?'（无法读取设置）':enabled?'（已开启）':'（已关闭）'),'ChatElectra 本机 Agent');
}
export function pinReviewSource(){initialize();return review.pinMenu();}
export function compareReviewBoard(){initialize();return review.compareMenu();}
