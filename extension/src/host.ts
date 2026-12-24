import { activeBoard, BoardAccessError, verifyFocus } from './board-context';

export { BoardAccessError } from './board-context';

const PREVIEW_LIMIT = 100;
const copperShapes = ['Line', 'Arc', 'Polyline'] as EPCB_PrimitiveType[];
const viaShapes = ['Via'] as EPCB_PrimitiveType[];

export interface BoardPage {
  offset?: number;
  limit?: number;
  expectedBoardId?: string;
}

export interface DrcPage {
  offset?: number;
  limit?: number;
  groupOffset?: number;
  expectedCheckedAt?: number;
}

function pageBounds(page: BoardPage) {
  const { offset = 0, limit = PREVIEW_LIMIT } = page;
  if (!Number.isSafeInteger(offset) || offset < 0 ||
      !Number.isSafeInteger(limit) || limit < 1 || limit > PREVIEW_LIMIT) {
    throw new BoardAccessError('INVALID_PAGE', 'offset 须为非负整数，limit 须为 1 至 100 的整数。');
  }
  return { offset, end: offset + limit };
}

function summarizeComponent(component: IPCB_PrimitiveComponent) {
  return {
    id: component.getState_PrimitiveId(),
    designator: component.getState_Designator() ?? '',
    layer: component.getState_Layer(),
    x: component.getState_X(),
    y: component.getState_Y(),
    rotation: component.getState_Rotation(),
    locked: component.getState_PrimitiveLock(),
  };
}

// getAllSelectedPrimitives returns native primitive wrappers with a common
// base type; getters below vary by the concrete primitive kind.
type SelectedPrimitive = IPCB_Primitive & {
  getState_Net?: () => string;
  getState_Designator?: () => string | undefined;
  getState_PrimitiveLock?: () => boolean;
  getState_Layer?: () => number;
};

function summarizeSelected(object: SelectedPrimitive) {
  return {
    id: object.getState_PrimitiveId(),
    type: object.getState_PrimitiveType(),
    net: object.getState_Net?.(),
    designator: object.getState_Designator?.(),
    layer: object.getState_Layer?.(),
    locked: object.getState_PrimitiveLock?.(),
  };
}

