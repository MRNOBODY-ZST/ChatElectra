import { describe, expect, it, vi } from 'vitest';
import { inspectNet } from './net';

function fixture() {
  const doc = { uuid: 'pcb', tabId: 'tab', parentProjectUuid: 'project', documentType: 3 };
  const current = vi.fn(async () => doc);
  const primitiveIds = { getAllPrimitiveId: vi.fn(async () => []) };
  const primitivePage = vi.fn(async () => ({ items: [{ primitiveId: 'l1', locked: true }], hasMore: false }));
  const ratlines = vi.fn(async () => ({ items: [], hasMore: false }));
  const api = {
    dmt_SelectControl: { getCurrentDocumentInfo: current },
    pcb_Net: { getNet: async (name: string) => name === 'GPIO' ? { net: name, length: 22 } : undefined },
    pcb_Primitive: { findPrimitives: primitivePage },
    pcb_PrimitiveLine: primitiveIds, pcb_PrimitiveArc: primitiveIds, pcb_PrimitiveVia: primitiveIds,
    pcb_PrimitivePolyline: primitiveIds,
    pcb_Document: { getRatlines: ratlines, getCalculatingRatlineStatus: () => 'inactive' }
  } as unknown as EDA;
  return { api, current, primitivePage, ratlines, doc };
}

describe('network query', () => {
  it('scopes both pages to the same net and carries the host ratline computation state', async () => {
    const { api, primitivePage, ratlines } = fixture();
    const result = await inspectNet(api, { boardId: 'pcb', net: 'GPIO', limit: 2, cursor: 'geometry', ratlineCursor: 'rats' });
    expect(primitivePage).toHaveBeenCalledWith({ net: 'GPIO', limit: 2, cursor: 'geometry' });
    expect(ratlines).toHaveBeenCalledWith({ net: 'GPIO', limit: 2, cursor: 'rats' });
    expect(result).toMatchObject({ unit: 'mil', nativeLength: 22, ratlineCalculation: 'inactive' });
  });
  it('rejects a missing net or switched tab instead of presenting a result for another board', async () => {
    const { api, current, doc, primitivePage } = fixture();
    await expect(inspectNet(api, { boardId: 'pcb', net: 'missing' })).rejects.toMatchObject({ code: 'UNKNOWN_NET' });
    expect(primitivePage).not.toHaveBeenCalled();
    current.mockResolvedValueOnce(doc).mockResolvedValueOnce({ ...doc, tabId: 'new' });
    await expect(inspectNet(api, { boardId: 'pcb', net: 'GPIO' })).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
  });
});
