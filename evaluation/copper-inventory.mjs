import { createHash } from 'node:crypto';

export const stable = object => JSON.stringify(object, (_, value) => value && typeof value === 'object' && !Array.isArray(value)
  ? Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]])) : value);
export const sha = object => createHash('sha256').update(stable(object)).digest('hex');
export const normalizedRecordSha256 = records => sha([...records].sort());

export function fillMultiset(region) {
  if (!region.id || !region.parent || !Number.isInteger(region.layer) || !Array.isArray(region.fills)) {
    throw Error('Unattributed or incomplete Poured region: ' + region.id);
  }
  return region.fills.map(f => {
    if (typeof f.id !== 'string' || !f.id || typeof f.fill !== 'boolean' || !Number.isFinite(f.width) || f.width < 0 ||
        !Array.isArray(f.paths) || !f.paths.length || !f.paths.every(path => Array.isArray(path) && path.length &&
          path.every(token => typeof token === 'string' || Number.isFinite(token)))) throw Error('Incomplete Poured subregion: ' + region.id);
    // Preserve path vertices, winding, duplicate subpaths and fill membership.
    // Only sibling ordering is immaterial for this SDK inventory comparison.
    return stable([f.id, f.fill, f.width, f.paths.map(stable).sort()]);
  }).sort();
}

export function copperInventorySha256(frames, trace) {
  // Include board-local IDs and every ordered vertex. Reordering independent
  // frame/fill/subpath enumeration alone does not change the observation.
  return sha([trace, frames.map(f => stable([f.id, f.layer, f.net, f.linked ? [
    f.linked.id, f.linked.parent, f.linked.layer, fillMultiset(f.linked),
  ] : null])).sort()]);
}

export function auditFillInventory(frames, allRegions) {
  const key = r => stable([r.id, r.parent, r.layer]);
  const unmatched = new Map();
  for (const region of allRegions) {
    const k = key(region);
    if (unmatched.has(k)) throw Error('Duplicate global Poured identity: ' + k);
    unmatched.set(k, fillMultiset(region));
  }
  const seenFrames = new Set();
  for (const frame of frames) {
    if (!frame.id || seenFrames.has(frame.id)) throw Error('Missing or duplicate Pour frame ID: ' + frame.id);
    seenFrames.add(frame.id);
    const r = frame.linked;
    if (!r) continue;
    const k = key(r);
    if (r.parent !== frame.id || r.layer !== frame.layer || !unmatched.has(k)) throw Error('Unmatched linked Poured region: ' + k);
    const linked = fillMultiset(r), global = unmatched.get(k);
    if (linked.length !== global.length || linked.some((v, i) => v !== global[i])) throw Error('Poured fill multiset differs: ' + k);
    unmatched.delete(k);
  }
  if (unmatched.size) throw Error('Orphan global Poured region: ' + unmatched.keys().next().value);
}
