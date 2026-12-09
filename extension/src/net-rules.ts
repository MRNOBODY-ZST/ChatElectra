import { activeBoard, BoardAccessError, verifyFocus } from './board-context';

type NativeObject = Record<string, unknown>;
const ruleFields = ['Track', 'Via Size', 'Safe Spacing'] as const;
type RuleField = typeof ruleFields[number];
type RuleState = 'resolved' | 'partial' | 'unknown';

function object(value: unknown): NativeObject | undefined {
  if (value !== null && typeof value === 'object' && !Array.isArray(value)) return value as NativeObject;
}

function references(row: NativeObject) {
  return Object.fromEntries(ruleFields.map(key => [key, typeof row[key] === 'string' ? row[key] : null]));
}

function assignments(input: unknown, net: string) {
  const matches: { scope: 'net' | 'netClass'; name: string; references: ReturnType<typeof references>;
    memberReferences?: ReturnType<typeof references>; differences?: RuleField[] }[] = [];
  for (const row of Array.isArray(input) ? input : []) {
    if (!object(row)) continue;
    if (row.type === 'net' && row.name === net) matches.push({ scope: 'net', name: net, references: references(row) });
    if (row.type !== 'netClass' || typeof row.name !== 'string' || !Array.isArray(row.sub)) continue;
    for (const member of row.sub) {
      if (!object(member) || member.name !== net) continue;
      // The SDK gives the class row precedence and retains a separate copy on the member.
      const parent = references(row), child = references(member);
      matches.push({ scope: 'netClass', name: row.name, references: parent, memberReferences: child,
        differences: ruleFields.filter(key => parent[key] !== child[key]) });
    }
  }
  return matches;
}

interface RuleSource {
  field: RuleField;
  reference: string | null;
  ruleKey: string | null;
  sourceUnit: string | null;
  configPath: string[];
}

function resolveRule(config: NativeObject | undefined, field: RuleField, matches: ReturnType<typeof assignments>) {
  const section = field === 'Safe Spacing' ? 'Spacing' : 'Physics';
  const category = object(object(config?.[section])?.[field]);
  const reference = matches.length === 1 ? matches[0].references[field] : null;
  const source: RuleSource = { field, reference, ruleKey: null, sourceUnit: null, configPath: ['config', section, field] };
  if (matches.length !== 1) return { source, reason: matches.length ? 'ambiguous-assignment' : 'missing-assignment' };
  if (typeof reference !== 'string' || !reference.trim()) return { source, reason: 'unset-reference' };
  if (!category) return { source, reason: 'missing-category' };
  // A named reference addresses a key in the category map. Never fall back to
  // the default for a dangling name or pick the first of multiple defaults.
  const candidates = reference === 'default'
    ? Object.entries(category).filter(([, value]) => object(value)?.isSetDefault === true)
    : Object.entries(category).filter(([key]) => key === reference);
  if (candidates.length !== 1) return { source, reason: candidates.length ? 'ambiguous-default' : 'missing-rule' };
  const [key, raw] = candidates[0];
  source.ruleKey = key;
  source.configPath.push(key);
  const rule = object(raw);
  source.sourceUnit = typeof rule?.unit === 'string' ? rule.unit : null;
  if (!rule || (source.sourceUnit !== 'mm' && source.sourceUnit !== 'mil')) return { source, reason: 'unknown-unit' };
  return { source, rule };
}

function toMil(value: unknown, unit: string | null, allowZero = false) {
  if (unit !== 'mm' && unit !== 'mil') return null;
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0 || (!allowZero && value === 0)) return null;
  const converted = unit === 'mm' ? value / 0.0254 : value;
  return Number.isFinite(converted) ? Number(converted.toPrecision(15)) : null;
}

function stateFrom(values: (number | null)[]): RuleState {
  if (!values.some(value => value !== null)) return 'unknown';
  return values.every(value => value !== null) ? 'resolved' : 'partial';
}

type Resolved = ReturnType<typeof resolveRule>;

function trackRule({ rule, source, reason }: Resolved) {
  const form = object(rule?.form);
  const rows = Object.entries(object(form?.data) ?? {}).map(([key, raw]) => {
    const layerId = /^[1-9]\d*$/.test(key) && Number.isSafeInteger(Number(key)) ? Number(key) : null;
    const data = object(raw);
    const minMil = toMil(data?.minValue, source.sourceUnit);
    const defaultMil = toMil(data?.defaultValue, source.sourceUnit);
    const maxMil = toMil(data?.maxValue, source.sourceUnit);
    return { key, layerId, minMil, defaultMil, maxMil };
  });
  const lengthsState = stateFrom(rows.flatMap(row => [row.minMil, row.defaultMil, row.maxMil]));
  const state = lengthsState === 'resolved' && rows.some(row => row.layerId === null) ? 'partial' : lengthsState;
  return { state, source, reason: reason ?? (state === 'resolved' ? undefined : 'incomplete-layer-data'),
    nativeStatus: typeof form?.status === 'number' ? form.status : null, rows };
}

