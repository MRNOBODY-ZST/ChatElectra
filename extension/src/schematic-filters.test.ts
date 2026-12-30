import { afterEach, describe, expect, it, vi } from 'vitest';
import { inspectSchematicFilters, setSchematicFilters } from './schematic-filters';

const ids = { projectId: 'project', documentId: 'page' };
const doc = { documentType: 1, uuid: ids.documentId, tabId: 'page@project', parentProjectUuid: ids.projectId };
const disableWire = { key: 'wire', selectable: false };

function fixture() {
  const getCurrentDocumentInfo = vi.fn().mockResolvedValue(doc);
  const api = { dmt_SelectControl: { getCurrentDocumentInfo } } as unknown as EDA;
  const mask: Record<string, boolean> = {
    symbol: true, wire: true, pin: true, name: true, property: true, text: true, arc: true, bezier: true,
    rect: true, circle: true, ellipse: true, polyline: true, image: true, table: true,
    sheetProperty: false, 'Pin Pair': false, net: false
  };
  const names = ['Symbol', 'Wire and Bus', 'Pin', 'Name', 'Property', 'Text', 'Arc', 'Bezier', 'Rectangle',
    'Circle', 'Ellipse', 'Polyline', 'Image', 'Table', 'Drawing Property', 'Pin Pair', 'Net'];
  const boxes = Object.keys(mask).map((key, i) => ({
    dataset: { test: names[i] }, checked: mask[key], disabled: false,
    click: vi.fn(() => { boxes[i].checked = mask[key] = !mask[key]; })
  }));
  const all = { dataset: { test: 'All' }, checked: false, click: vi.fn() };
  const dialogs: unknown[] = [];
  vi.stubGlobal('document', {
    getElementById: vi.fn(),
    querySelectorAll: (selector: string) => selector.startsWith('#sch-filter') ? [all, all, ...boxes, all] : dialogs
  });
  vi.stubGlobal('gVars', {});
  vi.stubGlobal('SCH', { gVars: { selectableObjMap: { SCH: mask } } });
  const inspect = () => inspectSchematicFilters(api, ids);
  const set = (filters: unknown) => setSchematicFilters(api, { ...ids, filters });
  return { getCurrentDocumentInfo, inspect, set, mask, boxes, dialogs, all };
}

describe('schematic window selection filters', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('identifies the active page and window-wide mask, ignoring All checkboxes', async () => {
    const { mask, inspect, set, boxes, all } = fixture();
    const result = await inspect();
    expect(result).toMatchObject({ ...ids, tabId: doc.tabId, scope: 'window-schematics', panelSynced: true });
    expect(result.filters).toEqual(Object.entries(mask).map(([key, selectable]) => ({ key, selectable })));
    const changes = [disableWire, { key: 'Pin Pair', selectable: true }];
    const written = await set(changes);
    expect(written.verified).toBe(true);
    expect(written.changes.map(c => c.after)).toEqual(changes);
    expect((await set(changes)).changes).toEqual([]);
    expect(boxes[1].click).toHaveBeenCalledTimes(1);
    expect(boxes[15].click).toHaveBeenCalledTimes(1);
    expect(all.click).not.toHaveBeenCalled();
  });

  it('rejects unknown, duplicate and non-selection controls without touching the host', async () => {
    const { set, getCurrentDocumentInfo } = fixture();
    for (const value of [undefined, [], [null], [disableWire, disableWire], [{ ...disableWire, visible: false }],
      [{ key: 'wire', selectable: 'false' }], [{ key: 'toString', selectable: false }]]) {
      await expect(set(value)).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    }
    expect(getCurrentDocumentInfo).not.toHaveBeenCalled();
  });

  it('requires the same project, page, tab and document type before dispatch', async () => {
    const { getCurrentDocumentInfo, set, boxes } = fixture();
    for (const changed of [{ uuid: 'other' }, { documentType: 3 }, { parentProjectUuid: 'other' }, { tabId: 'other' }]) {
      getCurrentDocumentInfo.mockResolvedValueOnce(doc).mockResolvedValueOnce({ ...doc, ...changed });
      await expect(set([disableWire])).rejects.toMatchObject({ code: 'DOCUMENT_CHANGED' });
    }
    expect(boxes[1].click).not.toHaveBeenCalled();
  });

  it('will not post a full mask from a stale panel, a modal dialog or a disabled target', async () => {
    const { boxes, dialogs, inspect, set, mask } = fixture();
    boxes[2].checked = false;
    expect((await inspect()).panelSynced).toBe(false);
    await expect(set([disableWire])).rejects.toMatchObject({ code: 'EDITOR_UI_UNAVAILABLE' });
    boxes[2].checked = true;
    boxes[3].disabled = true;
    await expect(set([disableWire, { key: 'name', selectable: false }])).rejects.toMatchObject({ code: 'EDITOR_UI_UNAVAILABLE' });
    dialogs.push({ getClientRects: () => [1] });
    await expect(set([disableWire])).rejects.toMatchObject({ code: 'EDITOR_BUSY' });
    delete mask.pin;
    await expect(inspect()).rejects.toMatchObject({ code: 'EDITOR_UI_UNAVAILABLE' });
    expect(boxes[1].click).not.toHaveBeenCalled();
  });

  it('checks the actual mask as well as the checkbox and stops without repeating a click', async () => {
    const { boxes, set } = fixture();
    boxes[1].click.mockImplementation(() => { boxes[1].checked = false; });
    await expect(set([disableWire, { key: 'pin', selectable: false }])).rejects.toMatchObject({ code: 'FILTER_NOT_CONFIRMED' });
    expect(boxes[1].click).toHaveBeenCalledTimes(1);
    expect(boxes[2].click).not.toHaveBeenCalled();
  });
});
