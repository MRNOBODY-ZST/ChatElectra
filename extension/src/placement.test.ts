import { describe, expect, it, vi } from 'vitest';
import { createBoardWriteGate } from './board-copy';
import { createPlacement } from './placement';
import { createRouting } from './routing';

interface Part { x: number; y: number; angle: number; locked: boolean; attrs: Record<string, string> }
function fixture() {
  let active = 'source';
  let serial = 0;
  let tabPrefix = 'tab-';
  const source: Record<string, Part> = {
    a: { x: 1, y: 2, angle: 0, locked: false, attrs: { a: 'red', b: 'top' } },
    b: { x: 20, y: 30, angle: 90, locked: false, attrs: {} },
    c: { x: 50, y: 80, angle: 0, locked: true, attrs: {} },
  };
  const boards = new Map([['source', { parts: source, line: { thickness: 6 }, label: { parentId: 'a', x: 2, y: 2, angle: 0, value: 'U1' } }]]);
  const board = () => boards.get(active)!;
  const component = (id: string) => {
    const c = board().parts[id];
    return c && {
      getState_PrimitiveId: () => id, getState_PrimitiveLock: () => c.locked,
      getState_X: () => c.x, getState_Y: () => c.y, getState_Rotation: () => c.angle,
    };
  };
  const modify = (id: string, pose: { x: number; y: number; rotation: number }) => {
    if (id === 'a') Object.assign(board().label, {
      x: pose.x + Math.cos(pose.rotation * Math.PI / 180), y: pose.y + Math.sin(pose.rotation * Math.PI / 180), angle: pose.rotation,
    });
    Object.assign(board().parts[id], { x: pose.x, y: pose.y, angle: pose.rotation });
  };
  const api = {
    sys_FileManager: { getDocumentSource: vi.fn(async () => [
      '{"type":"DOCHEAD"}||{"docType":"PCB"}',
      ...Object.entries(board().parts).map(([id, part]) => JSON.stringify({ type: 'COMPONENT', id }) + '||' + JSON.stringify(part)),
      '{"type":"LINE","id":"track"}||' + JSON.stringify(board().line),
      '{"type":"ATTR","id":"designator"}||' + JSON.stringify(board().label),
    ].join('|\n')) },
    dmt_SelectControl: { getCurrentDocumentInfo: vi.fn(async () => ({
      uuid: active, tabId: tabPrefix + active, parentProjectUuid: 'project', documentType: 3,
    })) },
    dmt_Pcb: {
      copyPcb: vi.fn(async () => {
        const id = 'copy-' + ++serial;
        const clone = structuredClone(board());
        // The saved copy can serialize the very same nested keys in another order.
        clone.parts.a.attrs = { b: 'top', a: 'red' };
        boards.set(id, clone);
        return id;
      }),
      getPcbInfo: vi.fn(async (uuid: string) => ({ uuid, parentProjectUuid: 'project' })),
    },
    dmt_Project: { waitForReady: vi.fn(async () => true) },
    dmt_EditorControl: {
      openDocument: vi.fn(async (id: string) => { active = id; return tabPrefix + id; }),
      waitForDocumentReady: vi.fn(async () => true),
    },
    pcb_PrimitiveComponent: {
      get: vi.fn(async (id: string | string[]) => Array.isArray(id) ? id.map(component).filter(Boolean) : component(id)),
      modify: vi.fn(async (id: string, pose: { x: number; y: number; rotation: number }) => { modify(id, pose); }),
    },
    pcb_Document: {
      save: vi.fn(async () => true), startAutoRouting: vi.fn(async () => ({ jobId: 'job' })),
      getAutoJobStatus: vi.fn(async () => ({ state: 'completed', jobId: 'job' })),
    },
    pcb_Net: { getAllNetsName: vi.fn(async () => ['net']) },
  };
  const gate = createBoardWriteGate(), sdk = api as unknown as EDA;
  const { previewPlacement, applyPlacementCopy } = createPlacement(sdk, gate);
  const routing = createRouting(sdk, gate);
  const args = { boardId: 'source', moves: [{ id: 'a', x: 17, y: -9, rotation: 270 }, { id: 'b', x: 31, y: 32 }] };
  async function prepare() {
    return { boardId: 'source', requestId: 'req', previewId: (await previewPlacement(args)).previewId };
  }
  return { api, args, boards, source, board, modify, previewPlacement, applyPlacementCopy, prepare, routing,
    focus: (id: string) => { active = id; }, reopen: () => { tabPrefix = 'new-tab-'; } };
}

