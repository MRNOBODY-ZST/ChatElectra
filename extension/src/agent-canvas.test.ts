import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { captureCanvas, installCanvasReview } from './agent-canvas';
import { readViewport } from './capture';
import type { OnlineMethods } from './online';

vi.mock('./capture', () => ({ readViewport: vi.fn() }));
const read = vi.mocked(readViewport);
const target = { projectId: 'project', documentId: 'pcb' };
const frame = (base64: string) => ({ base64, mimeType: 'image/png' as const, byteLength: 3 });

function editor() {
  const doc = { uuid: 'pcb', tabId: 'tab', parentProjectUuid: 'project', documentType: 3 };
  const highlightNet = vi.fn().mockResolvedValue(true);
  const unhighlightNet = vi.fn().mockResolvedValue(true);
  const api = {
    dmt_Project: { getCurrentProjectInfo: () => ({ uuid: doc.parentProjectUuid }) },
    dmt_SelectControl: { getCurrentDocumentInfo: () => doc },
    dmt_EditorControl: { zoomToRegion: () => true, zoomToAllPrimitives: () => true },
    pcb_Net: { getNet: (net: string) => ({ net }), highlightNet, unhighlightNet },
  } as unknown as EDA;
  function connect() {
    const methods: OnlineMethods = new Map();
    installCanvasReview(api, methods);
    return (net?: string, options = {}) => settle(methods.get('captureCanvas')!.invoke({ ...target, net, ...options }));
  }
  return { api, doc, highlightNet, unhighlightNet, connect, capture: connect() };
}

async function settle(request: Promise<unknown>) {
  const [result] = await Promise.all([request, vi.runAllTimersAsync()]);
  return result;
}

beforeEach(() => {
  vi.useFakeTimers();
  read.mockReset().mockResolvedValue(frame('ZGlt'));
});
afterEach(() => { vi.useRealTimers(); });

const baseline = () => read.mockResolvedValueOnce(frame('cGNK'));

describe('per-connection highlight comparisons', () => {
  it('flags identical dimmed images from different nets even though frameChanged is true', async () => {
    const h = editor();
    baseline();
    expect(await h.capture('DM3')).not.toHaveProperty('conflictingNets');
    baseline();
    expect(await h.capture('DQS2_P')).toMatchObject({
      net: 'DQS2_P', frameChanged: true, warning: expect.stringContaining('DM3'), conflictingNets: ['DM3'],
    });
    baseline();
    expect(await h.capture('DQS3_N')).toMatchObject({ conflictingNets: ['DM3', 'DQS2_P'] });
    expect(read).toHaveBeenCalledTimes(2 + 4 + 4);
    expect(h.unhighlightNet.mock.calls).toEqual([['DM3'], ['DQS2_P'], ['DQS3_N']]);
  });

  it('rechecks an unchanged frame followed by a duplicate and returns only the final image', async () => {
    const h = editor();
    baseline();
    await h.capture('A');
    baseline().mockResolvedValueOnce(frame('cGNK')).mockResolvedValueOnce(frame('ZGlt'))
      .mockResolvedValueOnce(frame('bmV3'));
    const result = await h.capture('B');
    expect(result).toMatchObject({ image: frame('bmV3'), frameChanged: true });
    expect(result).not.toHaveProperty('conflictingNets');
    expect(result).not.toHaveProperty('warning', expect.any(String));
    expect(h.highlightNet.mock.calls).toEqual([['A'], ['B']]);
    expect(h.unhighlightNet.mock.calls).toEqual([['A'], ['B']]);
  });

  it('bounds unchanged retries, keeps the previous warning and leaves ordinary captures alone', async () => {
    const h = editor();
    expect(await h.capture('A')).toMatchObject({ frameChanged: false, warning: expect.stringContaining('两帧') });
    expect(await h.capture()).not.toHaveProperty('frameChanged');
    expect(read).toHaveBeenCalledTimes(5);
    expect(h.unhighlightNet.mock.calls).toEqual([['A']]);
  });

  it('isolates the baseline, viewport, identity and connection, excluding the same net', async () => {
    const h = editor();
    for (const net of ['A', 'A']) {
      baseline();
      expect(await h.capture(net)).not.toHaveProperty('conflictingNets');
    }
    read.mockResolvedValueOnce(frame('YWJj'));
    expect(await h.capture('B')).not.toHaveProperty('conflictingNets');
    baseline();
    expect(await h.capture('C', { fit: true })).not.toHaveProperty('conflictingNets');
    for (const left of [0, 1]) {
      baseline();
      expect(await h.capture('D' + left, { region: { left, right: 2, top: 3, bottom: 0 } }))
        .not.toHaveProperty('conflictingNets');
    }
    h.doc.tabId = 'other';
    baseline();
    expect(await h.capture('E')).not.toHaveProperty('conflictingNets');
    h.doc.tabId = 'tab';
    h.doc.uuid = 'other';
    baseline();
    expect(await h.capture('E2', { documentId: 'other' })).not.toHaveProperty('conflictingNets');
    h.doc.uuid = 'pcb';
    h.doc.parentProjectUuid = 'other';
    baseline();
    expect(await h.capture('E3', { projectId: 'other' })).not.toHaveProperty('conflictingNets');
    h.doc.parentProjectUuid = 'project';
    baseline();
    expect(await h.connect()('F')).not.toHaveProperty('conflictingNets');
    baseline();
    expect(await h.capture('G')).toMatchObject({ conflictingNets: ['A'] });
  });

  it('does not cancel a declined highlight or clear a net from a replacement tab during retry', async () => {
    const h = editor();
    h.highlightNet.mockResolvedValueOnce(false);
    await expect(h.capture('A')).rejects.toThrow(/未确认高亮/);
    baseline();
    await h.capture('B');
    baseline().mockResolvedValueOnce(frame('ZGlt')).mockImplementationOnce(async () => {
      h.doc.tabId = 'replacement';
      return frame('ZGlt');
    });
    await expect(h.capture('C')).rejects.toThrow(/标签/);
    expect(h.unhighlightNet.mock.calls).toEqual([['B']]);
  });

  it('discards failed captures and bounds retained direct SDK history', async () => {
    const h = editor();
    const direct = (net: string) => settle(captureCanvas(h.api, { ...target, net }));
    h.unhighlightNet.mockResolvedValueOnce(false);
    baseline();
    await expect(direct('failed')).rejects.toThrow(/高亮已取消/);
    baseline();
    expect(await direct('first')).not.toHaveProperty('conflictingNets');
    for (let i = 0; i < 32; i++) {
      baseline().mockResolvedValueOnce(frame('image-' + i));
      await direct('net-' + i);
    }
    baseline();
    expect(await direct('later')).not.toHaveProperty('conflictingNets');
    baseline();
    expect(await direct('last')).toMatchObject({ conflictingNets: ['later'] });
  });
});
