import { afterEach, describe, expect, it, vi } from 'vitest';
import { captureBoard } from './capture';
import { installCanvasReview } from './agent-canvas';
import type { OnlineMethods } from './online';

const doc = { uuid: 'pcb', tabId: 'tab', parentProjectUuid: 'project', documentType: 3 };
const png = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]);
function editor() {
  const getCurrentDocumentInfo = vi.fn().mockResolvedValue(doc);
  const zoomToRegion = vi.fn().mockResolvedValue(true);
  const getCurrentRenderedAreaImage = vi.fn().mockResolvedValue(new Blob([png], { type: 'image/png' }));
  const api = { dmt_SelectControl: { getCurrentDocumentInfo }, dmt_EditorControl: { zoomToRegion, getCurrentRenderedAreaImage } } as unknown as EDA;
  return { api, getCurrentDocumentInfo, zoomToRegion, getCurrentRenderedAreaImage };
}

// Node provides Blob but the browser's FileReader only exists inside the editor.
function fileReader() {
  vi.stubGlobal('FileReader', class {
    result = '';
    onload = () => {};
    async readAsDataURL(blob: Blob) {
      const raw = new Uint8Array(await blob.arrayBuffer());
      this.result = 'data:' + blob.type + ';base64,' + btoa(String.fromCharCode(...raw));
      this.onload();
    }
  });
}

afterEach(() => vi.unstubAllGlobals());

const target = { projectId: 'project', documentId: 'pcb' };
function reviewEditor() {
  fileReader();
  const host = editor();
  const zoomToAllPrimitives = vi.fn().mockResolvedValue({ left: 0, right: 80, top: 40, bottom: 0 });
  const getNet = vi.fn().mockResolvedValue({ net: 'USB_D+' });
  const highlightNet = vi.fn().mockResolvedValue(true);
  const unhighlightNet = vi.fn().mockResolvedValue(true);
  Object.assign(host.api.dmt_EditorControl, { zoomToAllPrimitives });
  Object.assign(host.api, {
    dmt_Project: { getCurrentProjectInfo: () => ({ uuid: 'project' }) },
    pcb_Net: { getNet, highlightNet, unhighlightNet },
  });
  const methods: OnlineMethods = new Map();
  installCanvasReview(host.api, methods);
  const capture = (args: object) => methods.get('captureCanvas')!.invoke({ ...target, ...args });
  const toggle = (args: object) => methods.get('setNetHighlight')!.invoke({ ...target, ...args });
  return { ...host, capture, toggle, zoomToAllPrimitives, getNet, highlightNet, unhighlightNet };
}

