import { afterEach, describe, expect, it, vi } from 'vitest';
import { sha256 } from 'js-sha256';
import { nativeApi } from '../src/agent-api';
import { createBoardWriteGate } from '../src/board-copy';

const target = { projectId: 'p', documentId: 'pcb' };
const source = '{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"pcb"}|';
const replacement = { ...target, requestId: 'replace', expected: sha256(source), source };
const archive = { projectId: 'p', requestId: 'import', name: 'file.epro2', base64: btoa('PK'), sha256: sha256('PK') };

function fixture() {
  const api = {
    sys_Environment: { isOnlineMode: () => true },
    dmt_SelectControl: { getCurrentDocumentInfo: () =>
      ({ uuid: 'pcb', tabId: 'tab', documentType: 3, parentProjectUuid: 'p' }) },
    dmt_Project: {
      getCurrentProjectInfo: vi.fn().mockResolvedValue({ uuid: 'p' }),
      createProject: vi.fn().mockResolvedValue('new'),
      getProjectInfo: vi.fn().mockResolvedValue({ uuid: 'new', friendlyName: 'sample' }),
      moveProjectToFolder: vi.fn().mockResolvedValue(true)
    },
    sys_FileManager: {
      getDocumentSource: vi.fn().mockResolvedValue(source),
      setDocumentSource: vi.fn().mockResolvedValue(true),
      importProjectByProjectFile: vi.fn().mockResolvedValue(true)
    },
    pcb_Document: {
      startAutoRouting: vi.fn().mockResolvedValue({ jobId: 'job' }),
      getAutoJobStatus: vi.fn().mockResolvedValue({ jobId: 'job', state: 'running' }),
      cancelAutoJob: vi.fn().mockResolvedValue(true)
    }
  };
  const signature = [{ min: 0, max: null, callbacks: [] }];
  vi.stubGlobal('SDK_CATALOG', Object.fromEntries(Object.entries(api).flatMap(([module, methods]) =>
    Object.keys(methods).map(name => [module + '.' + name, signature]))));
  const gate = createBoardWriteGate();
  const install = nativeApi(api, gate);
  const connect = (write = true) => {
    const methods = new Map();
    install(methods, write);
    return (name, input) => methods.get(name).invoke(input);
  };
  return { api, gate, connect, invoke: connect() };
}

const busy = { code: 'BOARD_WRITE_BUSY' };
afterEach(() => vi.unstubAllGlobals());

describe('private SDK and native transfers share the editor write gate', () => {
  it('rejects all three writers before any preflight during a bridge write, while reads remain available', async () => {
    const { api, gate, invoke, connect } = fixture();
    const release = gate.acquire('routeCopy');
    const move = { path: 'dmt_Project.moveProjectToFolder', args: ['p'], projectId: 'p', requestId: 'move' };
    await expect(invoke('apiCall', move)).rejects.toMatchObject(busy);
    await expect(invoke('nativeReplace', replacement)).rejects.toMatchObject(busy);
    await expect(invoke('nativeImport', archive)).rejects.toMatchObject(busy);
    expect(api.dmt_Project.getCurrentProjectInfo).not.toHaveBeenCalled();
    const read = connect(false);
    await expect(read('apiCall', move)).rejects.toThrow(/未授权/);
    expect(await read('apiCall', { path: 'dmt_Project.getCurrentProjectInfo' })).toMatchObject({ result: { uuid: 'p' } });
    expect(await read('nativeSnapshot', target)).toMatchObject({ source });
    release();
    expect(await invoke('apiCall', move)).toMatchObject({ result: true });
    expect(api.dmt_Project.moveProjectToFolder).toHaveBeenCalledOnce();
  });

  it('retains the gate through project verification, releasing on failure or success', async () => {
    const { api, gate, invoke } = fixture();
    const move = { path: 'dmt_Project.moveProjectToFolder', args: ['other'], projectId: 'p', requestId: 'move' };
    await expect(invoke('apiCall', move)).rejects.toThrow(/目标工程/);
    expect(api.dmt_Project.moveProjectToFolder).not.toHaveBeenCalled();
    const wait = Promise.withResolvers();
    api.dmt_Project.getProjectInfo.mockReturnValueOnce(wait.promise);
    const pending = invoke('apiCall', { path: 'dmt_Project.createProject', requestId: 'new', args: ['sample'] });
    await vi.waitFor(() => expect(api.dmt_Project.getProjectInfo).toHaveBeenCalledOnce());
    expect(() => gate.acquire('switchEditorPage')).toThrow(/写操作/);
    wait.resolve({ uuid: 'new', friendlyName: 'sample' });
    expect(await pending).toMatchObject({ verified: true });
    gate.acquire('switchEditorPage')();
  });

  it('retains nativeReplace ownership through the second snapshot and does not replay failed writes', async () => {
    const { api, gate, invoke } = fixture();
    const wait = Promise.withResolvers();
    api.sys_FileManager.getDocumentSource.mockResolvedValueOnce(source).mockReturnValueOnce(wait.promise);
    const pending = invoke('nativeReplace', replacement);
    await vi.waitFor(() => expect(api.sys_FileManager.getDocumentSource).toHaveBeenCalledTimes(2));
    expect(() => gate.acquire('setPcbLayers')).toThrow(/写操作/);
    wait.reject(new Error('snapshot failed'));
    await expect(pending).rejects.toThrow('snapshot failed');
    await expect(invoke('nativeReplace', replacement)).rejects.toThrow('requestId');
    expect(api.sys_FileManager.setDocumentSource).toHaveBeenCalledOnce();
    gate.acquire('setPcbLayers')();
  });

  it('excludes concurrent SDK calls during import and releases the gate after a rejected import', async () => {
    const { api, gate, invoke } = fixture();
    const wait = Promise.withResolvers();
    api.sys_FileManager.importProjectByProjectFile.mockReturnValueOnce(wait.promise);
    const pending = invoke('nativeImport', archive);
    await vi.waitFor(() => expect(api.sys_FileManager.importProjectByProjectFile).toHaveBeenCalledOnce());
    await expect(invoke('apiCall', { path: 'dmt_Project.createProject', requestId: 'other', args: ['sample'] }))
      .rejects.toMatchObject(busy);
    wait.reject(new Error('import failed'));
    await expect(pending).rejects.toThrow('import failed');
    gate.acquire('runEditorCommand')();
  });

  it('keeps raw job monitoring and cancellation available after reconnect', async () => {
    const { invoke, connect } = fixture();
    const start = await invoke('apiCall', { ...target, path: 'pcb_Document.startAutoRouting', requestId: 'start' });
    const next = connect();
    const call = name => next('apiCall', { ...target, path: 'pcb_Document.' + name, requestId: name, args: [start.result.jobId] });
    expect(await call('getAutoJobStatus')).toMatchObject({ result: { state: 'running' } });
    expect(await call('cancelAutoJob')).toMatchObject({ result: true });
  });
});
