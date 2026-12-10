import { activeBoard, BoardAccessError, verifyFocus } from './board-context';
import { canvasRecords, sameCanvas, type CanvasRecords } from './board-copy';
import { createHost } from './host';

type Change = 'added' | 'removed' | 'modified' | 'unchanged';
interface Item {
  change: Change; type: string; id: string; net?: string; wasLocked: boolean; locked: boolean;
  locatable: boolean;
}
interface Frame { boardId: string; projectId: string; records: CanvasRecords }
const nativeShapes = new Set(['COMPONENT','PAD','LINE','ARC','POLY','POLYLINE','VIA','FILL','POUR','REGION','STRING','TEXT']);

export function compareRecords(source: CanvasRecords, target: CanvasRecords) {
  const changed: Item[] = [], locked: Item[] = [];
  const counts = { added: 0, removed: 0, modified: 0, lockedChanges: 0 };
  for (const key of new Set([...source.keys(), ...target.keys()])) {
    const oldText = source.get(key), newText = target.get(key);
    const before = oldText === undefined ? null : JSON.parse(oldText);
    const after = newText === undefined ? null : oldText === newText ? before : JSON.parse(newText);
    const change = oldText === undefined ? 'added' : newText === undefined ? 'removed' :
      oldText !== newText ? 'modified' : 'unchanged';
    const wasLocked = before?.locked === true, isLocked = after?.locked === true;
    if (change === 'unchanged' && !isLocked) continue;
    const header = JSON.parse(key);
    const item: Item = { change, type: header.type, id: typeof header.id === 'string' ? header.id : JSON.stringify(header.id),
      net: after?.netName || before?.netName, wasLocked, locked: isLocked,
      locatable: typeof header.id === 'string' && nativeShapes.has(header.type) };
    if (change !== 'unchanged') {
      changed.push(item);
      counts[change]++;
      if (wasLocked) counts.lockedChanges++;
    }
    if (isLocked || wasLocked) locked.push(item);
  }
  return { changed, locked, counts };
}

async function capture(api: EDA, boardId: string): Promise<Frame> {
  const doc = await activeBoard(api, boardId);
  if (!doc.parentProjectUuid) throw new BoardAccessError('NO_PROJECT','无法核对所属工程。');
  const records = await canvasRecords(api);
  await verifyFocus(api, doc);
  return { boardId, projectId: doc.parentProjectUuid, records };
}

export function createBoardReview(api: EDA) {
  let source: Frame | undefined;
  let comparison: { source: Frame; target: Frame; delta: ReturnType<typeof compareRecords> } | undefined;
  const info = (message: string) => api.sys_Dialog.showInformationMessage(message, 'ChatElectra · 工程对比');
  const host = createHost(api);
  const reportError = (error: unknown) => info(error instanceof Error ? error.message : String(error));

  async function pin(boardId: string) {
    source = await capture(api, boardId);
    comparison = undefined;
    return { sourceBoardId: boardId, records: source.records.size };
  }

  async function compare(boardId: string, sourceBoardId: string) {
    const original = source;
    if (!original || original.boardId !== sourceBoardId) throw new BoardAccessError('NO_REVIEW_SOURCE','请先在原板记录对比基线。');
    const target = await capture(api, boardId);
    if (source !== original || original.projectId !== target.projectId) throw new BoardAccessError('REVIEW_SCOPE','原图与候选必须来自同一工程和同一次基线。');
    const delta = compareRecords(original.records, target.records);
    comparison = { source: original, target, delta };
    return { sourceBoardId, boardId, counts: delta.counts, lockedRecords: delta.locked.length };
  }

  async function pinMenu() {
    try {
      const result = await pin((await activeBoard(api)).uuid);
      info('已记录原板 ' + result.sourceBoardId + '。在候选 PCB 标签页选择「与原图对比」。');
    } catch (error) { reportError(error); }
  }

  async function compareMenu() {
    try {
      if (!source) throw Error('先在原板的 ChatElectra 菜单选择「记录当前板为原图」。');
      const current = await activeBoard(api);
      const summary = await compare(current.uuid, source.boardId);
      const review = comparison!;
      const { added, removed, modified, lockedChanges } = summary.counts;
      const headline = '新增 ' + added + '　移除 ' + removed + '　修改 ' + modified + '　原锁定记录变更 ' + lockedChanges;
      const choose = (options: ISYS_DialogSelectOption[], title: string, body: string, callback: (value:string)=>Promise<void>) =>
        api.sys_Dialog.showSelectDialog(options, body, '', title, options[0]?.value, false, async value => {
          if (!value) return;
          try {
            if (comparison !== review) throw Error('对比基线已更新，请重新查看。');
            await callback(value);
          } catch (error) { reportError(error); }
        });
      const open = async (frame: Frame) => {
        const now = await activeBoard(api);
        if (now.parentProjectUuid !== frame.projectId || ![review.source.boardId,review.target.boardId].includes(now.uuid)) {
          throw Error('当前标签页已经离开这组对比。');
        }
        if (now.uuid !== frame.boardId) {
          const tab = await api.dmt_EditorControl.openDocument(frame.boardId);
          if (!tab || !await api.dmt_EditorControl.waitForDocumentReady(tab)) throw Error('目标板尚未就绪。');
        }
        const live = await capture(api, frame.boardId);
        if (live.projectId !== frame.projectId || !sameCanvas(live.records,frame.records)) throw Error('画布已改变，请重新记录或比较。');
      };
      const labels = {added:'新增',removed:'移除',modified:'修改',unchanged:'未变'};
      const showPage = (items: Item[], title: string, offset = 0) => {
        if (!items.length) return info(title + ' · 0 项');
        const options = items.slice(offset, offset + 40).map((item,i) => ({ value:String(offset+i),
          displayContent: labels[item.change] + '　' + item.type + '　' + (item.net ? item.net + '　' : '') + item.id }));
        if (offset > 0) options.push({value:'prev',displayContent:'上一页'});
        if (offset+40 < items.length) options.push({value:'next',displayContent:'下一页'});
        choose(options,title,'第 ' + (offset+1) + '–' + Math.min(offset+40,items.length) + ' 项，共 ' + items.length + ' 项',async value => {
          if (value === 'next' || value === 'prev') return showPage(items,title,offset+(value === 'next' ? 40 : -40));
          const item = items[Number(value)];
          if (!item) return;
          if (!item.locatable) { info(item.type + '　' + item.id + '\n该原生记录没有独立画布位置。'); return; }
          const frame = item.change === 'removed' ? review.source : review.target;
          await open(frame);
          await host.locateObject(item.id,frame.boardId);
        });
      };
      choose([{value:'changes',displayContent:'仅看变化　' + review.delta.changed.length},
        {value:'locks',displayContent:'仅看锁定　' + review.delta.locked.length},
        {value:'source',displayContent:'打开原图　' + review.source.boardId},
        {value:'target',displayContent:'打开候选　' + review.target.boardId}],
        'ChatElectra · 工程对比', headline, async value => {
          if (value === 'changes') showPage(review.delta.changed,'变化记录');
          else if (value === 'locks') showPage(review.delta.locked,'锁定记录');
          else if (value === 'source' || value === 'target') await open(review[value]);
        });
    } catch (error) { reportError(error); }
  }
  return { pin, compare, pinMenu, compareMenu };
}
