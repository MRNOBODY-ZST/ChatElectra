import type { OnlineMethods } from './online';
import { installTransfers } from './native-transfer';
import { installCanvasReview } from './agent-canvas';
import type { BoardWriteGate } from './board-copy';
import { installLengthInspection } from './length-inspect';
import { installDelayInspector } from './length-delay';
import { createLengthTuning } from './length-tune';

interface Signature {
  signature:string; summary:string; min:number; max:number|null; callbacks:number[];
}
declare const SDK_CATALOG: Record<string, Signature[]>;
declare const SDK_VERSION: string;

const safeSystem = new Set(['sys_Environment','sys_Unit','sys_Math']);
const reads = new Set(['dmt_Project.waitForReady']);
const blockedKeys = new Set(['__proto__','prototype','constructor']);
function unpack(value:unknown,api:EDA):unknown {
  if (Array.isArray(value)) return value.map(v=>unpack(v,api));
  if (value && typeof value==='object') {
    const entries = Object.entries(value);
    if (entries.length===1 && entries[0][0]==='$undefined' && entries[0][1]===true) return undefined;
    if (entries.some(([k])=>blockedKeys.has(k))) throw Error('非法字段');
    if (entries.length===1 && ['$polygon','$complexPolygon'].includes(entries[0][0])) {
      const [kind,source]=entries[0];
      if (!Array.isArray(source)) throw Error('需要多边形源数组');
      const polygon=kind==='$polygon' ? api.pcb_MathPolygon.createPolygon(source) :
        api.pcb_MathPolygon.createComplexPolygon(source);
      if (!polygon) throw Error('多边形创建失败');
      return polygon;
    }
    return Object.fromEntries(entries.map(([k,v])=>[k,unpack(v,api)]));
  }
  return value;
}

export function nativeApi(api:EDA, gate:BoardWriteGate) {
  const used = new Set<string>();
  const installTuning = createLengthTuning(api, gate, used);
  function inspect(path:string) {
    const [module,name] = path.split('.');
    const signatures = SDK_CATALOG[path];
    const system = module.startsWith('sys_');
    const query = module.startsWith('dmt_') && /^(get|is|list)/.test(name) ||
      /^(pcb|sch|pnl)_Primitive/.test(module) && ['get','getAll','getAllIds'].includes(name);
    const mode = system && !safeSystem.has(module) ? 'restricted' :
      system || reads.has(path) || query ? 'read' : 'write';
    let available = false;
    try { available = typeof (api as any)[module]?.[name]==='function'; } catch { /* optional module */ }
    return {path,signatures,mode,available};
  }
  return (methods:OnlineMethods, write:boolean) => {
    installCanvasReview(api, methods);
    installLengthInspection(api, methods);
    installDelayInspector(api, methods);
    installTuning(methods, write);
    installTransfers(api,methods,write,used,gate);
    methods.set('apiSearch',{description:'搜索官方 SDK 路径和签名，分屏返回宿主可用性与权限',
      params:[['query','string','模块、方法或说明'],['offset','number','起始位置']],
      invoke:async (input:any={})=>{
        const {query='',offset=0}=input;
        if (typeof query!=='string' || !Number.isSafeInteger(offset) || offset<0) throw Error('查询参数错误');
        const paths = Object.keys(SDK_CATALOG).filter(p=>p.toLowerCase().includes(query.toLowerCase()) ||
          SDK_CATALOG[p].some(s=>s.summary.includes(query)));
        return {sdk:SDK_VERSION,total:paths.length,offset,hasMore:offset+20<paths.length,
          items:paths.slice(offset,offset+20).map(inspect)};
      }});
    methods.set('apiCall',{description:'按 apiSearch 签名调用。写入需 requestId 和当前 projectId，画布操作还需 documentId。返回 jobId 后调用锁已释放，切页或写入前先核对作业终态。',
      params:[['path','string','如 pcb_PrimitiveVia.create',true],['args','array','位置参数'],
        ['requestId','string','唯一写入编号'],['projectId','string','工程 UUID'],['documentId','string','文档 UUID']],
      invoke:async (input:any={})=>{
        const {path,args=[],projectId,documentId,requestId}=input;
        if (typeof path!=='string' || !Object.hasOwn(SDK_CATALOG,path) || !Array.isArray(args)) throw Error('未知 API 或参数格式错误');
        const {signatures,mode,available}=inspect(path);
        if (mode==='restricted' || (mode==='write' && !write)) throw Error('当前连接未授权');
        if (!available) throw Error('宿主未提供该方法');
        const values=args.map(arg=>unpack(arg,api));
        if (!signatures.some(s=>args.length>=s.min && (s.max===null || args.length<=s.max) &&
          s.callbacks.every(i=>values[i]===undefined))) throw Error('不匹配签名或需要原生回调');
        const [module,name]=path.split('.');
        const create=path==='dmt_Project.createProject';
        // Serialize SDK writes with the official bridge and copy tools. A raw
        // startAuto* call returns a handle, not a completed job; it must remain
        // possible to poll or cancel that job after a client reconnects.
        const release=mode==='write' ? gate.acquire('apiCall '+path) : undefined;
        try {
          if (mode==='write') {
            if (typeof requestId!=='string'||!requestId.trim()||used.has(requestId)) throw Error('需要新的 requestId，已发请求请先回读');
            if (create) {
              if (!api.sys_Environment.isOnlineMode()) throw Error('需要在线模式');
              if (typeof values[0]!=='string'||!values[0].trim()||
                (values[1]!==undefined && (typeof values[1]!=='string' || !/^[a-zA-Z0-9-]+$/.test(values[1])))) throw Error('工程名称无效');
            } else if (path==='dmt_Project.openProject') {
              if (!projectId || projectId!==values[0]) throw Error('目标工程 UUID 不符');
            } else {
              if (!projectId || (await api.dmt_Project.getCurrentProjectInfo())?.uuid!==projectId) throw Error('工程 UUID 不符');
              if (path==='dmt_Project.moveProjectToFolder' && values[0]!==projectId) throw Error('目标工程 UUID 不符');
              if (/^(pcb|sch|pnl)_/.test(module) &&
                  (!documentId || (await api.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==documentId)) throw Error('文档 UUID 不符');
            }
            used.add(requestId);
          }
          const owner=(api as any)[module];
          let result;
          try { result=await owner[name](...values); }
          catch (error) {
            if (mode==='write') throw Error(`${requestId} 结果未确认，请先回读，勿重复写入。 ${String(error)}`);
            throw error;
          }
          if (create) {
            if (!result || typeof result!=='string') throw Error('未取得工程 UUID，先查工程列表');
            try {
              await api.dmt_Project.waitForReady?.(result);
              const info=await api.dmt_Project.getProjectInfo(result);
              return {requestId,projectId:result,verified:info?.uuid===result && info?.friendlyName===values[0],info};
            } catch { return {requestId,projectId:result,verified:false}; }
          }
          if (typeof Blob!=='undefined' && result instanceof Blob) throw Error('返回二进制数据，需专用导出接口，请勿重发写入');
          if (result && module==='pcb_MathPolygon' && typeof result.getSource==='function') {
            result={[name==='createComplexPolygon'?'$complexPolygon':'$polygon']:result.getSource()};
          }
          return {path,requestId,result:result===undefined ? {$undefined:true} : result};
        } finally { release?.(); }
      }});
  };
}
