import { describe, expect, it, vi } from 'vitest';
import { inspectNetRules } from './net-rules';

const baseReferences = { Track: 'default', 'Via Size': 'default', 'Safe Spacing': 'default' };
const member = { type: 'net', name: 'SIG', ...baseReferences };
const row = ['Track', 'SMD Pad', 'TH Pad', 'Via', 'Board Outline', 'Hole'];
function width(unit = 'mm', value: unknown = 0.254) {
  return { unit, isSetDefault: true, form: { status: 1, data: { '1': { minValue: .127, defaultValue: value, maxValue: 2.54 } } } };
}
function currentConfig() {
  return { name: 'Fixture', config: { Physics: { Track: { trackWidth: width() },
    'Via Size': { viaSize: { unit: 'mm', isSetDefault: true, form: {
      viaOuterdiameterDefault: .6096, viaInnerdiameterDefault: .3048,
      viaOuterdiameterMin: .508, viaOuterdiameterMax: 2.54, viaInnerdiameterMin: .254, viaInnerdiameterMax: 1.27 } } } },
    Spacing: { 'Safe Spacing': { safeClearance: { unit: 'mm', isSetDefault: true,
      row, column: row.slice(0, -1), tables: { '1': { status: 1,
        content: [[.1524], [.2032, 1], [.254, 1, 1], [0, 1, 1, 1], [.508, 1, 1, 1, 1]] } } } } } } };
}
function setup(rules: unknown = [member], config: unknown = currentConfig(), pairs: unknown = {}) {
  const doc = { uuid: 'pcb', documentType: 3, tabId: 't', parentProjectUuid: 'p' };
  const current = vi.fn(async () => doc);
  const getRules = vi.fn(async () => rules);
  const api = { dmt_SelectControl: { getCurrentDocumentInfo: current },
    pcb_Net: { getNet: async (net: string) => net === 'SIG' ? { net } : undefined },
    pcb_Drc: { getNetRules: getRules, getCurrentRuleConfiguration: async () => config, getAllDifferentialPairs: async () => pairs }
  } as unknown as EDA;
  return { api, doc, current, getRules, inspect: () => inspectNetRules(api, 'pcb', 'SIG') };
}

