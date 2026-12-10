// The calibrated representation is specific to this LCEDA build and ordinary
// two-layer EAGLE imports. The evaluation adapter is its only caller.
export function projectBottomTrackRow({ source, net, layer, host, layers, regions, assignments, tracks }) {
  if (!source.outerLayersOnly || !source.targetUsesDefaultClass || host !== '4.1.128' || layer !== 2 || regions.length) return;
  const active = layers.filter(l => l.layerStatus === 1 && ['SIGNAL','PLANE'].includes(l.type));
  if (active.length !== 2 || ![1,2].every(id => active.some(l => l.id === id && l.type === 'SIGNAL'))) return;
  const matches = assignments.filter(r => r.name === net && r.type === 'net' ||
    r.type === 'netClass' && r.sub?.some(member => member.name === net));
  if (matches.length !== 1 || matches[0].type !== 'net' || matches[0].Track !== 'default') return;
  const defaults = Object.entries(tracks).filter(([, rule]) => rule.isSetDefault === true);
  if (defaults.length !== 1) return;
  const [key, rule] = defaults[0];
  const data = rule.form?.data;
  if (rule.unit !== 'mm' || rule.form?.status !== 1 || !data || Object.keys(data).join() !== '1') return;
  const row = data['1'];
  const fields = ['minValue','defaultValue','maxValue'];
  if (Object.keys(row).length !== fields.length || !fields.every(k => Number.isFinite(row[k]) && row[k] > 0)) return;
  const cls = source.classes.default;
  if (!cls || cls.remainingTargetWidthsMm.length !== 1 || !Number.isFinite(source.minWidthMm) || source.minWidthMm <= 0) return;
  const minimum = Math.max(source.minWidthMm, cls.classWidthMm);
  if (!Number.isFinite(minimum) || Math.abs(row.minValue - minimum) > 1e-8 ||
      Math.abs(row.defaultValue - cls.remainingTargetWidthsMm[0]) > 1e-8 ||
      row.defaultValue < row.minValue - 1e-8 || row.defaultValue > row.maxValue + 1e-8) return;
  return { key, layer, row: { ...row }, sourceMinimumMm: minimum, sourceNominalMm: cls.remainingTargetWidthsMm[0],
    maximumBasis: 'existing-native-global-row', host, activeLayers: [1,2], target: net,
    assignment: 'direct-net-to-default', regionCount: regions.length, nativeFormStatus: rule.form.status };
}