describe('local placement on a PCB copy', () => {
  it('previews without editing, preserves omitted rotation and verifies and saves only the copy', async () => {
    const f = fixture();
    const p = await f.previewPlacement(f.args);
    expect(p).toMatchObject({ projectId: 'project', boardId: 'source', unit: 'mil',
      axes: { positiveX: 'right', positiveY: 'up' } });
    expect(p.moves).toEqual([
      { id: 'a', from: { x: 1, y: 2, rotation: 0 }, to: { x: 17, y: -9, rotation: 270 } },
      { id: 'b', from: { x: 20, y: 30, rotation: 90 }, to: { x: 31, y: 32, rotation: 90 } },
    ]);
    expect(f.api.dmt_Pcb.copyPcb).not.toHaveBeenCalled();
    expect(f.api.pcb_PrimitiveComponent.modify).not.toHaveBeenCalled();
    p.moves[0].to.x = 10000;  // The caller cannot alter the frozen plan.
    const cmd = { boardId: 'source', requestId: 'r1', previewId: p.previewId };
    const [first, retry] = await Promise.all([f.applyPlacementCopy(cmd), f.applyPlacementCopy(cmd)]);
    expect(first).toMatchObject({ state: 'completed', verified: true, confirmedIds: ['a', 'b'], copyBoardId: 'copy-1' });
    expect(f.board().parts.a.x).toBe(17);
    expect(f.source.a.x).toBe(1);
    expect(f.board().parts.c).toEqual(f.source.c);
    expect(retry).toEqual(first);
    expect(f.api.dmt_Pcb.copyPcb).toHaveBeenCalledTimes(1);
    expect(f.api.pcb_PrimitiveComponent.modify).toHaveBeenCalledTimes(2);
    expect(f.api.pcb_Document.save).toHaveBeenCalledTimes(1);
  });

  it('rejects malformed moves, locked components, missing IDs, foreign boards, duplicate IDs, and stale tabs', async () => {
    const f = fixture();
    const base = { id: 'a', x: 1, y: 2 };
    for (const moves of [[], [base, base], [{ ...base, x: Infinity }], [{...base, layer: 2}], [{...base, id: 'c'}], [{...base, id: 'missing'}]]) {
      await expect(f.previewPlacement({ boardId: 'source', moves })).rejects.toThrow();
    }
    const cmd = await f.prepare();
    await expect(f.applyPlacementCopy({ ...cmd, boardId: 'other' })).rejects.toMatchObject({ code: 'UNKNOWN_PREVIEW' });
    f.reopen();
    await expect(f.applyPlacementCopy(cmd)).resolves.toMatchObject({ state: 'failed', error: { code: 'BOARD_CHANGED' } });
    expect(f.api.dmt_Pcb.copyPcb).not.toHaveBeenCalled();
  });

  it('detects stale source or unfaithful saved copies before dispatching a move', async () => {
    const f = fixture(), cmd = await f.prepare();
    f.board().line.thickness++;
    await expect(f.applyPlacementCopy(cmd)).resolves.toMatchObject({ state: 'failed', error: { code: 'STALE_PREVIEW' } });
    expect(f.api.dmt_Pcb.copyPcb).not.toHaveBeenCalled();
    const cmd2 = { ...await f.prepare(), requestId: 'r2' };
    f.api.dmt_Project.waitForReady.mockImplementationOnce(async () => { f.boards.get('copy-1')!.line.thickness--; return true; });
    await expect(f.applyPlacementCopy(cmd2)).resolves.toMatchObject({ state: 'failed', copyBoardId: 'copy-1', error: { code: 'COPY_DIFFERS' } });
    expect(f.api.pcb_PrimitiveComponent.modify).not.toHaveBeenCalled();
  });

  it('preserves a partial copy after a lost response and never repeats a write on retry', async () => {
    const f = fixture(), cmd = await f.prepare();
    f.api.pcb_PrimitiveComponent.modify.mockImplementation(async (id, pose) => {
      f.modify(id, pose);
      if (id === 'b') throw Error('host response lost');
    });
    const result = await f.applyPlacementCopy(cmd);
    expect(result).toMatchObject({ state: 'partial', copyBoardId: 'copy-1', confirmedIds: ['a'], verified: false });
    expect(f.board().parts.b.x).toBe(31);
    expect(await f.applyPlacementCopy(cmd)).toEqual(result);
    await expect(f.applyPlacementCopy({ ...cmd, previewId: 'another' })).rejects.toMatchObject({ code: 'REQUEST_CONFLICT' });
    expect(f.api.pcb_PrimitiveComponent.modify).toHaveBeenCalledTimes(2);
    expect(f.api.pcb_Document.save).not.toHaveBeenCalled();
  });

  it.each(['copper','attribute','label-text','label-position','earlier move'] as const)('detects unexpected %s changes before saving', async change => {
    const f = fixture(), cmd = await f.prepare();
    f.api.pcb_PrimitiveComponent.modify.mockImplementation(async (id, pose) => {
      f.modify(id, pose);
      if (id !== 'b') return;
      if (change === 'copper') f.board().line.thickness++;
      if (change === 'attribute') f.board().parts.a.attrs.b = 'bottom';
      if (change === 'label-text') f.board().label.value = 'U2';
      if (change === 'label-position') f.board().label.x++;
      if (change === 'earlier move') f.board().parts.a.y++;
    });
    const result = await f.applyPlacementCopy(cmd);
    expect(result).toMatchObject({ state: 'partial', verified: false, error: {
      code: change === 'earlier move' ? 'PLACEMENT_MISMATCH' : 'PROTECTED_RECORD_CHANGED',
    } });
    expect(f.api.pcb_Document.save).not.toHaveBeenCalled();
  });

  it('shares the active write lease with native routing and releases it after terminal status', async () => {
    const f = fixture(), cmd = await f.prepare();
    const route = { boardId: 'source', nets: ['net'], requestId: 'rt1' };
    await expect(f.routing.routeCopy(route)).resolves.toMatchObject({ state: 'submitted' });
    await expect(f.applyPlacementCopy(cmd)).rejects.toMatchObject({ code: 'BOARD_WRITE_BUSY' });
    await f.routing.routeStatus({ jobId: 'job' });
    f.focus('source');
    const pending = f.applyPlacementCopy(cmd);
    await expect(f.routing.routeCopy({ ...route, requestId: 'rt2' })).rejects.toMatchObject({ code: 'BOARD_WRITE_BUSY' });
    await expect(pending).resolves.toMatchObject({ state: 'completed' });
    f.focus('source');
    await expect(f.routing.routeCopy({ ...route, requestId: 'rt2' })).resolves.toMatchObject({ copyId: 'copy-3' });
  });
});
