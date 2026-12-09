import { BoardAccessError } from './board-context';

export interface RouteOptions {
  layers?: TPCB_LayersOfCopper[];
  cornerDegrees?: 45 | 90;
  priority: 'completion' | 'speed';
}

export function parseRouteOptions(fields: Record<string, unknown>): RouteOptions {
  const { layers, cornerDegrees, priority = 'completion' } = fields;
  if (layers !== undefined && (!Array.isArray(layers) || !layers.length ||
      !layers.every(id => Number.isSafeInteger(id) && id > 0) || new Set(layers).size !== layers.length)) {
    throw new BoardAccessError('INVALID_ROUTE_INPUT', 'layers 须为非空、无重复的信号层 ID 数组。');
  }
  if (cornerDegrees !== undefined && cornerDegrees !== 45 && cornerDegrees !== 90) {
    throw new BoardAccessError('INVALID_ROUTE_INPUT', 'cornerDegrees 须为 45 或 90。');
  }
  if (priority !== 'completion' && priority !== 'speed') {
    throw new BoardAccessError('INVALID_ROUTE_INPUT', 'priority 须为 completion 或 speed。');
  }
  return { layers: layers?.slice().sort((a, b) => a - b), cornerDegrees, priority };
}

export async function checkRouteLayers(api: EDA, layers?: TPCB_LayersOfCopper[]) {
  if (!layers) return;
  const signals = new Set((await api.pcb_Layer.getAllLayers())
    .filter(layer => layer.type === 'SIGNAL' && layer.layerStatus !== 0 && !layer.locked).map(layer => layer.id));
  if (layers.some(id => !signals.has(id))) {
    throw new BoardAccessError('INVALID_ROUTE_LAYER', '有图层未启用、已锁定或并非信号层。请核对 inspectBoard 的铜层。');
  }
}

export function conventionalRouteSettings(options: RouteOptions): IPCB_AutoRoutingProps {
  return {
    optimization: options.priority === 'speed' ? 0 : 1,
    existingPrimitiveMode: 'keep' as EPCB_AutoRoutingExistingPrimitiveMode,
    ...(options.layers && { layers: [...options.layers] }),
    ...(options.cornerDegrees && { cornerStyle: options.cornerDegrees === 45 ? 0 : 1 }),
  };
}
