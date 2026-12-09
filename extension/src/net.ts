import { activeBoard, BoardAccessError, verifyFocus } from './board-context';

export interface NetQuery {
  boardId: string;
  net: string;
  limit?: number;
  cursor?: string;
  ratlineCursor?: string;
}

export async function inspectNet(api: EDA, query: NetQuery) {
  const doc = await activeBoard(api, query.boardId);
  const limit = query.limit ?? 50;
  if (!Number.isSafeInteger(limit) || limit < 1 || limit > 100 || !query.net.trim()) {
    throw new BoardAccessError('INVALID_QUERY', '需要非空网络名；limit 须为 1 至 100 的整数。');
  }
  const net = await api.pcb_Net.getNet(query.net);
  if (!net || net.net !== query.net) throw new BoardAccessError('UNKNOWN_NET', '当前板上没有该网络。');
  const [geometry, rats, calculation, lines, arcs, polylines, vias] = await Promise.all([
    api.pcb_Primitive.findPrimitives({ net: query.net, cursor: query.cursor, limit }),
    api.pcb_Document.getRatlines({ net: query.net, cursor: query.ratlineCursor, limit }),
    api.pcb_Document.getCalculatingRatlineStatus(),
    api.pcb_PrimitiveLine.getAllPrimitiveId(query.net),
    api.pcb_PrimitiveArc.getAllPrimitiveId(query.net),
    api.pcb_PrimitivePolyline.getAllPrimitiveId(query.net),
    api.pcb_PrimitiveVia.getAllPrimitiveId(query.net)
  ]);
  await verifyFocus(api, doc);
  return {
    boardId: doc.uuid, net: net.net, unit: 'mil', nativeLength: net.length,
    traces: { lines: lines.length, arcs: arcs.length, polylines: polylines.length, vias: vias.length },
    geometry, ratlines: rats, ratlineCalculation: calculation
  };
}
