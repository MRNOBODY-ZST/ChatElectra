import { afterEach, describe, expect, it, vi } from 'vitest';
import { captureBoard } from './capture';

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