function viaRule({ rule, source, reason }: Resolved) {
  const form = object(rule?.form);
  const outerDiameterMil = toMil(form?.viaOuterdiameterDefault, source.sourceUnit);
  const holeDiameterMil = toMil(form?.viaInnerdiameterDefault, source.sourceUnit);
  const state = stateFrom([outerDiameterMil, holeDiameterMil]);
  return { state, source, reason: reason ?? (state === 'resolved' ? undefined : 'incomplete-via-data'),
    outerDiameterMil, holeDiameterMil, outerMinMil: toMil(form?.viaOuterdiameterMin, source.sourceUnit),
    outerMaxMil: toMil(form?.viaOuterdiameterMax, source.sourceUnit),
    holeMinMil: toMil(form?.viaInnerdiameterMin, source.sourceUnit), holeMaxMil: toMil(form?.viaInnerdiameterMax, source.sourceUnit) };
}

function spacingRule({ rule, source, reason }: Resolved) {
  // A lower-triangular matrix has only one stored orientation for most pairs.
  // Resolve the row and column labels independently; a full matrix may contain both.
  const row: unknown[] = Array.isArray(rule?.row) ? rule.row : [];
  const column: unknown[] = Array.isArray(rule?.column) ? rule.column : [];
  const otherObjects = ['Track', 'SMD Pad', 'TH Pad', 'Via', 'Board Outline'];
  const tables = Object.entries(object(rule?.tables) ?? {}).map(([tableKey, raw]) => {
    const table = object(raw);
    const matrix: unknown[] = Array.isArray(table?.content) ? table.content : [];
    function cell(a: string, b: string) {
      const i = row.indexOf(a), j = column.indexOf(b);
      if (i < 0 || j < 0 || row.lastIndexOf(a) !== i || column.lastIndexOf(b) !== j) return undefined;
      const line = matrix[i];
      if (!Array.isArray(line) || !Object.hasOwn(line, j)) return undefined;
      return { row: i, column: j, clearanceMil: toMil(line[j], source.sourceUnit, true) };
    }
    const trackClearances = otherObjects.map(other => {
      const direct = cell('Track', other);
      const reverse = other === 'Track' ? undefined : cell(other, 'Track');
      const cells = [direct, reverse].filter(value => value !== undefined);
      const first = cells[0]?.clearanceMil ?? null;
      return { other, clearanceMil: cells.every(value => value.clearanceMil === first) ? first : null, cells };
    });
    return { tableKey, nativeStatus: typeof table?.status === 'number' ? table.status : null, trackClearances };
  });
  const state = stateFrom(tables.flatMap(table => table.trackClearances.map(entry => entry.clearanceMil)));
  return { state, source, reason: reason ?? (state === 'resolved' ? undefined : 'incomplete-spacing-matrix'), tables };
}

function differentialPairs(raw: unknown, net: string) {
  const dict = object(raw);
  const entries: unknown[] | undefined = Array.isArray(raw) ? raw : dict ? Object.values(dict) : undefined;
  const items: { name: string; positiveNet: string; negativeNet: string }[] = [];
  let understood = 0;
  for (const value of entries ?? []) {
    const pair = object(value);
    if (typeof pair?.name !== 'string' || typeof pair.positiveNet !== 'string' || typeof pair.negativeNet !== 'string') continue;
    understood++;
    if (pair.positiveNet === net || pair.negativeNet === net) {
      items.push({ name: pair.name, positiveNet: pair.positiveNet, negativeNet: pair.negativeNet });
    }
  }
  const state: RuleState = !entries ? 'unknown' : understood === entries.length ? 'resolved' : understood ? 'partial' : 'unknown';
  return { state, items };
}

export async function inspectNetRules(api: EDA, boardId: string, net: string) {
  if (typeof boardId !== 'string' || !boardId.trim() || typeof net !== 'string' || !net.trim()) {
    throw new BoardAccessError('INVALID_INPUT', '需要目标 PCB 的 boardId 和非空网络名。');
  }
  const doc = await activeBoard(api, boardId);
  const [target, rules, current, pairs] = await Promise.all([
    api.pcb_Net.getNet(net), api.pcb_Drc.getNetRules(), api.pcb_Drc.getCurrentRuleConfiguration(),
    api.pcb_Drc.getAllDifferentialPairs()
  ]);
  await verifyFocus(api, doc);
  if (!target || target.net !== net) throw new BoardAccessError('UNKNOWN_NET', '当前板上没有该网络。');
  const matches = assignments(rules, net);
  const config = object(current?.config);
  return { boardId, net, unit: 'mil', configurationName: typeof current?.name === 'string' ? current.name : null,
    assignments: matches, track: trackRule(resolveRule(config, 'Track', matches)),
    via: viaRule(resolveRule(config, 'Via Size', matches)), spacing: spacingRule(resolveRule(config, 'Safe Spacing', matches)),
    differentialPairs: differentialPairs(pairs, net),
    applicability: { scope: 'nominal-configuration', netPairOverrides: 'not-evaluated',
      regionalOverrides: 'not-evaluated', spacingTableLayerMapping: 'not-evaluated' } };
}
