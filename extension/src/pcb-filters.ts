import { BoardAccessError } from './board-context';
import { pcbBridge } from './editor-bridge';

// The PCB filter panel and the primitive readback use different names.
// The panel's POUR switch controls both the outline and filled copper (item 25).
// "FILLREGIEN" is the spelling returned by pro-pcb 4.1.122.
const primitives = {
  COMPONENT: 'COMPONENT', ATTR: 'PROPERTY', COMPONENTSILK: 'COMPONENTSILK',
  TRACK: 'TRACK', PAD_TEST: 'TESTPOINT', PAD: 'PAD', VIA: 'VIA', SUTUREVIA: 'SUTUREHOLE',
  TEXT: 'TEXT', PICTURE: 'PICTURE', IMAGE: 'IMAGE', FPC_STIFFENER: 'FPC_STIFFENER',
  DIMENSION: 'DIMENSION', D3BODY: 'D3BODY',
  SHEETBOARD: 'BOARDOUTLINE', SLOT: 'SLOTREGION', POUR: 'COPPEROUTLINE',
  REGION: 'FILLREGIEN', PROHIBIT: 'PROHIBITEDREGION', LINE: 'LINE', CONSTRAINT: 'CONSTRAINT',
  PADSPAIR: 'PADSPAIR', NETWORK: 'NETWORK', TEARDROP: 'TEARDROP', DRCTAGGING: 'DRC',
  COMBINATION: 'GROUP', LOCKED: 'LOCKED', UNLOCKED: 'UNLOCKED',
  SHELL: 'SHELL', BOSS: 'BOSS', CREASE: 'CREASE', SIDESHELLCUT: 'SIDESHELLCUT',
  TOPSHELLCUT: 'TOPSHELLCUT', SIDEENTITY: 'SIDEENTITY', TOPBOTTOMENTITY: 'TOPBOTTOMENTITY'
} as const;

type Key = keyof typeof primitives;
type Filter = { key: Key; selectable?: boolean; visible?: boolean };
type Bridge = Awaited<ReturnType<typeof pcbBridge>>;
const keys = Object.keys(primitives) as Key[];
const selectionOnly = new Set<Key>(['PADSPAIR', 'NETWORK', 'COMBINATION', 'LOCKED', 'UNLOCKED']);

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function invalid(message: string): never {
  throw new BoardAccessError('INVALID_INPUT', message);
}

function request(input: unknown, extra?: string) {
  if (!record(input) || Object.keys(input).some(k => k !== 'boardId' && k !== extra) ||
      typeof input.boardId !== 'string' || !input.boardId.trim()) {
    invalid('请传入目标 PCB 的 boardId，并核对过滤参数名。');
  }
  return { boardId: input.boardId, value: extra ? input[extra] : undefined };
}

function parseFilters(value: unknown): Filter[] {
  if (!Array.isArray(value) || !value.length || value.length > keys.length) {
    invalid(`filters 需要 1 至 ${keys.length} 个不重复的过滤项。`);
  }
  const seen = new Set<string>();
  const filters: Filter[] = [];
  for (const item of value) {
    if (!record(item) || Object.keys(item).some(k => !['key', 'selectable', 'visible'].includes(k)) ||
        typeof item.key !== 'string' || !Object.hasOwn(primitives, item.key) || seen.has(item.key)) {
      invalid('请用 inspectPcbFilters 返回的 key，每项只传一次。');
    }
    const key = item.key as Key;
    const filter: Filter = { key };
    if (Object.hasOwn(item, 'visible')) {
      if (selectionOnly.has(key) || typeof item.visible !== 'boolean') invalid(`${key} 的 visible 无效。`);
      filter.visible = item.visible;
    }
    if (Object.hasOwn(item, 'selectable')) {
      if (key === 'COMPONENTSILK' || typeof item.selectable !== 'boolean') invalid(`${key} 的 selectable 无效。`);
      filter.selectable = item.selectable;
    }
    if (filter.visible === undefined && filter.selectable === undefined) invalid(`${key} 缺少目标状态。`);
    seen.add(key);
    filters.push(filter);
  }
  return filters;
}

async function read(bridge: Bridge) {
  const raw = await bridge.rpc('pcb/editor/getPrimitiveObj', '');
  const result = new Map<Key, Filter>();
  for (const key of keys) {
    const name = primitives[key];
    const item = record(raw) && raw[name];
    if (!record(item) || item.primitive !== name) continue;
    const filter: Filter = { key };
    if (key !== 'COMPONENTSILK' && typeof item.isPick === 'boolean') filter.selectable = item.isPick;
    if (!selectionOnly.has(key) && typeof item.isVisible === 'boolean') filter.visible = item.isVisible;
    if (filter.selectable !== undefined || filter.visible !== undefined) result.set(key, filter);
  }
  if (!result.size) throw new BoardAccessError('FILTER_UNAVAILABLE', '宿主没有返回可识别的 PCB 过滤状态。');
  return result;
}

