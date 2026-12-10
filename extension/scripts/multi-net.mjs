import { createHash } from 'node:crypto';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { connect, initialize, invokeExternal } from './official-mcp.mjs';
import { loadRoutingProblem, readSourceRevision, writeRoutingCopy } from './plan-selected-net.mjs';
import { planTrace } from './route-planner.mjs';

const maxNets = 3;
const maxDiagonalBoxes = 64;

function netOrders(nets) {
  if (!nets.length) return [[]];
  return nets.flatMap((net, i) => netOrders(nets.filter((_, j) => i !== j)).map(tail => [net, ...tail]));
}

// Native object boxes include copper width. For a planned diagonal use smaller
// enclosing boxes to avoid reserving an entire triangular corner of the board.
// Capping subdivision can increase rejection; the copper envelope stays covered.
function reservations(routes, current) {
  const boxes = [];
  for (const route of routes) {
    const halfWidth = route.widthMil / 2 + Math.max(0, route.clearanceMil - current.clearanceMil);
    for (let i = 1; i < route.points.length; i++) {
      const a = route.points[i - 1], b = route.points[i];
      const dx = b.x - a.x, dy = b.y - a.y;
      const parts = dx === 0 || dy === 0 ? 1 :
        Math.min(maxDiagonalBoxes, Math.ceil(Math.max(Math.abs(dx), Math.abs(dy)) / current.gridMil));
      for (let j = 0; j < parts; j++) {
        const x1 = a.x + dx * j / parts, x2 = a.x + dx * (j + 1) / parts;
        const y1 = a.y + dy * j / parts, y2 = a.y + dy * (j + 1) / parts;
        boxes.push({ id: 'candidate:' + route.net + ':' + i, bbox: {
          left: Math.min(x1, x2) - halfWidth, right: Math.max(x1, x2) + halfWidth,
          bottom: Math.min(y1, y2) - halfWidth, top: Math.max(y1, y2) + halfWidth,
        } });
      }
    }
  }
  return boxes;
}

// All orders receive the same state budget. Partial candidates stay in the
// comparison table so a short failed route cannot outrank a complete group.
export function compareNetOrders(problems, maxStates) {
  const byNet = new Map(problems.map(p => [p.metadata.net, p]));
  const orders = netOrders([...byNet.keys()].sort()).map(order => {
    const routes = [], failures = [];
    let expandedStates = 0, totalLengthMil = 0, totalBends = 0;
    for (const net of order) {
      const { trace, metadata } = byNet.get(net);
      const remaining = maxStates - expandedStates;
      if (remaining <= 0) {
        failures.push({ net, status: 'budget-exhausted', reason: 'order-state-budget' });
        continue;
      }
      const result = planTrace({ ...trace, maxStates: remaining,
        obstacles: [...trace.obstacles, ...reservations(routes, trace)] });
      expandedStates += result.expandedStates;
      if (result.status !== 'planned') {
        failures.push({ net, status: result.status, reason: result.reason, blockerIds: result.blockerIds });
        continue;
      }
      routes.push({ net, layer: metadata.layer, widthMil: trace.widthMil, clearanceMil: trace.clearanceMil,
        endpointIds: metadata.endpointIds, points: result.points, lengthMil: result.lengthMil, bends: result.bendCount });
      totalLengthMil += result.lengthMil;
      totalBends += result.bendCount;
    }
    return { order, completedNets: routes.length, totalLengthMil, totalBends, expandedStates, routes, failures };
  });
  // The generation order is lexicographic. Stable sorting supplies the last tie break.
  return orders.sort((a, b) => b.completedNets - a.completedNets || a.totalLengthMil - b.totalLengthMil || a.totalBends - b.totalBends);
}

