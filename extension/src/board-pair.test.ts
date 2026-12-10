import { describe, expect, it, vi } from 'vitest';
import { readBoardPair } from './board-pair';

const project = 'project';

function board(name: string, pcbId: string, schematicId: string, pages: string[]) {
  const parent = { parentBoardName: name as string | undefined, parentProjectUuid: project };
  return {
    name, parentProjectUuid: project,
    pcb: { ...parent, uuid: pcbId },
    schematic: { ...parent, uuid: schematicId, page: pages.map(uuid => ({ uuid, parentSchematicUuid: schematicId })) },
  };
}

function fixture() {
  // Match the two-Board ownership seen on reopening Key-Gle, plus a second page.
  const first = board('Key Gle', 'pcb-0', 'sch-0', ['sheet-0']);
  const next = board('Key Gle_1', 'pcb-1', 'sch-1', ['sheet-2', 'sheet-1']);
  const boards = [first, next];
  const list = boards.map(b => structuredClone(b.schematic));
  const pcb = structuredClone(next.pcb);
  const schematic = structuredClone(next.schematic);
  const api = {
    dmt_Pcb: { getPcbInfo: vi.fn(async (_id: string) => pcb) },
    dmt_Board: { getAllBoardsInfo: vi.fn(async () => boards) },
    dmt_Schematic: { getAllSchematicsInfo: vi.fn(async () => list), getSchematicInfo: vi.fn(async (_id: string) => schematic) },
  };
  return { first, next, boards, list, pcb, schematic, api, read: () => readBoardPair(api as unknown as EDA, project, 'pcb-1') };
}

describe('readBoardPair', () => {
  it('binds by PCB UUID and returns the agreed sorted page inventory without touching the native lists', async () => {
    const f = fixture();
    f.list[1].page.reverse();
    await expect(f.read()).resolves.toEqual({ projectId: project, boardName: 'Key Gle_1',
      pcbId: 'pcb-1', schematicId: 'sch-1', pageIds: ['sheet-1', 'sheet-2'] });
    expect(f.schematic.page.map(p => p.uuid)).toEqual(['sheet-2', 'sheet-1']);
    expect(f.api.dmt_Pcb.getPcbInfo).toHaveBeenCalledWith('pcb-1');
    expect(f.api.dmt_Schematic.getSchematicInfo).toHaveBeenCalledWith('sch-1');
  });

  it('distinguishes a detached PCB from a contradictory owner or an incomplete Board inventory', async () => {
    const f = fixture();
    f.pcb.parentBoardName = undefined;
    await expect(f.read()).rejects.toMatchObject({ code: 'BOARD_PAIR_AMBIGUOUS' });
    f.boards.pop();
    await expect(f.read()).rejects.toMatchObject({ code: 'BOARD_PAIR_AMBIGUOUS' });
    f.list[1].parentBoardName = undefined;
    await expect(f.read()).rejects.toMatchObject({ code: 'BOARD_PAIR_DETACHED' });
    f.first.schematic.uuid = '';
    await expect(f.read()).rejects.toMatchObject({ code: 'BOARD_PAIR_UNAVAILABLE' });
    expect(f.api.dmt_Schematic.getSchematicInfo).not.toHaveBeenCalled();
  });

  const contradictions: Array<[string, (f: ReturnType<typeof fixture>) => void]> = [
    ['a PCB detail from another project', f => { f.pcb.parentProjectUuid = 'elsewhere'; }],
    ['a different PCB returned by UUID', f => { f.pcb.uuid = 'another'; }],
    ['a switched project tree', f => { f.first.parentProjectUuid = 'elsewhere'; }],
    ['two boards owning the same PCB', f => { f.first.pcb.uuid = f.next.pcb.uuid; }],
    ['two boards sharing a name', f => { f.first.name = f.next.name; }],
    ['two boards sharing a schematic', f => { f.first.schematic.uuid = f.next.schematic.uuid; }],
    ['a board child PCB with a wrong project', f => { f.next.pcb.parentProjectUuid = 'outside'; }],
    ['a board child schematic with a wrong parent', f => { f.next.schematic.parentBoardName = f.first.name; }],
    ['two schematics claiming the same board', f => { f.list[0].parentBoardName = f.next.name; }],
    ['a wrong schematic detail owner', f => { f.schematic.parentBoardName = f.first.name; }],
    ['a mismatched target schematic ID', f => { f.schematic.uuid = f.first.schematic.uuid; }],
    ['a page parent inconsistent with its schematic', f => { f.schematic.page[0].parentSchematicUuid = 'other'; }],
    ['a repeated page UUID', f => { f.schematic.page[1].uuid = f.schematic.page[0].uuid; }],
    ['a missing page in the board child', f => { f.next.schematic.page.pop(); }],
    ['a missing page in the list', f => { f.list[1].page.pop(); }],
    ['a shared page between schematics', f => { f.list[0].page[0].uuid = f.schematic.page[0].uuid; }],
    ['a page UUID aliased to another PCB', f => { f.first.pcb.uuid = f.schematic.page[0].uuid; }],
  ];
  it.each(contradictions)('rejects %s', async (_, corrupt) => {
    const f = fixture();
    corrupt(f);
    await expect(f.read()).rejects.toMatchObject({ name: 'BoardAccessError', code: 'BOARD_PAIR_AMBIGUOUS' });
  });

  it('identifies missing identifiers, an absent schematic and host read errors as unavailable', async () => {
    const f = fixture();
    f.list.pop();
    await expect(f.read()).rejects.toMatchObject({ code: 'BOARD_PAIR_UNAVAILABLE' });
    f.list.push(structuredClone(f.schematic));
    f.schematic.page[1].uuid = ' ';
    await expect(f.read()).rejects.toMatchObject({ code: 'BOARD_PAIR_UNAVAILABLE' });
    f.api.dmt_Pcb.getPcbInfo.mockRejectedValueOnce(new Error('no tree'));
    await expect(f.read()).rejects.toMatchObject({ code: 'BOARD_PAIR_UNAVAILABLE' });
  });

  it('rejects empty caller IDs before contacting the host', async () => {
    const f = fixture();
    await expect(readBoardPair(f.api as unknown as EDA, '', 'pcb-1')).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    await expect(readBoardPair(f.api as unknown as EDA, project, ' ')).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    expect(f.api.dmt_Pcb.getPcbInfo).not.toHaveBeenCalled();
  });
});
