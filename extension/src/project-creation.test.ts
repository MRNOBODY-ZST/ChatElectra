import {unzipSync,strFromU8} from 'fflate';
import {describe,expect,it,vi} from 'vitest';
import {createBoardWriteGate} from './board-copy';
import {projectCreation} from './project-creation';

function fixture() {
  const write=vi.fn(async (f:File)=>({uuid:'new-project',friendlyName:f.name.slice(0,-6)}));
  const offline=vi.fn(()=>true);
  const boards: any[]=[];
  const add=vi.fn(async ()=>{
    const name='Board'+(boards.length+1);
    const doc={parentProjectUuid:'p',parentBoardName:name};
    boards.push({name,parentProjectUuid:'p',pcb:{...doc,uuid:name+'-pcb',name:'PCB'},
      schematic:{...doc,uuid:name+'-sch',name:'Sch',page:[{parentSchematicUuid:name+'-sch',uuid:name+'-p1',name:'P1'}]}});
    return name;
  });
  const api={sys_Environment:{isOfflineMode:offline,isHalfOfflineMode:()=>false,getEditorCurrentVersion:()=>'4.1.128'},
    sys_FileManager:{importProjectByProjectFile:write}, dmt_Project:{getCurrentProjectInfo:async()=>({uuid:'p'}),waitForReady:async()=>true},
    dmt_Board:{getAllBoardsInfo:async()=>boards,createBoard:add},dmt_Pcb:{getAllPcbsInfo:async()=>boards.map(b=>b.pcb)},
    dmt_Schematic:{getAllSchematicsInfo:async()=>boards.map(b=>b.schematic)}};
  return {tools:projectCreation(api as unknown as EDA,createBoardWriteGate()),boards,add,write,offline};
}

describe('local project and paired Board creation',()=>{
  it('imports a self-contained blank project with unique document identities once per request',async()=>{
    const {tools,write}=fixture();
    const run=()=>tools.createLocalProject('D:/Projects','演示','req');
    const [one,two]=await Promise.all([run(),run()]);
    expect(one).toEqual(two);
    expect(write).toHaveBeenCalledTimes(1);
    expect(one.projectPath).toBe('D:\\Projects\\演示\\演示.eprj3');
    const archive=unzipSync(new Uint8Array(await write.mock.calls[0][0].arrayBuffer()));
    const docs=strFromU8(archive['blank.epru']).trimEnd().split('\n').map(line=>JSON.parse(line.split('||')[1].slice(0,-1)));
    expect(docs.filter(d=>d.docType).map(d=>d.docType)).toEqual(['BOARD','SCH','SCH_PAGE','PCB']);
    const ids=docs.filter(d=>d.docType).map(d=>d.uuid);
    expect(new Set(ids).size).toBe(4);
    expect([docs[3].board,docs[5].schematic,docs[7].board]).toEqual([ids[0],ids[1],ids[0]]);
    expect(()=>tools.createLocalProject('D:/Projects','Another','req')).toThrow('其他创建参数');
  });
  it('rejects invalid paths, device names, traversal and online mode before import',()=>{
    const {tools,write,offline}=fixture();
    for(const [dir,name] of [['D:/x/../y','sample'],['projects','sample'],['D:/','../x'],['D:/','COM1.txt'],['D:/','板.']]) {
      expect(()=>tools.createLocalProject(dir,name,'x')).toThrow();
    }
    offline.mockReturnValue(false);
    expect(()=>tools.createLocalProject('D:/','sample','x')).toThrow('客户端');
    expect(write).not.toHaveBeenCalled();
  });
  it('binds writes to the project, coalesces duplicate requests, detects a replaced Board',async()=>{
    const {tools,boards,add}=fixture();
    await expect(tools.createProjectBoard('stale','req')).rejects.toThrow('UUID');
    expect(add).not.toHaveBeenCalled();
    const [one,two]=await Promise.all([tools.createProjectBoard('p','req'),tools.createProjectBoard('p','req')]);
    expect(one).toEqual(two);
    expect(one).toMatchObject({projectId:'p',boardId:'Board1-pcb',schematicId:'Board1-sch',pageIds:['Board1-p1']});
    boards[0].pcb.uuid='replacement';
    await expect(tools.createProjectBoard('p','req')).rejects.toThrow('回读');
    expect(add).toHaveBeenCalledTimes(1);
  });
});
