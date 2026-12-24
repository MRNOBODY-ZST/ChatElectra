import { describe, expect, it, vi } from 'vitest';
import { registerBridge } from './index';

function registry() {
  const functions = new Map<string, (input?: unknown) => Promise<unknown>>();
  const register = vi.fn((namespace: string, name: string, fn: (input?: unknown) => Promise<unknown>, help: ISYS_ExternalApiHelp) => {
    expect(namespace).toBe('chatElectra');
    expect(help.example).toContain(`external.chatElectra.${name}(`);
    functions.set(name, fn);
  });
  const api = {
    sys_ExternalApi: { register, unregister: vi.fn() },
    sys_Environment: { getEditorCurrentVersion: () => '4.1.128' }
  } as unknown as EDA;
  return { api, functions, register };
}

describe('external.chatElectra contract', () => {
  it('advertises the registered methods without touching the active design', async () => {
    const { api, functions } = registry();
    const names = registerBridge(api);
    expect(names).toEqual([...functions.keys()]);
    expect(await functions.get('bridgeInfo')!()).toMatchObject({ name: 'ChatElectra', protocolVersion: 1, tools: names,
      capabilities: { schematicBoardCopy: true } });
  });

  it('rejects wrong fields and unbound board operations before contacting the host', async () => {
    const { api, functions } = registry();
    registerBridge(api);
    await expect(functions.get('inspectBoard')!({ expectedBoardId: 'x' })).rejects.toThrow('INVALID_INPUT');
    await expect(functions.get('inspectBoard')!({ limit: '2' })).rejects.toThrow('INVALID_INPUT');
    for (const name of ['inspectSelection', 'inspectNet', 'inspectRegion', 'inspectNetRules', 'diagnoseConnection',
      'captureBoard', 'runDrc', 'locateObject', 'routeCopy', 'routePathCopy', 'routePathsCopy', 'previewPlacement', 'applyPlacementCopy',
      'previewEcoRoute', 'applyEcoRouteCopy']) {
      await expect(functions.get(name)!({})).rejects.toThrow('boardId');
    }
  });

  it('accepts a group continuation with the original DRC timestamp through the registered API', async () => {
    const { api, functions, register } = registry();
    const report = { state: 'passed', totalCount: 0, failedItems: 0, violations: [], checkedAt: 40 };
    const groups = Array.from({ length: 101 }, (_, i) => ({ name: 'g' + i, count: 0 }));
    Object.assign(api, {
      dmt_SelectControl: { getCurrentDocumentInfo: async () => ({ documentType: 3, uuid: 'p', tabId: 't' }) },
      pcb_Drc: { checkDetailed: async () => ({ ...report, groups }), getDrcResult: async () => report },
    });
    registerBridge(api);
    const run = functions.get('runDrc')!;
    expect(register.mock.calls.find(c => c[1] === 'runDrc')![3].params)
      .toContainEqual(expect.objectContaining({ name: 'groupOffset', required: false }));
    await expect(run({ boardId: 'p' })).resolves.toMatchObject({ groupsTruncated: true, nextGroupOffset: 100 });
    await expect(run({ boardId: 'p', groupOffset: 100, expectedCheckedAt: 40 })).resolves.toMatchObject({
      groups: [groups[100]], groupsTruncated: false,
    });
    await expect(run({ boardId: 'p', groupOffset: 0.5 })).rejects.toThrow('INVALID_INPUT');
  });

  it('removes registrations from an interrupted activation', () => {
    const { api, register } = registry();
    register.mockImplementationOnce(() => {}).mockImplementationOnce(() => { throw new Error('editor stopped'); });
    expect(() => registerBridge(api)).toThrow('editor stopped');
    expect(api.sys_ExternalApi.unregister).toHaveBeenCalledExactlyOnceWith('chatElectra', 'bridgeInfo');
  });

  it('exposes optional native zoom through the registered locateObject method', async () => {
    const { api, functions, register } = registry();
    const doc = { documentType: 3, uuid: 'pcb', parentProjectUuid: 'prj', tabId: 'pcb-tab' };
    const bounds = { left: 11, right: 12, top: -3, bottom: -4 };
    const zoomTo = vi.fn().mockResolvedValue(bounds);
    Object.assign(api, {
      dmt_SelectControl: { getCurrentDocumentInfo: async () => doc },
      pcb_Primitive: { getPrimitivesBBox: async () => ({ minX: 105, maxX: 125, minY: -40, maxY: -30 }) },
      dmt_EditorControl: { zoomTo },
    });
    registerBridge(api);
    const help = register.mock.calls.find(call => call[1] === 'locateObject')![3];
    expect(help.params).toContainEqual(expect.objectContaining({ name: 'scaleRatio', type: 'number', required: false }));
    const locate = functions.get('locateObject')!;
    await expect(locate({ boardId: 'pcb', id: 'led', scaleRatio: 32 })).resolves.toEqual({
      boardId: 'pcb', id: 'led', located: true, nativeViewportBounds: bounds,
    });
    expect(zoomTo).toHaveBeenCalledWith(115, -35, 32, 'pcb-tab');
  });
});
