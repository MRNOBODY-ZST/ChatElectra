import { describe, expect, it, vi } from 'vitest';
import { sha256 } from 'js-sha256';
import { registerBridge } from './index';
import { createOnline, type OnlineMethods } from './online';

describe('paired bridge discovery', () => {
  it.each([false, true])('describes only the methods granted to this connection (write=%s)', async write => {
    const methods: OnlineMethods = new Map();
    const register = vi.fn();
    const send = vi.fn();
    const api = {
      sys_Environment: { getEditorCurrentVersion: () => 'fixture' },
      sys_WebSocket: { register, send, close: vi.fn() },
    } as unknown as EDA;
    const all = registerBridge(api, undefined, methods);
    const online = createOnline(api, methods);
    vi.useFakeTimers();
    try {
      const key = 'a'.repeat(32);
      online.connect('12345:' + key, write);
      const receive = (value: object) => register.mock.calls[0][2]({ data: JSON.stringify(value) });
      const reply = () => JSON.parse(send.mock.lastCall![1]);
      await receive({ proof: sha256('server:' + key) });
      const allowed = reply().methods.map(({ name }: { name: string }) => name);
      expect(allowed).toHaveLength(write ? 27 : 23);
      await receive({ id: 1, method: 'bridgeInfo', args: {} });
      const info = reply().data;
      expect(info.tools).toEqual(allowed);
      expect(info.capabilities).toEqual({ regionPourState: true, schematicBoardCopy: write, pairedCopyBottomRefill: false });
      expect(info.tools.includes('routePathCopy')).toBe(write);
      expect(info.tools).toEqual(expect.arrayContaining(['listEditorCommands','inspectPcbFilters','switchEditorPage']));
      for (const name of ['routeCopy','runEditorCommand','pcbTuning','setPcbLayers','setSchematicFilters','setPcbFilters','setPourVisibility']) expect(info.tools).not.toContain(name);
      await receive({ id: 2, method: 'routeCopy', args: {} });
      expect(reply().error).toContain('未授权');
      await receive({ id: 3, method: 'bridgeInfo', args: { unexpected: true } });
      expect(reply().error).toContain('INVALID_INPUT');
      expect(await methods.get('bridgeInfo')!.invoke()).toMatchObject({
        tools: all, capabilities: { schematicBoardCopy: true, pairedCopyBottomRefill: true },
      });
    } finally {
      online.close();
      vi.useRealTimers();
    }
  });
});
