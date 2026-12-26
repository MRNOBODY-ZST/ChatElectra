import {sha256} from 'js-sha256';
import type {OnlineMethods} from './online';

interface Target {projectId:string;documentId:string}
async function focus(api:EDA, t:Target) {
  const project=await api.dmt_Project.getCurrentProjectInfo();
  const doc=await api.dmt_SelectControl.getCurrentDocumentInfo();
  if (!t.projectId || !t.documentId || project?.uuid!==t.projectId || !doc?.tabId ||
      doc.parentProjectUuid!==t.projectId || doc.uuid!==t.documentId || ![1,3].includes(doc.documentType))
    throw Error('工程或 PCB / 原理图页不符');
  return doc;
}
function validate(source:string, kind:string, uuid:string) {
  let heads=0;
  for (const row of source.split(/\r?\n/)) {
    if (!row.trim()) continue;
    const pos=row.indexOf('||');
    if (pos<1) throw Error('无效记录');
    const h=JSON.parse(row.slice(0,pos));
    const body=JSON.parse(row.slice(pos+2,row.endsWith('|')?-1:undefined));
    if (h.type==='DOCHEAD') {
      if (++heads!==1 || body.docType!==kind || (body.uuid && body.uuid!==uuid)) throw Error('文档头不符');
    } else if (!heads || !h.type) throw Error('文档记录不符');
    if (h.type==='META' && body.uuid && body.uuid!==uuid) throw Error('META 身份不符');
  }
  if (!heads) throw Error('缺少文档头');
}

// V4.1.128 assigns a new client and timestamp even on consecutive reads.
function guard(source:string) {
  return sha256(source.split('\n').map(row=>{
    const pos=row.indexOf('||');
    if(pos<0 || JSON.parse(row.slice(0,pos)).type!=='DOCHEAD') return row;
    const body=JSON.parse(row.slice(pos+2).trim().replace(/\|$/,''));
    delete body.client;
    delete body.updateTime;
    delete body.version;
    return row.slice(0,pos+2)+JSON.stringify(body);
  }).join('\n'));
}

export function installTransfers(api:EDA, methods:OnlineMethods, write:boolean, used:Set<string>) {
  const target=[['projectId','string','当前工程',true],['documentId','string','当前文档',true]];
  const request=['requestId','string','唯一请求号',true];
  const claim=(id:string)=>{
    if (typeof id!=='string'||!id.trim()||used.has(id)) throw Error('缺少或重复 requestId');
    used.add(id);
  };
  async function snapshot(t:Target) {
    const doc=await focus(api,t);
    const source=await api.sys_FileManager.getDocumentSource();
    if (!source || (await focus(api,t)).tabId!==doc.tabId) throw Error('读取失败或标签已变');
    const kind=doc.documentType===3?'PCB':'SCH_PAGE';
    validate(source,kind,t.documentId);
    return {kind,source,sha256:sha256(source),guard:guard(source),tabId:doc.tabId,documentId:doc.uuid,projectId:doc.parentProjectUuid};
  }
  methods.set('nativeSnapshot',{description:'读取已绑定 PCB 或原理图页原生源码及 SHA256',params:target,invoke:async(t:any)=>snapshot(t)});
  methods.set('nativeFootprints',{description:'读取当前 PCB 内嵌封装源码',params:target,invoke:async(t:any)=>{
    const doc=await focus(api,t);
    if(doc.documentType!==3) throw Error('需要 PCB');
    const result=await api.sys_FileManager.getDocumentFootprintSources();
    if ((await focus(api,t)).tabId!==doc.tabId) throw Error('标签已变');
    return result;
  }});
  if (!write) return;
  methods.set('nativeReplace',{description:'仅替换与预读 SHA256 一致的目标画布，不自动保存。回读验证再保存。',
    params:[...target,request,['expected','string','目标原摘要',true],['source','string','目标文档单段源码',true]],
    invoke:async(t:any)=>{
      const before=await snapshot(t);
      if (t.expected!==before.guard && t.expected!==before.sha256) throw Error('目标摘要已变');
      validate(t.source,before.kind,t.documentId);
      if ((await focus(api,t)).tabId!==before.tabId) throw Error('标签已变');
      claim(t.requestId);
      const accepted=await api.sys_FileManager.setDocumentSource(t.source);
      const after=await snapshot(t);
      return {requestId:t.requestId,accepted,documentId:t.documentId,before:before.sha256,
        submitted:sha256(t.source),after:after.sha256};
    }});
  methods.set('nativeImport',{description:'向已绑定工程导入 epro2 文档或 elibz2 工程库。可能新增文档或覆盖同名库项。',
    params:[target[0],request,['name','string','文件名',true],['base64','string','文件内容',true],['sha256','string','文件摘要',true]],
    invoke:async(t:any)=>{
      if (typeof t.name!=='string'||!/^[-\w.]+\.(epro2|elibz2)$/.test(t.name)) throw Error('仅支持 epro2 或 elibz2');
      const bytes=Uint8Array.from(atob(t.base64),c=>c.charCodeAt(0));
      if (bytes[0]!==80 || bytes[1]!==75 || sha256(bytes)!==t.sha256) throw Error('文件格式或摘要不符');
      const file=new File([bytes],t.name);
      if (!t.projectId || (await api.dmt_Project.getCurrentProjectInfo())?.uuid!==t.projectId) throw Error('工程不符');
      claim(t.requestId);
      const result=t.name.endsWith('.elibz2')
        ? await api.sys_FileManager.importLibraryByProjectUuid(t.projectId,file)
        : await api.sys_FileManager.importProjectByProjectFile(file,'JLCEDA Pro',
          {importOption:'ImportDocument' as ESYS_ImportProjectImportOption,associate3DModel:false},
          {operation:'Existing Project',existingProjectUuid:t.projectId});
      return {requestId:t.requestId,projectId:t.projectId,sha256:t.sha256,result:result??null};
    }});
}