export function createHost(api: EDA) {
  async function countPrimitives(query: IPCB_FindPrimitivesOptions) {
    let page = await api.pcb_Primitive.findPrimitives({ ...query, limit: 1 });
    // total is optional in the SDK. Older hosts can still report an exact
    // count by paging, without returning their geometry to the MCP client.
    if (page.total !== undefined && Number.isSafeInteger(page.total) && page.total >= page.items.length) {
      return page.total;
    }
    let count = page.items.length;
    const seen = new Set<string>();
    while (page.hasMore) {
      if (!page.nextCursor || seen.has(page.nextCursor)) {
        throw new BoardAccessError('INVALID_PAGE', '宿主图元分页游标无效，无法计算完整数量。');
      }
      seen.add(page.nextCursor);
      page = await api.pcb_Primitive.findPrimitives({ ...query, cursor: page.nextCursor, limit: 1000 });
      count += page.items.length;
    }
    return count;
  }

  async function inspectBoard(page: BoardPage = {}) {
    const { offset, end } = pageBounds(page);
    const doc = await activeBoard(api, page.expectedBoardId);
    const [board, ids, nets, layers, vias] = await Promise.all([
      api.dmt_Pcb.getPcbInfo(doc.uuid),
      api.pcb_PrimitiveComponent.getAllPrimitiveId(),
      api.pcb_Net.getAllNetsName(),
      api.pcb_Layer.getAllLayers(),
      countPrimitives({ types: viaShapes }),
    ]);
    if (!board || board.uuid !== doc.uuid ||
        (doc.parentProjectUuid && board.parentProjectUuid !== doc.parentProjectUuid)) {
      throw new BoardAccessError('BOARD_CHANGED', '未读到当前 PCB 的工程元数据，请重新激活目标板。');
    }
    const copper = layers.filter(layer => layer.layerStatus !== 0 &&
      (layer.type === 'SIGNAL' || layer.type === 'PLANE'));
    if (!copper.length) {
      throw new BoardAccessError('INVALID_LAYERS', '宿主未返回已启用的铜层，无法统计铜层线段。');
    }
    const componentPage = ids.sort().slice(offset, end);
    const [components, tracks] = await Promise.all([
      componentPage.length ? api.pcb_PrimitiveComponent.get(componentPage) : [],
      countPrimitives({ types: copperShapes, layers: copper.map(layer => layer.id) }),
    ]);
    await verifyFocus(api, doc);
    const byId = new Map(components.map(component => [component.getState_PrimitiveId(), component]));
    const items = componentPage.map(id => {
      const component = byId.get(id);
      if (!component) {
        throw new BoardAccessError('OBJECT_CHANGED', '读取期间器件已发生变化，请刷新。');
      }
      return summarizeComponent(component);
    });
    return {
      boardId: board.uuid,
      boardName: board.name,
      projectId: board.parentProjectUuid,
      hostVersion: api.sys_Environment.getEditorCurrentVersion(),
      capturedAt: new Date().toISOString(),
      unit: 'mil' as const,
      counts: { components: ids.length, nets: nets.length, copperLayers: copper.length, tracks, vias },
      copperLayers: copper.map(layer => ({ id: layer.id, name: layer.name, type: layer.type, locked: layer.locked })),
      components: items,
      componentsTruncated: ids.length > end,
      nets: nets.sort().slice(offset, end),
      netsTruncated: nets.length > end,
      offset,
    };
  }

  async function inspectSelection(expectedBoardId?: string, page: BoardPage = {}) {
    const { offset, end } = pageBounds(page);
    const doc = await activeBoard(api, expectedBoardId);
    // In 4.1.128 the generic ID lookup can omit valid tracks. The selection
    // API returns their concrete native wrappers in a single call.
    const selected = await api.pcb_SelectControl.getAllSelectedPrimitives();
    await verifyFocus(api, doc);
    selected.sort((a, b) => a.getState_PrimitiveId().localeCompare(b.getState_PrimitiveId()));
    return {
      boardId: doc.uuid, total: selected.length,
      items: selected.slice(offset, end).map(summarizeSelected),
      truncated: selected.length > end, offset,
    };
  }

  async function locateObject(id: string, expectedBoardId: string, scaleRatio?: unknown) {
    if (!id || !expectedBoardId) {
      throw new BoardAccessError('INVALID_TARGET', '定位需要图元 ID 和所属 PCB ID。');
    }
    if (scaleRatio !== undefined && (typeof scaleRatio !== 'number' || !Number.isFinite(scaleRatio) || scaleRatio <= 0)) {
      throw new BoardAccessError('INVALID_INPUT', 'scaleRatio 须为有限正数。');
    }
    const doc = await activeBoard(api, expectedBoardId);
    const box = await api.pcb_Primitive.getPrimitivesBBox([id]);
    if (!box || ![box.minX, box.maxX, box.minY, box.maxY].every(Number.isFinite) ||
        box.minX > box.maxX || box.minY > box.maxY) {
      throw new BoardAccessError('OBJECT_NOT_FOUND', '图元已不存在或无法定位其边界。');
    }
    await verifyFocus(api, doc);
    // Bind the viewport action to a specific tab. Keep the engineer's
    // existing selection, including when a DRC finding is inspected.
    const result = { boardId: doc.uuid, id, located: true as const };
    if (scaleRatio !== undefined) {
      const centerX = box.minX / 2 + box.maxX / 2;
      const centerY = box.minY / 2 + box.maxY / 2;
      const bounds = await api.dmt_EditorControl.zoomTo(centerX, centerY, scaleRatio, doc.tabId);
      if (!bounds || ![bounds.left, bounds.right, bounds.top, bounds.bottom].every(Number.isFinite) ||
          bounds.left >= bounds.right || bounds.bottom >= bounds.top) {
        throw new BoardAccessError('LOCATE_FAILED', '编辑器未返回有效的视口边界。');
      }
      await verifyFocus(api, doc);
      const { left, right, top, bottom } = bounds;
      return { ...result, nativeViewportBounds: { left, right, top, bottom } };
    }
    const pad = Math.max(12, (box.maxX - box.minX) * 0.15, (box.maxY - box.minY) * 0.15);
    const located = await api.dmt_EditorControl.zoomToRegion(
      box.minX - pad, box.maxX + pad, box.maxY + pad, box.minY - pad, doc.tabId,
    );
    if (!located) throw new BoardAccessError('LOCATE_FAILED', '编辑器未能缩放到该图元。');
    await verifyFocus(api, doc);
    return result;
  }

  // The SDK only guarantees groups on checkDetailed. Keep one report's summaries,
  // never the full violations, and still consult the host for every continuation.
  let drcGroups: { key: string; items: { name: string; count: number }[] } | undefined;

  async function runDrc(expectedBoardId?: string, page: DrcPage = {}) {
    const { offset, end } = pageBounds(page);
    const { offset: groupOffset, end: groupEnd } = pageBounds({ offset: page.groupOffset });
    const doc = await activeBoard(api, expectedBoardId);
    if ((offset > 0 || groupOffset > 0) && page.expectedCheckedAt === undefined) {
      throw new BoardAccessError('MISSING_REPORT_ID', '翻页需要首次 DRC 的 checkedAt 时间戳。');
    }
    if (page.expectedCheckedAt !== undefined && (!expectedBoardId || !Number.isSafeInteger(page.expectedCheckedAt))) {
      throw new BoardAccessError('INVALID_REPORT_ID', '读取已有 DRC 结果需要 PCB ID 和整数检查时间戳。');
    }
    const first = page.expectedCheckedAt === undefined;
    if (first) drcGroups = undefined;
    const result = first
      ? await api.pcb_Drc.checkDetailed({ includeGroups: true })
      : await api.pcb_Drc.getDrcResult();
    await verifyFocus(api, doc);
    if (page.expectedCheckedAt !== undefined && result?.checkedAt !== page.expectedCheckedAt) {
      throw new BoardAccessError('DRC_REPORT_CHANGED', '指定的 DRC 结果已过期，请从第一页重读。');
    }
    if (!Array.isArray(result?.violations) || (result.groups !== undefined && !Array.isArray(result.groups)) ||
        !Number.isSafeInteger(result.totalCount) ||
        result.totalCount < 0 || !Number.isSafeInteger(result.failedItems) || result.failedItems < 0) {
      throw new BoardAccessError('INVALID_DRC_RESULT', '宿主未返回完整的 DRC 计数与明细。');
    }
    const key = JSON.stringify([doc.parentProjectUuid, doc.uuid, doc.tabId, result.checkedAt,
      result.state, result.totalCount, result.failedItems, result.violations.length]);
    const groups = first ? result.groups?.map(({ name, count }) => ({ name, count }))
      : drcGroups?.key === key ? drcGroups.items : result.groups;
    if (groupOffset > 0 && (!groups || drcGroups?.key !== key)) {
      throw new BoardAccessError('DRC_REPORT_CHANGED', '当前标签页没有匹配的分组摘要，请从第一页重读。');
    }
    if (groupOffset > 0 && groupOffset >= (groups?.length ?? 0)) {
      throw new BoardAccessError('INVALID_PAGE', 'groupOffset 超出分组范围，请使用上一页的 nextGroupOffset。');
    }
    const truncated = end < result.violations.length;
    const groupsTruncated = groupEnd < (groups?.length ?? 0);
    if ((truncated || groupsTruncated) && !Number.isSafeInteger(result.checkedAt)) {
      throw new BoardAccessError('INVALID_DRC_RESULT', 'DRC 明细或分组有续页，但宿主未给出有效的 checkedAt。请重新检查。');
    }
    if (first && groups && Number.isSafeInteger(result.checkedAt)) drcGroups = { key, items: groups };
    let state: 'passed' | 'failed' | 'incomplete' = 'incomplete';
    if (result.failedItems === 0 && result.totalCount === result.violations.length) {
      if (result.state === 'passed' && result.totalCount === 0) state = 'passed';
      if (result.state === 'failed' && result.totalCount > 0) state = 'failed';
    }
    return {
      boardId: doc.uuid, state, checkedAt: result.checkedAt,
      totalCount: result.totalCount, failedItems: result.failedItems,
      groups: groups?.slice(groupOffset, groupEnd).map(({ name, count }) => ({ name, count })),
      groupOffset, groupCount: groups?.length, groupsTruncated, nextGroupOffset: groupsTruncated ? groupEnd : undefined,
      violations: result.violations.slice(offset, end),
      truncated, offset,
      availableCount: result.violations.length,
      unit: 'mil' as const,
    };
  }

  return { inspectBoard, inspectSelection, locateObject, runDrc };
}
