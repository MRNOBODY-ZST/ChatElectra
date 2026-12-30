import { BoardAccessError } from './board-context';
import { editorUi, ensureNoDialog, pcbBridge } from './editor-bridge';

type Bridge = Awaited<ReturnType<typeof pcbBridge>>;
type LayerId = TPCB_LayersInTheSelectable;
type Layer = { id: LayerId; name: string; type: string; visible: boolean; locked: boolean };

// Pro 4.1.148 selectLayer's own allowlist. The renderer also returns substrate,
// hole and internal rendering layers, which are not separate panel controls.
function selectable(id: unknown): id is LayerId {
  return typeof id === 'number' && Number.isSafeInteger(id) &&
    ((id >= 1 && id <= 44) || (id >= 48 && id <= 51) || (id >= 53 && id <= 59) || (id >= 71 && id <= 100));
}

function record(x: unknown): x is Record<string, unknown> {
  return !!x && typeof x === 'object' && !Array.isArray(x);
}

function invalid(message: string): never {
  throw new BoardAccessError('INVALID_INPUT', message);
}

function request(input: unknown, write: boolean) {
  const keys = write ? ['boardId', 'activeLayerId', 'layers'] : ['boardId'];
  if (!record(input) || Object.keys(input).some(k => !keys.includes(k)) ||
      typeof input.boardId !== 'string' || !input.boardId.trim()) {
    invalid('请传入目标 PCB 的 boardId，并核对图层字段名称。');
  }
  const { boardId, activeLayerId, layers } = input;
  if (activeLayerId !== undefined && !selectable(activeLayerId)) invalid('activeLayerId 需为可选图层 ID。');
  const targets = new Map<LayerId, boolean>();
  if (layers !== undefined) {
    if (!Array.isArray(layers) || !layers.length) invalid('layers 需为非空数组。');
    for (const row of layers) {
      if (!record(row) || Object.keys(row).some(k => k !== 'id' && k !== 'visible') ||
          !selectable(row.id) || targets.has(row.id) || typeof row.visible !== 'boolean') {
        invalid('每项仅含 id 和布尔值 visible，请使用不重复的可选图层 ID。');
      }
      targets.set(row.id, row.visible);
    }
  }
  if (write && !targets.size && activeLayerId === undefined) invalid('请指定 activeLayerId 或 layers。');
  return { boardId, activeLayerId, targets };
}

async function read(bridge: Bridge) {
  // The bundled getCurrentLayer is a stub, and getAllLayers drops "active".
  // Read the same PCB frame's unprojected rows for both activation and visibility.
  const raw = await bridge.rpc('pcb/extensionAPI/pcblayer-getAllLayers', '');
  const layers = new Map<LayerId, Layer>();
  let activeLayerId: LayerId | undefined;
  if (!Array.isArray(raw)) throw new BoardAccessError('LAYER_UNAVAILABLE', '未收到图层列表。');
  for (const item of raw) {
    if (!record(item) || !selectable(item.layerId) || item.layerStatus === 0) continue;
    const id = item.layerId;
    if (layers.has(id) || typeof item.visible !== 'boolean' || item.layerStatus !== (item.visible ? 1 : 2) ||
        typeof item.active !== 'boolean' || typeof item.locked !== 'boolean' || typeof item.name !== 'string' ||
        typeof item.type !== 'string' || (item.active && activeLayerId !== undefined)) {
      throw new BoardAccessError('LAYER_UNAVAILABLE', '图层信息不完整或存在多个活动层。');
    }
    if (item.active) activeLayerId = id;
    layers.set(id, { id, name: item.name, type: item.type, visible: item.visible, locked: item.locked });
  }
  if (activeLayerId === undefined) throw new BoardAccessError('LAYER_UNAVAILABLE', '无法确认当前活动图层。');
  return { activeLayerId, layers };
}

function result(boardId: string, state: Awaited<ReturnType<typeof read>>) {
  return { boardId, activeLayerId: state.activeLayerId, layers: [...state.layers.values()], verified: true };
}

export async function inspectPcbLayers(api: EDA, input: unknown) {
  const { boardId } = request(input, false);
  return result(boardId, await read(await pcbBridge(api, boardId)));
}

export async function setPcbLayers(api: EDA, input: unknown) {
  const { boardId, activeLayerId, targets } = request(input, true);
  const bridge = await pcbBridge(api, boardId);
  const before = await read(bridge);
  const expected = activeLayerId ?? before.activeLayerId;
  for (const id of [expected, ...targets.keys()]) {
    if (!before.layers.has(id)) invalid('未启用图层 ' + id + '，请核对 inspectPcbLayers。');
  }
  let after = before;
  async function apply(operation: () => Promise<boolean>) {
    const scene = await bridge.rpc('getPcbScene', '');
    if (!Array.isArray(scene) || scene.length !== 1 || (scene[0] !== 2 && scene[0] !== 3)) {
      throw new BoardAccessError('CANVAS_BUSY', '请先完成画布中的绘制或放置操作。');
    }
    await bridge.verify();
    ensureNoDialog(editorUi().document);
    const accepted = await operation();
    after = await read(bridge);
    if (accepted !== true || after.activeLayerId !== expected || before.layers.size !== after.layers.size ||
        [...before.layers.values()].some(layer => after.layers.get(layer.id)?.locked !== layer.locked)) {
      throw new BoardAccessError('LAYER_NOT_CONFIRMED', '图层操作未确认或图层状态已变化，请重新读取。');
    }
  }
  // In single-layer display mode, selecting a layer can hide the previous one.
  // Compute the requested visibility patches from that new state.
  if (before.activeLayerId !== expected) await apply(() => api.pcb_Layer.selectLayer(expected));
  for (const visible of [true, false]) {
    const ids = [...targets.keys()].filter(id => targets.get(id) === visible && after.layers.get(id)?.visible !== visible);
    // An empty array means ALL layers in this SDK.
    if (ids.length) await apply(() => visible
      ? api.pcb_Layer.setLayerVisible(ids, false)
      : api.pcb_Layer.setLayerInvisible(ids, false));
    if ([...targets].some(([id, target]) => (target || !visible) && after.layers.get(id)?.visible !== target)) {
      throw new BoardAccessError('LAYER_NOT_CONFIRMED', '图层可见性与请求不一致，请重新读取。');
    }
  }
  const changes = [...before.layers.values()].flatMap(layer => {
    const current = after.layers.get(layer.id)!;
    return current.visible === layer.visible ? [] : [{ id: layer.id, before: layer.visible, visible: current.visible }];
  });
  return { ...result(boardId, after), previousActiveLayerId: before.activeLayerId, changes };
}