describe('native nominal net rules', () => {
  it('resolves category defaults, mm to mil, triangular row/column provenance and differential-pair polarity', async () => {
    const fixture = setup([member], currentConfig(), { p: { name: 'D', positiveNet: 'SIG', negativeNet: 'SIG_N' },
      q: { name: 'Q', positiveNet: 'OTHER', negativeNet: 'OTHER_N' } });
    const result = await fixture.inspect();
    expect(result).toMatchObject({ boardId: 'pcb', net: 'SIG', unit: 'mil', configurationName: 'Fixture',
      assignments: [{ scope: 'net', name: 'SIG', references: baseReferences }],
      track: { state: 'resolved', source: { reference: 'default', sourceUnit: 'mm',
        configPath: ['config', 'Physics', 'Track', 'trackWidth'] },
        rows: [{ key: '1', layerId: 1, minMil: 5, defaultMil: 10, maxMil: 100 }] },
      via: { state: 'resolved', outerDiameterMil: 24, holeDiameterMil: 12, outerMinMil: 20, holeMaxMil: 50 },
      spacing: { state: 'resolved', source: { ruleKey: 'safeClearance' } },
      differentialPairs: { state: 'resolved', items: [{ name: 'D', positiveNet: 'SIG', negativeNet: 'SIG_N' }] },
      applicability: { scope: 'nominal-configuration', netPairOverrides: 'not-evaluated' } });
    const [table] = result.spacing.tables;
    expect(table.tableKey).toBe('1');
    expect(table.trackClearances.map(item => [item.other, item.clearanceMil])).toEqual([
      ['Track', 6], ['SMD Pad', 8], ['TH Pad', 10], ['Via', 0], ['Board Outline', 20] ]);
    expect(table.trackClearances[4].cells).toEqual([{ row: 4, column: 0, clearanceMil: 20 }]);
  });

  it('uses exact class references and exposes separate member references without silently inheriting them', async () => {
    const config = currentConfig();
    Object.assign(config.config.Physics.Track, { custom: { ...width('mil', 8), isSetDefault: false } });
    const rules = [{ type: 'netClass', name: 'IC', ...baseReferences, Track: 'custom', 'Safe Spacing': null, sub: [member] }];
    const result = await setup(rules, config).inspect();
    expect(result.assignments).toMatchObject([{ scope: 'netClass', name: 'IC', references: { Track: 'custom' },
      memberReferences: baseReferences, differences: ['Track', 'Safe Spacing'] }]);
    expect(result.track).toMatchObject({ source: { reference: 'custom', ruleKey: 'custom', sourceUnit: 'mil' }, rows: [{ defaultMil: 8 }] });
    expect(result.spacing).toMatchObject({ state: 'unknown', reason: 'unset-reference', tables: [] });
  });

  it('does not infer an assignment for a known net, a dangling rule or competing rule rows', async () => {
    const config = currentConfig();
    for (const [rules, reason] of [[[], 'missing-assignment'], [[{ ...member, name: 'sig' }], 'missing-assignment'],
      [[member, member], 'ambiguous-assignment'], [[{ ...member, Track: 'TrackWidth' }], 'missing-rule'],
      [[{ ...member, Track: null }], 'unset-reference']] as const) {
      expect((await setup(rules, config).inspect()).track).toMatchObject({ state: 'unknown', reason, rows: [] });
    }
    Object.assign(config.config.Physics.Track, { secondDefault: width() });
    expect((await setup([member], config).inspect()).track).toMatchObject({ state: 'unknown', reason: 'ambiguous-default' });
  });

  it('reports missing units, invalid numbers, unknown source layer keys and unrecognized differential pair shapes', async () => {
    const config = currentConfig();
    config.config.Physics.Track.trackWidth = width('inch');
    config.config.Physics['Via Size'].viaSize.form.viaOuterdiameterDefault = Infinity;
    let result = await setup([member], config, { odd: null }).inspect();
    expect(result.track).toMatchObject({ state: 'unknown', reason: 'unknown-unit', rows: [] });
    expect(result.via).toMatchObject({ state: 'partial', outerDiameterMil: null, holeDiameterMil: 12 });
    expect(result.differentialPairs).toMatchObject({ state: 'unknown', items: [] });
    config.config.Physics.Track.trackWidth = width('mm', '0.254');
    Object.assign(config.config.Physics.Track.trackWidth.form.data, { default: { minValue: 0, defaultValue: NaN, maxValue: -1 } });
    result = await setup([member], config).inspect();
    expect(result.track).toMatchObject({ state: 'partial', rows: [
      { layerId: 1, minMil: 5, defaultMil: null }, { key: 'default', layerId: null, minMil: null, defaultMil: null, maxMil: null }
    ] });
    expect((await setup([member], null, null).inspect()).track.reason).toBe('missing-category');
  });

  it('retains conflicting orientations and does not invent a clearance for a missing column', async () => {
    const config = currentConfig();
    const spacing = config.config.Spacing['Safe Spacing'].safeClearance;
    spacing.tables['1'].content[0].push(.1);
    spacing.tables['1'].content[4] = [];
    const { spacing: result } = await setup([member], config).inspect();
    expect(result.state).toBe('partial');
    expect(result.tables[0].trackClearances[1]).toMatchObject({ other: 'SMD Pad', clearanceMil: null,
      cells: [{ row: 0, column: 1 }, { row: 1, column: 0 }] });
    expect(result.tables[0].trackClearances[4]).toEqual({ other: 'Board Outline', clearanceMil: null, cells: [] });
  });

  it('binds native lookups to the intended active board and exact net', async () => {
    const { api, current, doc, getRules } = setup();
    await expect(inspectNetRules(api, '', 'SIG')).rejects.toMatchObject({ code: 'INVALID_INPUT' });
    await expect(inspectNetRules(api, 'other', 'SIG')).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
    expect(getRules).not.toHaveBeenCalled();
    await expect(inspectNetRules(api, 'pcb', 'sig')).rejects.toMatchObject({ code: 'UNKNOWN_NET' });
    current.mockResolvedValueOnce(doc).mockResolvedValueOnce({ ...doc, tabId: 'switch' });
    await expect(inspectNetRules(api, 'pcb', 'SIG')).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
  });
});
