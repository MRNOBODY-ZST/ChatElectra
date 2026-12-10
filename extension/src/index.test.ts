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

  it('removes registrations from an interrupted activation', () => {
    const { api, register } = registry();
    register.mockImplementationOnce(() => {}).mockImplementationOnce(() => { throw new Error('editor stopped'); });
    expect(() => registerBridge(api)).toThrow('editor stopped');
    expect(api.sys_ExternalApi.unregister).toHaveBeenCalledExactlyOnceWith('chatElectra', 'bridgeInfo');
  });
});