export async function planMultipleNets(options) {
  const { nets, session, boardId, layer, invoke, maxStates = 20000 } = options;
  if (options.copyScope !== undefined && options.copyScope !== 'pcb-only') {
    throw Error('[INVALID_INPUT] 多网规划仅支持 pcb-only。');
  }
  if (!Array.isArray(nets) || nets.length < 2 || nets.length > maxNets || new Set(nets).size !== nets.length ||
      !nets.every(net => typeof net === 'string' && net.trim()) ||
      !Number.isSafeInteger(maxStates) || maxStates < 1 || maxStates > 100000) {
    throw Error('[INVALID_INPUT] 需要 2 至 3 个不同的普通网名，每个网序的状态预算为 1 至 100000。');
  }
  const problems = [];
  for (const net of [...nets].sort()) {
    const problem = await loadRoutingProblem({ ...options, net });
    if (problem.status) return { ...problem, boardId, net };
    if (problems.length && problems[0].metadata.sourceRevision !== problem.metadata.sourceRevision) {
      throw Error('[STALE_BASELINE] 读取不同网络期间工程或规则已变化。');
    }
    problems.push(problem);
  }
  const { sourceRevision, bounds, gridMil } = problems[0].metadata;
  const orders = compareNetOrders(problems, maxStates);
  const check = await readSourceRevision(invoke, boardId, nets[0]);
  if (check.revision !== sourceRevision) throw Error('[STALE_BASELINE] 比较网序期间源板已变化。');
  const winner = orders[0];
  const rules = problems.map(({ metadata: { net, ruleSources, widthMil, clearanceMil, endpointIds } }) =>
    ({ net, widthMil, clearanceMil, endpointIds, ruleSources }));
  const summary = { boardId, layer, bounds, sourceRevision, gridMil, maxStatesPerOrder: maxStates, rules, orders, winner };
  if (winner.completedNets < nets.length) {
    const failures = orders.flatMap(o => o.failures);
    const status = winner.completedNets ? 'partial' : failures.some(f => f.status === 'unsupported') ? 'unsupported' :
      failures.some(f => f.status === 'budget-exhausted') ? 'budget-exhausted' : 'blocked';
    return { ...summary, status, reason: 'no-complete-order' };
  }
  const baselineId = createHash('sha256').update(JSON.stringify(['multi-net/v1', session, boardId, sourceRevision,
    layer, bounds, gridMil, maxStates, winner.routes])).digest('hex');
  return { ...summary, status: 'planned', baselineId };
}

export async function applyMultipleNets(options) {
  if (!/^[0-9a-f]{64}$/.test(options.baselineId ?? '') || typeof options.requestId !== 'string' || !options.requestId.trim()) {
    throw Error('[INVALID_APPLY] 需要已预览的整组 baselineId 和非空 requestId。');
  }
  const plan = await planMultipleNets(options);
  if (plan.status !== 'planned' || plan.baselineId !== options.baselineId) {
    throw Error('[STALE_BASELINE] 整组候选或源板已变化，请重新预览。');
  }
  const bridge = await options.invoke('return await external.chatElectra.bridgeInfo(__CLI__.args);', {});
  if (!bridge.tools?.includes('routePathsCopy')) throw Error('[UNSUPPORTED_BRIDGE] 当前插件缺少 routePathsCopy 多网副本写入接口。');
  const paths = plan.winner.routes.map(({ net, layer, widthMil, points }) => ({ net, layer, widthMil, points }));
  return writeRoutingCopy(options.invoke, plan.boardId, paths[0].net, plan.sourceRevision,
    { boardId: plan.boardId, requestId: options.requestId, paths }, true);
}

async function main() {
  const { values: v } = parseArgs({ options: {
    session: { type: 'string' }, board: { type: 'string' }, net: { type: 'string', multiple: true }, layer: { type: 'string' },
    bounds: { type: 'string' }, 'grid-mil': { type: 'string' }, 'max-states': { type: 'string' },
    'copy-scope': { type: 'string' }, apply: { type: 'boolean' }, baseline: { type: 'string' }, 'request-id': { type: 'string' }, help: { type: 'boolean', short: 'h' },
  } });
  if (v.help) return console.log('node extension/scripts/multi-net.mjs --session ID --board UUID --net A --net B [--net C] --layer ID --bounds "left,bottom,right,top" [--grid-mil N] [--max-states N] [--apply --baseline HASH --request-id ID]');
  if (!v.apply && (v.baseline || v['request-id'])) throw Error('写入参数需要 --apply');
  if (v['copy-scope'] !== undefined && v['copy-scope'] !== 'pcb-only') throw Error('[INVALID_INPUT] 多网规划仅支持 pcb-only。');
  const coords = v.bounds?.split(',');
  if (coords?.length !== 4 || coords.some(c => !c.trim())) throw Error('--bounds 需要 left,bottom,right,top 四个 mil 坐标');
  const [left, bottom, right, top] = coords.map(Number);
  const client = connect('lceda-pro', 45000);
  try {
    await initialize(client, 'chatelectra-multi-net');
    const options = { session: v.session, boardId: v.board, layer: Number(v.layer), nets: v.net,
      bounds: { left, bottom, right, top }, gridMil: v['grid-mil'] === undefined ? undefined : Number(v['grid-mil']),
      maxStates: v['max-states'] === undefined ? undefined : Number(v['max-states']),
      invoke: (code, args) => invokeExternal(client, v.session, 45000, code, args) };
    const result = v.apply ? await applyMultipleNets({ ...options, baselineId: v.baseline, requestId: v['request-id'] }) :
      await planMultipleNets(options);
    console.log(JSON.stringify(result, null, 2));
    if (v.apply && result.state !== 'completed') process.exitCode = 2;
  } finally { await client.close(); }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  main().catch(error => { console.error(JSON.stringify({ status: 'error', reason: error.message })); process.exitCode = 1; });
}
