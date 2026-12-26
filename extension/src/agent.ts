import { sha256 } from 'js-sha256';
import { registerBridge } from './index';
import { createBoardReview } from './review';
import { nativeApi } from './agent-api';
import type { OnlineMethods } from './online';

declare const AGENT_KEY:string;
const sign=(s:string)=>sha256.hmac(AGENT_KEY,s);
const all:OnlineMethods=new Map();
const read=new Set(['bridgeInfo','listProjectBoards','openProjectBoard','inspectBoard','inspectSelection',
  'inspectNet','inspectRegion','inspectNetRules','diagnoseConnection','locateObject','captureBoard',
  'runDrc','previewPlacement','previewEcoRoute','pinReviewSource','compareReviewBoard']);
const writes=new Set(['createProjectBoard','createLocalProject','applyPlacementCopy','applyEcoRouteCopy',
  'routePathCopy','routePathsCopy']);
let review:ReturnType<typeof createBoardReview>;
let addNative:ReturnType<typeof nativeApi>;
let active='', status='已断开', generation=0, busy=false;
export function disconnectOnline() {
  generation++;
  const id=active;
  active='';
  status='已断开';
  if (id) try { eda.sys_WebSocket.close(id); } catch { /* disconnected */ }
}
function connect(write=false) {
  disconnectOnline();
  const id=active='ChatElectra-'+Date.now()+'-'+generation;
  const allowed=new Map([...all].filter(([name])=>read.has(name)||(write && writes.has(name))));
  addNative(allowed,write);
  const send=(obj:unknown)=>{ if (id===active) eda.sys_WebSocket.send(id,JSON.stringify(obj)); };
  let challenge='', ready=false, canvasImages=false, sequence=0, last=Date.now();
  function retry() {
    if (active!==id) return;
    disconnectOnline();
    status='等待本机 MCP，自动重连只读模式';
    const epoch=generation;
    setTimeout(()=>{ if (generation===epoch) connect(); },5000);
  }
  function pulse() {
    if (active!==id) return;
    if (Date.now()-last>25000) return retry();
    try { if (ready) send({ping:true}); } catch { return retry(); }
    setTimeout(pulse,10000);
  }
  status='连接本机 MCP 中';
  try {
    eda.sys_WebSocket.register(id,'ws://127.0.0.1:18766/agent',async event=>{
      if (active!==id) return;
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
          status=write?'已连接，允许工程操作':'已连接，只读';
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
          if (req.method==='bridgeInfo') data={...data as object,tools:[...allowed.keys()],
            capabilities:{regionPourState:true,schematicBoardCopy:write,pairedCopyBottomRefill:false}};
          send({id:req.id,data});
        } catch (error) { send({id:req.id,error:String(error)}); }
        finally { busy=false; }
      } catch { retry(); }
    });
    setTimeout(pulse,10000);
  } catch { retry(); }
}
export function activate() {
  if (!review) {
    review=createBoardReview(eda);
    registerBridge(eda,review,all);
    addNative=nativeApi(eda);
    connect();
  }
}
export function deactivate(){disconnectOnline();}
export function pairReadOnly(){activate();connect();}
export function pairWrites(){activate();connect(true);}
export function showStatus(){activate();eda.sys_Dialog.showInformationMessage(status,'ChatElectra 本机 Agent');}
export function pinReviewSource(){activate();return review.pinMenu();}
export function compareReviewBoard(){activate();return review.compareMenu();}
