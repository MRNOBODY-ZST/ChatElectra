import { afterEach, describe, expect, it, vi } from 'vitest';
import { pcbBridge } from './editor-bridge';

function fixture() {
  const doc = { documentType: 3, uuid: 'a', tabId: 'a@p', parentProjectUuid: 'p' };
  const getCurrentDocumentInfo = vi.fn().mockResolvedValue(doc);
  const api = { dmt_SelectControl: { getCurrentDocumentInfo } } as unknown as EDA;
  const frame = { contentWindow: {}, getAttribute: (k: string) => k === 'c_dbid' ? 'a@p' : '3' };
  const document = { getElementById: vi.fn().mockReturnValue(frame), querySelectorAll: vi.fn().mockReturnValue([]) };
  const bus = { publish: vi.fn(), rpcCall: vi.fn().mockResolvedValue({message:{tabId:'a@p',docType:3}}) };
  vi.stubGlobal('document', document);
  vi.stubGlobal('gVars', { windowBridge: bus });
  return { api, getCurrentDocumentInfo, frame, document, bus };
}

describe('PCB renderer binding', () => {
  afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });
  it('addresses only the verified active PCB frame', async () => {
    const { api, frame, document, bus } = fixture();
    const bridge = await pcbBridge(api, 'a');
    expect(document.getElementById).toHaveBeenCalledWith('frame_a@p');
    expect(bus.rpcCall).toHaveBeenCalledWith('getTabIdAndDocType', '', frame.contentWindow);
    bus.rpcCall.mockResolvedValue({ message: false });
    expect(await bridge.rpc('read', '')).toBe(false);
    await bridge.publish('test', 0);
    expect(bus.publish).toHaveBeenCalledWith('test', 0, frame.contentWindow);
  });
  it('stops if the frame does not confirm its identity or the API is unavailable', async () => {
    const { api, bus } = fixture();
    bus.rpcCall.mockResolvedValue({message:{tabId:'b',docType:3}});
    await expect(pcbBridge(api, 'a')).rejects.toMatchObject({code:'EDITOR_UI_UNAVAILABLE'});
    vi.stubGlobal('gVars', undefined);
    await expect(pcbBridge(api, 'a')).rejects.toMatchObject({code:'EDITOR_UI_UNAVAILABLE'});
    expect(bus.publish).not.toHaveBeenCalled();
  });
  it('checks modal state, target frame and focus again immediately before dispatch', async () => {
    const { api, document, getCurrentDocumentInfo, bus } = fixture();
    const bridge = await pcbBridge(api, 'a');
    document.querySelectorAll.mockReturnValueOnce([{getClientRects: () => [1]}]);
    await expect(bridge.publish('test', 0)).rejects.toMatchObject({code:'EDITOR_BUSY'});
    document.getElementById.mockReturnValueOnce(null);
    await expect(bridge.publish('test', 0)).rejects.toMatchObject({code:'BOARD_CHANGED'});
    getCurrentDocumentInfo.mockResolvedValue({ documentType:3, uuid:'b', tabId:'b@p' });
    await expect(bridge.publish('test', 0)).rejects.toMatchObject({code:'BOARD_CHANGED'});
    expect(bus.publish).not.toHaveBeenCalled();
  });
  it('bounds an unanswered RPC without issuing a second request', async () => {
    vi.useFakeTimers();
    const { api, bus } = fixture();
    bus.rpcCall.mockReturnValue(new Promise(() => {}));
    const check = expect(pcbBridge(api, 'a')).rejects.toMatchObject({code:'EDITOR_RPC_TIMEOUT'});
    await vi.advanceTimersByTimeAsync(4000);
    await check;
    expect(bus.rpcCall).toHaveBeenCalledTimes(1);
  });
});
