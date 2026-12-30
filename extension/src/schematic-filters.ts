import { BoardAccessError } from './board-context';
import { editorUi, ensureNoDialog, unavailable } from './editor-bridge';

// The schematic editor shares its selection mask across the window. Its
// checkboxes have stable, untranslated data-test names. They have no eye icon.
const labels = {
  symbol: 'Symbol', wire: 'Wire and Bus', pin: 'Pin', name: 'Name', property: 'Property',
  text: 'Text', arc: 'Arc', bezier: 'Bezier', rect: 'Rectangle', circle: 'Circle',
  ellipse: 'Ellipse', polyline: 'Polyline', image: 'Image', table: 'Table',
  sheetProperty: 'Drawing Property', 'Pin Pair': 'Pin Pair', net: 'Net'
} as const;
type Key = keyof typeof labels;
type Filter = { key: Key; selectable: boolean };
type Fields = Record<string, unknown>;
const keys = Object.keys(labels) as Key[];

function parseFilters(value: unknown): Filter[] {
  if (!Array.isArray(value) || !value.length || value.length > keys.length) {
    throw new BoardAccessError('INVALID_INPUT', `请指定 1 至 ${keys.length} 个原理图选择过滤项。`);
  }
  const seen = new Set<string>();
  const filters: Filter[] = [];
  for (const item of value) {
    if (!item || typeof item !== 'object' || Array.isArray(item) ||
        Object.keys(item).some(k => k !== 'key' && k !== 'selectable') ||
        typeof item.key !== 'string' || !Object.hasOwn(labels, item.key) || seen.has(item.key) ||
        typeof item.selectable !== 'boolean') {
      throw new BoardAccessError('INVALID_INPUT', '原理图仅支持 {key, selectable}，请核对键名、重复项和布尔值。');
    }
    seen.add(item.key);
    filters.push({ key: item.key, selectable: item.selectable });
  }
  return filters;
}

async function bind(api: EDA, fields: Fields) {
  const { projectId, documentId } = fields;
  if (typeof projectId !== 'string' || !projectId.trim() || typeof documentId !== 'string' || !documentId.trim()) {
    throw new BoardAccessError('INVALID_INPUT', '请指定 projectId 和活动原理图页的 documentId。');
  }
  const active = async (expectedTabId?: string) => {
    const doc = await api.dmt_SelectControl.getCurrentDocumentInfo();
    if (!doc?.tabId || doc.documentType !== 1 || doc.parentProjectUuid !== projectId || doc.uuid !== documentId ||
        (expectedTabId && doc.tabId !== expectedTabId)) {
      throw new BoardAccessError('DOCUMENT_CHANGED', '活动标签、工程或原理图页与请求不一致，请重新核对。');
    }
    return doc.tabId;
  };
  const tabId = await active();
  return { projectId, documentId, tabId, scope: 'window-schematics', verify: () => active(tabId) };
}

function read() {
  const { document, sch } = editorUi();
  const mask = sch?.gVars?.selectableObjMap?.SCH;
  const controls = Array.from(document.querySelectorAll<HTMLInputElement>(
    '#sch-filter input[type="checkbox"][id^="schFilterPanel_"]'
  )).filter(control => control.dataset.test !== 'All');
  const inputs = new Map(controls.map(control => [control.dataset.test, control]));
  const filters = keys.map(key => {
    const selectable = mask?.[key];
    if (typeof selectable !== 'boolean') unavailable(`未能读取原理图选择过滤项 ${key}`);
    return { key, selectable };
  });
  const panelSynced = controls.length === keys.length && filters.every(({ key, selectable }) =>
    inputs.get(labels[key])?.checked === selectable);
  return { document, inputs, filters, panelSynced };
}

export async function inspectSchematicFilters(api: EDA, fields: Fields) {
  const { verify, ...target } = await bind(api, fields);
  const { filters, panelSynced } = read();
  await verify();
  return { ...target, filters, panelSynced };
}

export async function setSchematicFilters(api: EDA, fields: Fields) {
  const targets = parseFilters(fields.filters);
  const { verify, ...target } = await bind(api, fields);
  const initial = read();
  const expected = new Map(initial.filters.map(f => [f.key, f.selectable]));
  const pending = targets.filter(t => expected.get(t.key) !== t.selectable);
  if (!initial.panelSynced || pending.some(t => initial.inputs.get(labels[t.key])?.disabled)) {
    unavailable('原理图过滤面板未同步或指定选项不可用，未发送更改');
  }

  // Each checkbox posts the whole mask. Guard all 17 fields on every step so
  // stale React state cannot overwrite concurrent changes to other controls.
  const matches = (s: ReturnType<typeof read>) => s.panelSynced &&
    s.filters.every(f => expected.get(f.key) === f.selectable);
  for (const { key, selectable } of pending) {
    await verify();
    const current = read();
    const input = current.inputs.get(labels[key]);
    if (!matches(current) || !input || input.disabled) {
      throw new BoardAccessError('FILTER_CHANGED', '原理图过滤状态已改变，已停止后续操作。请重新读取。');
    }
    ensureNoDialog(current.document);
    input.click();
    expected.set(key, selectable);
    for (let i = 0; i < 5 && !matches(read()); i++) {
      await new Promise(resolve => setTimeout(resolve, 40));
    }
    if (!matches(read())) {
      throw new BoardAccessError('FILTER_NOT_CONFIRMED', `${key} 已触发，面板与实际过滤状态未确认。请重新读取。`);
    }
  }
  await verify();
  const result = read();
  if (!matches(result)) throw new BoardAccessError('FILTER_CHANGED', '原理图选择过滤状态已改变，请重新读取。');
  const changes = result.filters.flatMap((after, i) =>
    initial.filters[i].selectable === after.selectable ? [] : [{ before: initial.filters[i], after }]);
  return { ...target, filters: result.filters, panelSynced: true, changes, verified: true };
}