describe('Agent canvas review', () => {
  const net = 'USB_D+';
  it('captures a schematic page by its own tab, including downwards region coordinates', async () => {
    const h = reviewEditor();
    h.getCurrentDocumentInfo.mockResolvedValue({ ...doc, documentType: 1, uuid: 'page', tabId: 'sch' });
    const region = { left: -2, right: 400, top: 0, bottom: 300 };
    await expect(h.capture({ documentId: 'page', region })).resolves.toMatchObject({
      kind: 'SCH_PAGE', documentId: 'page', tabId: 'sch', unit: '0.01in', region,
    });
    expect(h.zoomToRegion).toHaveBeenCalledWith(-2, 400, 0, 300, 'sch');
    await expect(h.capture({ documentId: 'page', net })).rejects.toThrow(/PCB/);
    await expect(h.capture({ documentId: 'page', region: { ...region, top: 300 } })).rejects.toThrow(/region/);
    expect(h.getNet).not.toHaveBeenCalled();
  });

  it('refuses a foreign project, other page, non-canvas, invalid crop or unknown net before any view change', async () => {
    const h = reviewEditor();
    for (const input of [{ projectId: 'other' }, { documentId: 'other' }, { fit: true, region: {} },
      { fit: 'true' }, { region: { left: 1, right: 2, bottom: 5, top: 0 } }, { net: '' }, { net: 'USB' }]) {
      await expect(h.capture(input)).rejects.toThrow();
    }
    h.getCurrentDocumentInfo.mockResolvedValue({ ...doc, documentType: 99 });
    await expect(h.capture({ fit: true })).rejects.toThrow();
    expect(h.highlightNet).not.toHaveBeenCalled();
    expect(h.zoomToRegion).not.toHaveBeenCalled();
    expect(h.zoomToAllPrimitives).not.toHaveBeenCalled();
    expect(h.getCurrentRenderedAreaImage).not.toHaveBeenCalled();
  });

  it('compares the same fitted viewport, retries an unchanged frame once and releases just that net', async () => {
    const h = reviewEditor();
    const frame = new Blob([png], { type: 'image/png' });
    h.getCurrentRenderedAreaImage.mockResolvedValueOnce(frame).mockResolvedValueOnce(frame)
      .mockResolvedValueOnce(new Blob([png, 'another frame'], { type: 'image/png' }));
    await expect(h.capture({ net, fit: true })).resolves.toMatchObject({
      ...target, kind: 'PCB', unit: 'mil', net, frameChanged: true, image: { byteLength: 21 },
    });
    expect(h.zoomToAllPrimitives).toHaveBeenCalledWith('tab');
    expect(h.highlightNet).toHaveBeenCalledWith(net);
    expect(h.unhighlightNet.mock.calls).toEqual([[net]]);
    expect(h.getCurrentRenderedAreaImage.mock.calls).toEqual([['tab'], ['tab'], ['tab']]);
  });

  it('cleans up after capture failure and reports a rejected cleanup', async () => {
    const h = reviewEditor();
    h.getCurrentRenderedAreaImage.mockResolvedValueOnce(new Blob([png], { type: 'image/png' }))
      .mockResolvedValueOnce(undefined);
    await expect(h.capture({ net })).rejects.toMatchObject({ code: 'CAPTURE_UNAVAILABLE' });
    expect(h.unhighlightNet).toHaveBeenCalledWith(net);
    h.unhighlightNet.mockResolvedValue(false);
    await expect(h.capture({ net })).rejects.toThrow(/无法确认.*高亮已取消/);
  });

  it('never acts on a replacement tab, even during cleanup', async () => {
    const h = reviewEditor();
    h.highlightNet.mockImplementation(() => {
      h.getCurrentDocumentInfo.mockResolvedValue({ ...doc, tabId: 'replacement' });
      return true;
    });
    await expect(h.capture({ net })).rejects.toThrow(/标签/);
    expect(h.unhighlightNet).not.toHaveBeenCalled();
    expect(h.getCurrentRenderedAreaImage).toHaveBeenCalledTimes(1);
  });

  it('supports an explicit toggle for a visible review without selecting or editing copper', async () => {
    const h = reviewEditor();
    await expect(h.toggle({ net, enabled: 'false' })).rejects.toThrow();
    await expect(h.toggle({ net, enabled: true })).resolves.toMatchObject({ net, enabled: true });
    await expect(h.toggle({ net, enabled: false })).resolves.toMatchObject({ net, enabled: false });
    expect(h.highlightNet.mock.calls).toEqual([[net]]);
    expect(h.unhighlightNet.mock.calls).toEqual([[net]]);
    expect(h.getCurrentRenderedAreaImage).not.toHaveBeenCalled();
  });
});

describe('captureBoard', () => {
  it('addresses the exact tab and returns lossless bytes of the rendered viewport', async () => {
    const host = editor();
    fileReader();
    const region = { left: -10, bottom: 0, right: 50.5, top: 30 };
    const result = await captureBoard(host.api, 'pcb', region);
    expect(host.zoomToRegion).toHaveBeenCalledWith(-10, 50.5, 30, 0, 'tab');
    expect(host.getCurrentRenderedAreaImage).toHaveBeenCalledWith('tab');
    expect(result).toEqual({ boardId: 'pcb', region, unit: 'mil',
      image: { mimeType: 'image/png', byteLength: 8, base64: 'iVBORw0KGgo=' } });
  });

  it('rejects malformed or degenerate bounds before zooming', async () => {
    const host = editor();
    for (const region of [null, {}, { left: 0, right: 1, top: 0, bottom: 0 },
      { left: -Infinity, right: 1, top: 1, bottom: 0 }, { left: 0, right: 1, top: 1, bottom: 0, layer: 1 }]) {
      await expect(captureBoard(host.api, 'pcb', region)).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    }
    expect(host.getCurrentDocumentInfo).not.toHaveBeenCalled();
  });

  it('rejects an unavailable frame, declined zoom, and a board switch during capture', async () => {
    const host = editor();
    fileReader();
    host.zoomToRegion.mockResolvedValueOnce(false);
    await expect(captureBoard(host.api, 'pcb', { left: 0, right: 2, top: 2, bottom: 0 })).rejects.toMatchObject({ code: 'ZOOM_FAILED' });
    expect(host.getCurrentRenderedAreaImage).not.toHaveBeenCalled();
    host.getCurrentRenderedAreaImage.mockResolvedValueOnce(undefined);
    await expect(captureBoard(host.api, 'pcb')).rejects.toMatchObject({ code: 'CAPTURE_UNAVAILABLE' });
    host.getCurrentDocumentInfo.mockResolvedValueOnce(doc).mockResolvedValueOnce({ ...doc, tabId: 'other' });
    await expect(captureBoard(host.api, 'pcb')).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
    expect(host.zoomToRegion).toHaveBeenCalledTimes(1);
  });
});
