import { afterEach, describe, expect, it, vi } from 'vitest';
import { listEditorPages } from './editor-pages';
import { listEditorCommands, runEditorCommand } from './editor-commands';

vi.mock('./editor-pages', () => ({ listEditorPages: vi.fn() }));
const target = {projectId:'project',documentId:'page'};
const active = {documentId:'page',documentType:1 as const,tabId:'t',title:'page',splitScreenId:'main'};
const api = {} as EDA;
const list = (params = {}) => listEditorCommands(api, {...target,...params});
const run = (command: string, params = {}) => runEditorCommand(api, {...target,command,...params});

function setup() {
  const publish = vi.fn();
  const page = {projectId:'project',projectName:'p',pages:[],tabs:[active],ignoredTabCount:0,active};
  vi.mocked(listEditorPages).mockResolvedValue(page);
  const menuConfig = { menuId:'mm-common-view', modeConfig:{3:['zoom','disabled','danger','edit','tool','hidden','misc']},
    defaultConfig:[
      {id:'zoom',title:'Zoom In',command:'zoom(in)'},
      {id:'edit',title:'Rotate',command:'rotate_left'},
      {id:'disabled',disable:()=>true,children:{defaultConfig:[{id:'child',command:'fitview'}]}},
      {id:'hidden',isHide:()=>true,command:'unit(mm)'},
      {id:'otherMode',command:'unit(mil)'},
      {id:'tool',command:'draw(wire)'},
      {id:'danger',command:'runScript'},
      {id:'misc',command:'orderPCB'}
    ] };
  const menu = { getAttribute: () => 'View', __reactFiber$test:{return:{memoizedProps:{menuMode:'3',menuConfig}}}};
  const toolbar = { getAttribute: () => 'Text', __reactFiber$test:{child:{memoizedProps:{props:{command:'showTextDialog',title:'Text'}}}}};
  const document = {getElementById:vi.fn(), querySelectorAll:(s:string) =>
    s.startsWith('#top-bar') ? [menu] : s.startsWith('#toolbar') ? [toolbar] : []};
  vi.stubGlobal('gVars',{messageBus:{publish},translate:(s:string)=>s==='Zoom In'?'放大':s});
  vi.stubGlobal('document',document);
  return {page,publish,menu};
}
afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });

describe('active editor menu catalogue', () => {
  it('respects the current menu mode, child availability and localized labels', async () => {
    setup();
    expect(await list({query:'放大'})).toMatchObject({total:1,commands:[{command:'zoom(in)',label:'放大'}]});
    expect(await list({query:'UNIT'})).toMatchObject({total:0});
    expect(await list({limit:2})).toMatchObject({total:7,runnableCount:4,hasMore:true,nextOffset:2});
    expect(await list({offset:6})).toMatchObject({commands:[{source:'toolbar',command:'showTextDialog'}],hasMore:false});
    expect(await list({query:'fitview'})).toMatchObject({commands:[{runnable:false,disabled:true}]});
    await expect(list({limit:101})).rejects.toMatchObject({code:'INVALID_INPUT'});
    await expect(list({offset:-1})).rejects.toMatchObject({code:'INVALID_INPUT'});
  });
  it('passes only a built-in command to the editor, confirming local edits separately', async () => {
    const {publish} = setup();
    await expect(run('rotate_left')).rejects.toMatchObject({code:'CONFIRM_EDIT'});
    await expect(run('rotate_left',{confirm:'copy'})).rejects.toMatchObject({code:'CONFIRM_EDIT'});
    await expect(run('rotate_left',{confirm:'rotate_left'})).resolves.toMatchObject({state:'dispatched',verified:false});
    expect(publish).toHaveBeenCalledExactlyOnceWith('doCommand_ui',['rotate_left',undefined]);
  });
  it.each(['draw(wire);foo','runScript','fitview','orderPCB','unit(mm)','unit(mil)','__proto__'])(
    'refuses unavailable or unrelated command %s even if confirmed', async command => {
      const {publish} = setup();
      await expect(run(command,{confirm:command})).rejects.toMatchObject({code:'COMMAND_UNAVAILABLE'});
      expect(publish).not.toHaveBeenCalled();
    });
  it('does not dispatch across focus changes or without a current menu', async () => {
    const {publish,menu,page} = setup();
    await expect(run('zoom(in)',{documentId:'other'})).rejects.toMatchObject({code:'DOCUMENT_CHANGED'});
    vi.mocked(listEditorPages).mockResolvedValueOnce(page).mockResolvedValueOnce({...page,active:{...active,tabId:'other'}});
    await expect(run('zoom(in)')).rejects.toMatchObject({code:'DOCUMENT_CHANGED'});
    menu.__reactFiber$test.return.memoizedProps.menuMode='16';
    await expect(run('zoom(in)')).rejects.toMatchObject({code:'EDITOR_UI_UNAVAILABLE'});
    expect(publish).not.toHaveBeenCalled();
  });
});
