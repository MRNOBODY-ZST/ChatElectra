import { strToU8, zipSync } from 'fflate';
import { BoardAccessError } from './board-context';
import type { BoardWriteGate } from './board-copy';
import { listProjectBoards } from './project-navigation';

function blankArchive(name: string, editorVersion: string) {
  const id = () => Array.from(crypto.getRandomValues(new Uint8Array(8)), n => n.toString(16).padStart(2,'0')).join('');
  const board = id(), pcb = id(), schematic = id(), page = id(), client = id();
  const time = Date.now(), lines: string[] = [];
  function document(docType: string, uuid: string, meta: Record<string, unknown>) {
    const header = {docType, uuid, client, updateTime:time, version:String(time), editVersion:editorVersion, user:{}};
    lines.push(JSON.stringify({type:'DOCHEAD',ticket:1})+'||'+JSON.stringify(header)+'|',
      JSON.stringify({type:'META',ticket:2,id:'META'})+'||'+JSON.stringify(meta)+'|');
  }
  document('BOARD',board,{title:'Board1',zIndex:1});
  document('SCH',schematic,{title:'Schematic1',board,zIndex:1});
  document('SCH_PAGE',page,{title:'P1',schematic,zIndex:1});
  document('PCB',pcb,{title:'PCB1',board,zIndex:1});
  const metadata = {title:name,cbb_project:false,editorVersion,introduction:'',description:'',custom_tags:''};
  const bytes = zipSync({'project2.json':strToU8(JSON.stringify(metadata)), 'blank.epru':strToU8(lines.join('\n')+'\n')},{level:0});
  return new File([new Uint8Array(bytes)],name+'.epro2');
}

// Keep the write outcome even when the caller disconnects. A readback on a
// subsequent call can recover a slow tree refresh without creating another Board.
function oncePerRequest<T>(gate: BoardWriteGate, label: string) {
  const requests = new Map<string,{signature:string,result:Promise<T>}>();
  return (requestId: string, signature: string, write: () => Promise<T>) => {
    const prior = requests.get(requestId);
    if (prior) {
      if (prior.signature !== signature) throw new BoardAccessError('REQUEST_CONFLICT','此 requestId 已用于其他创建参数。');
      return prior.result;
    }
    const release = gate.acquire(label);
    const result = Promise.resolve().then(write).finally(release);
    requests.set(requestId,{signature,result});
    return result;
  };
}

export function projectCreation(api: EDA, gate: BoardWriteGate) {
  const localOnce = oncePerRequest<{projectId:string,name:string,projectPath:string}>(gate,'createLocalProject');
  const boardOnce = oncePerRequest<{name:string,existingDocs:Set<string>,verifiedPcb?:string,verifiedSchematic?:string}>(gate,'createProjectBoard');
  return {
    createLocalProject(folderPath: string, name: string, requestId: string) {
      if (!/^[A-Za-z]:[\\/]/.test(folderPath) || folderPath.slice(2).split(/[\\/]/).some(p=>
          p==='.' || p==='..' || /[<>:"|?*\x00-\x1f]/.test(p) || /[. ]$/.test(p)) ||
          !name.trim() || name.length>100 || name!==name.trim() || /[\\/<>:"|?*\x00-\x1f]/.test(name) ||
          /\.$/.test(name) || /^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)/i.test(name)) {
        throw new BoardAccessError('INVALID_INPUT','需要本机 Windows 盘符绝对目录及合法的单段工程名称。');
      }
      if (!api.sys_Environment.isOfflineMode() && !api.sys_Environment.isHalfOfflineMode()) {
        throw new BoardAccessError('LOCAL_CLIENT_REQUIRED','新建本地工程需要专业版半离线或全离线客户端。');
      }
      const folder = folderPath.replaceAll('/','\\').replace(/\\+$/,'')+'\\';
      return localOnce(requestId,JSON.stringify([folder,name]),async () => {
        const file = blankArchive(name,api.sys_Environment.getEditorCurrentVersion());
        const project = await api.sys_FileManager.importProjectByProjectFile(file,'JLCEDA Pro',
          {importOption:'ImportDocument' as ESYS_ImportProjectImportOption.IMPORT_DOCUMENT,associate3DModel:false},
          {operation:'Offline Client Local Path',folderPath:folder});
        if (!project?.uuid || project.friendlyName !== name) {
          throw new BoardAccessError('PROJECT_CREATE_UNCONFIRMED','宿主未确认新建工程的名称与 UUID。请先核查目标目录。');
        }
        return {projectId:project.uuid,name,projectPath:folder+name+'\\'+name+'.eprj3'};
      });
    },
    async createProjectBoard(projectId: string, requestId: string) {
      const before = await listProjectBoards(api,projectId);
      const created = await boardOnce(requestId,projectId,async () => {
        const existingDocs = new Set([...before.pcbs.map(p=>p.boardId), ...before.schematics.flatMap(s=>
          [s.schematicId,...s.pages.map(p=>p.pageId)])]);
        const name = await api.dmt_Board.createBoard();
        if (!name || before.boards.some(b=>b.name===name)) {
          throw new BoardAccessError('BOARD_CREATE_UNCONFIRMED','未取得新 Board 的唯一名称。请核查当前工程目录。');
        }
        return {name,existingDocs};
      });
      const after = await listProjectBoards(api,projectId);
      const members = after.boards.filter(b=>b.name===created.name);
      const member = members[0];
      const sch = after.schematics.find(s=>s.schematicId===member?.schematicId && s.boardName===created.name);
      const pcb = after.pcbs.find(p=>p.boardId===member?.boardId && p.boardName===created.name);
      if (members.length !== 1 || !sch?.pages.length || !pcb ||
          (created.verifiedPcb && created.verifiedPcb!==pcb.boardId) ||
          (created.verifiedSchematic && created.verifiedSchematic!==sch.schematicId) ||
          [pcb.boardId,sch.schematicId,...sch.pages.map(p=>p.pageId)].some(id=>created.existingDocs.has(id))) {
        throw new BoardAccessError('BOARD_CREATE_UNCONFIRMED','工程树尚未证实新 PCB、原理图及图页的归属。用同一 requestId 再回读。');
      }
      created.verifiedPcb=pcb.boardId;
      created.verifiedSchematic=sch.schematicId;
      return {projectId,name:created.name,boardId:pcb.boardId,schematicId:sch.schematicId,pageIds:sch.pages.map(p=>p.pageId)};
    }
  };
}
