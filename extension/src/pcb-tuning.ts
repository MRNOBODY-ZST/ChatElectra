import { activeBoard, BoardAccessError, verifyFocus } from './board-context';
import { pcbBridge } from './editor-bridge';

type Fields = Record<string, unknown>;

function invalid(reason: string): never {
  throw new BoardAccessError('INVALID_INPUT', reason);
}

function record(value: unknown): value is Fields {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

function name(value: unknown): value is string {
  return typeof value === 'string' && !!value.trim();
}

function names(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(name) && new Set(value).size === value.length;
}

// The native tuning dialog divides mil by ten before it sends draw(snake_track).
// Width is the gap between legs, not the copper width or the P/N clearance.
function nativeSettings(value: unknown) {
  const keys = ['corner', 'singleSide', 'gapMil', 'minAmplitudeMil', 'additionalLengthMil', 'targetLengthMil'];
  if (!record(value) || Object.keys(value).some(key => !keys.includes(key))) {
    invalid('请检查 settings 的字段名称。');
  }
  const { corner, singleSide, gapMil, minAmplitudeMil, additionalLengthMil, targetLengthMil } = value;
  if ((corner !== 'line45' && corner !== 'line90' && corner !== 'arc90') || typeof singleSide !== 'boolean') {
    invalid('corner 需为 line45、line90 或 arc90，singleSide 需为布尔值。');
  }
  if (additionalLengthMil !== undefined && targetLengthMil !== undefined) {
    invalid('附加长度 additionalLengthMil 和目标总长 targetLengthMil 只能选一个。');
  }
  function positive(n: unknown, key: string) {
    if (typeof n !== 'number' || !Number.isFinite(n) || n / 10 <= 0) invalid(key + ' 需为有限正数，单位 mil。');
    return n / 10;
  }
  return {
    type: corner, isSingleSide: singleSide, width: positive(gapMil, 'gapMil'),
    minHeight: positive(minAmplitudeMil, 'minAmplitudeMil'),
    restrictLength: additionalLengthMil !== undefined || targetLengthMil !== undefined,
    additionalLength: additionalLengthMil === undefined || additionalLengthMil === 0
      ? 0 : positive(additionalLengthMil, 'additionalLengthMil'),
    ...(targetLengthMil !== undefined && { addedTo: positive(targetLengthMil, 'targetLengthMil') })
  };
}

async function inspect(api: EDA, boardId: string, extra: string[]) {
  const doc = await activeBoard(api, boardId);
  const [pairs, groups, nets] = await Promise.all([
    api.pcb_Drc.getAllDifferentialPairs(), api.pcb_Drc.getAllEqualLengthNetGroups(), api.pcb_Net.getAllNets()
  ]);
  await verifyFocus(api, doc);
  if ((!Array.isArray(pairs) && !record(pairs)) || !Array.isArray(groups) || !Array.isArray(nets)) {
    throw new BoardAccessError('TUNING_UNAVAILABLE', '未取得差分对、等长组或网络数据。');
  }
  // getAllNets already returns mil. Missing or ambiguous entries cannot be
  // substituted with zero, which is a valid value for an unrouted net.
  const lengths = new Map<string, number | null>();
  for (const row of nets) {
    if (name(row?.net)) lengths.set(row.net, !lengths.has(row.net) && Number.isFinite(row.length) && row.length >= 0
      ? row.length : null);
  }
  const wanted = new Set(extra);
  const length = (net: string) => lengths.get(net) ?? null;
  const unmodeled = { differentialPairs: 0, equalLengthGroups: 0 };
  const differentialPairs = Object.values(pairs).flatMap(pair => {
    if (!name(pair?.name) || !name(pair.positiveNet) || !name(pair.negativeNet) || pair.positiveNet === pair.negativeNet) {
      unmodeled.differentialPairs++;
      return [];
    }
    const { name: pairName, positiveNet, negativeNet } = pair;
    wanted.add(positiveNet).add(negativeNet);
    const p = length(positiveNet), n = length(negativeNet);
    return [{ name: pairName, positiveNet, negativeNet, differenceMil: p === null || n === null ? null : Math.abs(p - n) }];
  });
  const equalLengthGroups = groups.flatMap(group => {
    if (!name(group?.name) || !names(group.nets)) {
      unmodeled.equalLengthGroups++;
      return [];
    }
    group.nets.forEach(net => wanted.add(net));
    const values = group.nets.map(length);
    const spreadMil = values.length && values.every(n => n !== null) ? Math.max(...values) - Math.min(...values) : null;
    return [{ name: group.name, nets: group.nets, spreadMil }];
  });
  const netLengths = Array.from(wanted, net => ({ net, lengthMil: length(net) }));
  const incomplete = !!(unmodeled.differentialPairs || unmodeled.equalLengthGroups || netLengths.some(n => n.lengthMil === null));
  return { boardId, action: 'inspect', unit: 'mil', source: 'pcb_Net.getAllNets', scope: 'whole-net',
    differentialPairs, equalLengthGroups, netLengths, incomplete, unmodeled };
}

function scene(value: unknown): number[] {
  if (!Array.isArray(value) || !value.length || !value.every(Number.isSafeInteger)) {
    throw new BoardAccessError('TUNING_UNAVAILABLE', '无法识别 PCB 画布的交互状态。');
  }
  return value;
}

const idle = (s: number[]) => s.length === 1 && (s[0] === 2 || s[0] === 3);
const drawing = (s: number[]) => s.length === 2 && s[0] === 6 && s[1] === 4;

export async function pcbTuning(api: EDA, fields: Fields) {
  if (!record(fields) || Object.keys(fields).some(key => !['boardId', 'action', 'settings', 'nets'].includes(key))) {
    invalid('请检查 pcbTuning 的字段名称。');
  }
  const { boardId, action, nets, settings } = fields;
  if (!name(boardId)) invalid('请提供活动 PCB 的 boardId。');
  if (settings !== undefined && action !== 'single' && action !== 'differential') {
    invalid('只有 single 和 differential 可以指定 settings。');
  }
  if (action === 'inspect') {
    if (nets !== undefined && !names(nets)) invalid('nets 需为无重复的网络名数组。');
    return inspect(api, boardId, nets ?? []);
  }
  if (nets !== undefined) invalid('仅 inspect 可以指定 nets，交互工具需要在画布上选线。');
  if (action !== 'single' && action !== 'differential' && action !== 'routeDifferential' && action !== 'cancel') {
    invalid('请选择 inspect、single、differential、routeDifferential 或 cancel。');
  }
  const data = settings === undefined ? undefined : nativeSettings(settings);
  const bridge = await pcbBridge(api, boardId);
  const before = scene(await bridge.rpc('getPcbScene', ''));
  const cancel = action === 'cancel';
  if (cancel && idle(before)) {
    await bridge.verify();
    return { boardId, action, dispatched: false, state: 'idle', before, requiresInteraction: false };
  }
  if (cancel ? !drawing(before) : !idle(before)) {
    throw new BoardAccessError('CANVAS_BUSY', '当前画布正在进行其他操作，请先在编辑器中检查。');
  }
  await bridge.verify();
  let command: string | void;
  if (cancel) {
    command = await bridge.publish('userCancelCurrentCommand', { command: true });
  } else if (action === 'routeDifferential') {
    command = await bridge.publish('tool', 'draw(difftrack)');
  } else if (data) {
    // No UPDATE_*_EQUAL_LENGTH_TUNING event: it saves preferences to the server.
    command = await bridge.publish('toggle', { command: 'draw(snake_track)', isDiffPair: action === 'differential', data });
  } else {
    command = await bridge.publish('equalLengthTuning', action === 'differential');
  }
  // getPcbScene reports a shared drawing context, not the exact tool or any
  // generated geometry. A failed read after dispatch must not invite a retry.
  const after = await bridge.rpc('getPcbScene', '').then(scene).catch(error => {
    if (error instanceof BoardAccessError && ['BOARD_CHANGED', 'NO_ACTIVE_PCB'].includes(error.code)) throw error;
    return null;
  });
  await bridge.verify();
  const expected = cancel ? 'dropdrag' : action === 'routeDifferential' ? 'draw(difftrack)' : 'draw(snake_track)';
  const observed = (!command || command === expected) && after && (cancel ? idle(after) : drawing(after));
  return { boardId, action, dispatched: true, before, after, state: observed ? (cancel ? 'idle' : 'drawing') : 'unconfirmed',
    requiresInteraction: !cancel || !observed, observedCommand: command || null,
    toolVerified: !!observed && command === expected, settingsVerified: false, geometryVerified: false,
    ...(data && { requestedSettings: settings }),
    guidance: cancel ? '退出当前交互工具不撤销已完成的操作，请核对画布。'
      : '请在画布确认工具，点选起点并交互完成。Tab 可查看调节参数。之后用 inspect 复查网长。' };
}