function matches(actual: Filter | undefined, target: Filter) {
  return actual && (target.selectable === undefined || actual.selectable === target.selectable) &&
    (target.visible === undefined || actual.visible === target.visible);
}

export async function inspectPcbFilters(api: EDA, input: unknown) {
  const { boardId } = request(input);
  const state = await read(await pcbBridge(api, boardId));
  return { boardId, filters: [...state.values()] };
}

export async function setPcbFilters(api: EDA, input: unknown) {
  const { boardId, value } = request(input, 'filters');
  const targets = parseFilters(value);
  const bridge = await pcbBridge(api, boardId);
  const before = await read(bridge);
  let after = before;
  async function apply(batch: Filter[]) {
    // Validate the entire request before the first dispatch, and again before
    // any child override in case the host stopped reporting a required field.
    for (const { key, visible, selectable } of targets) {
      const state = after.get(key);
      if (!state || (visible !== undefined && state.visible === undefined) ||
          (selectable !== undefined && state.selectable === undefined)) {
        const detail = after === before ? '未发送更改' : '已发送部分更改，请重新读取过滤状态';
        throw new BoardAccessError('FILTER_UNAVAILABLE', `当前宿主无法验证 ${key} 的所需状态，${detail}。`);
      }
    }
    const lists = batch.filter(t => !matches(after.get(t.key), t)).map(({ key, visible, selectable }) => ({
      key, ...(visible !== undefined && { visible }), ...(selectable !== undefined && { checked: selectable })
    }));
    if (!lists.length) return;
    const scene = await bridge.rpc('getPcbScene', '');
    if (!Array.isArray(scene) || scene.length !== 1 || ![2, 3].includes(scene[0])) {
      throw new BoardAccessError('CANVAS_BUSY', '画布正在交互或状态未知，请先核对画布再改过滤。');
    }
    await bridge.publish('applyFilter', [[{ lists }]]);
    // A publish acknowledgement doesn't prove that the panel accepted the changes.
    for (let i = 0; i < 5; i++) {
      if (i) await new Promise(resolve => setTimeout(resolve, 40));
      after = await read(bridge);
      if (batch.every(t => matches(after.get(t.key), t))) return;
    }
    const failed = batch.filter(t => !matches(after.get(t.key), t)).map(t => t.key);
    throw new BoardAccessError('FILTER_NOT_CONFIRMED', `已发送过滤请求，${failed.join(', ')} 未达到目标。请重新读取过滤状态。`);
  }

  // The panel computes differences before applying them. Changing COMPONENT
  // also sets the visibility of ATTR and COMPONENTSILK, so explicit overrides
  // must be compared against the new state in a second pass.
  const parent = targets.find(t => t.key === 'COMPONENT');
  if (parent?.visible !== undefined && parent.visible !== before.get('COMPONENT')?.visible &&
      targets.some(t => (t.key === 'ATTR' || t.key === 'COMPONENTSILK') &&
        t.visible !== undefined && t.visible !== parent.visible)) {
    await apply([parent]);
  }
  await apply(targets);
  const pour = targets.find(t => t.key === 'POUR');
  let pourDisplay;
  if (pour?.visible !== undefined) {
    const config = await bridge.rpc('pcb/getFilterConfig', '');
    const selectable = pour.selectable ?? before.get('POUR')?.selectable;
    if (!record(config) || config.CopperOutline !== pour.visible || config.CopperFilled !== pour.visible ||
        after.get('POUR')?.selectable !== selectable) {
      throw new BoardAccessError('FILTER_NOT_CONFIRMED', '未确认铺铜轮廓、填充与选择状态，请重新读取。');
    }
    pourDisplay = { outline: config.CopperOutline, filled: config.CopperFilled };
  }
  const changes = [...before.values()].flatMap(previous => {
    const current = after.get(previous.key);
    return matches(current, previous) ? [] : [{ before: previous, after: current ?? null }];
  });
  return { boardId, filters: [...after.values()], changes, verified: true, ...(pourDisplay && { pourDisplay }) };
}

export async function setPourVisibility(api: EDA, input: unknown) {
  const { boardId, value } = request(input, 'visible');
  return setPcbFilters(api, { boardId, filters: [{ key: 'POUR', visible: value }] });
}
