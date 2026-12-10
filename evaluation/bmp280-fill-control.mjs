import { createHash } from 'node:crypto';
import { newlyIntroduced, focus } from '../extension/scripts/routing-benchmark.mjs';

const stable = object => JSON.stringify(object, (_, value) => value && typeof value === 'object' && !Array.isArray(value)
  ? Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]])) : value);
const sha = object => createHash('sha256').update(stable(object)).digest('hex');
const guard = "if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==__CLI__.args.id) throw Error('control PCB mismatch');\n";

export function recordDiff(before, after, allowed) {
  const categories = {added:{}, removed:{}, changed:{}};
  const allowedRecords = [];
  for (const key of new Set([...before.keys(), ...after.keys()])) {
    const a = before.get(key), b = after.get(key);
    if (stable(a) === stable(b)) continue;
    const {id, type} = JSON.parse(key);
    if (allowed && !before.has(key) && type === 'LINE' && id === allowed.id && b.netName === 'CS' && b.layerId === 2 &&
        b.locked === false && Number.isFinite(b.width) && Math.abs(b.width - allowed.widthMil) < 1e-8 &&
        stable([[b.startX,b.startY],[b.endX,b.endY]].sort()) ===
        stable([[allowed.a.x,allowed.a.y],[allowed.b.x,allowed.b.y]].sort())) {
      allowedRecords.push({id, type, data:b});
      continue;
    }
    const category = !a ? categories.added : !b ? categories.removed : categories.changed;
    (category[type] ??= []).push(id);
  }
  return {outsideTargetLine:categories, allowedRecords};
}

function fillMultiset(region) {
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

async function inventory(native, id) {
  const data = await native(guard + `
    const calculation=await eda.pcb_Document.getCalculatingRatlineStatus();
    if(calculation !== 'active') throw Error('ratsnest unavailable');
    let cursor; const seen=new Set(), rats=[];
    for (;;) {
      const p=await eda.pcb_Document.getRatlines({limit:100,cursor});
      rats.push(...p.items);
      if(p.hasMore === false) break;
      if(!p.nextCursor||seen.has(p.nextCursor)||seen.size>100)throw Error('incomplete ratline pages');
      seen.add(p.nextCursor);cursor=p.nextCursor;
    }
    const ids=new Set(rats.map(r=>r.primitiveId));
    if(ids.size!==rats.length) throw Error('duplicate ratline ID');
    const byNet={};for(const rat of rats)byNet[rat.net]=(byNet[rat.net]||0)+1;
    const readRegion = r => ({id:r.getState_PrimitiveId(), parent:r.getState_PourPrimitiveId(), layer:r.getState_Layer(),
      fills:r.getState_PourFills().map(f=>({id:f.id,fill:f.fill,width:f.lineWidth,paths:f.path?.getSourceStrictComplex?.()??null}))});
    const pours=[];
    for(const p of await eda.pcb_PrimitivePour.getAll()){
      const linked=await p.getCopperRegion();
      pours.push({id:p.getState_PrimitiveId(),net:p.getState_Net(),layer:p.getState_Layer(),
        linked:linked?readRegion(linked):null});
    }
    const [rules, pairs, nets] = await Promise.all([eda.pcb_Drc.getCurrentRuleConfiguration(),
      eda.pcb_Drc.getNetByNetRules(), eda.pcb_Drc.getNetRules()]);
    return {boardId:__CLI__.args.id,allRatlines:rats.length,byNet,pours,rules:{rules,pairs,nets},
      pouredInventory:(await eda.pcb_PrimitivePoured.getAll()).map(readRegion)};`, {id});
  data.ruleSha256 = sha(data.rules);
  delete data.rules;
  auditFillInventory(data.pours, data.pouredInventory);
  data.fillInventoryCheck = 'matched-bidirectional-identity-and-fill-path-multisets';
  data.pouredInventory = data.pouredInventory.map(r => ({id:r.id, parent:r.parent, layer:r.layer, fills:r.fills.length,
    fillMultisetSha256:sha(fillMultiset(r))}));
  for (const p of data.pours) if (p.linked) {
    p.linked.matchesInventory = true;
    p.linked.fillMultisetSha256 = sha(fillMultiset(p.linked));
    // The earlier geometry-only hash omits transient SDK subregion IDs.
    p.linked.geometrySha256 = sha(p.linked.fills.map(({fill,width,paths})=>({fill,width,paths})));
    p.linked.fills = p.linked.fills.map(f=>({id:f.id,fill:f.fill,width:f.width,pathCount:f.paths.length,pathsSha256:sha(f.paths)}));
  }
  return data;
}

export async function stage(native, id, observation) {
  return {...await inventory(native,id), targetRatlines:observation.rats, drc:observation.drc.map(JSON.parse),
    normalizedRecordCount:observation.records.size, normalizedRecordSha256:sha([...observation.records].sort())};
}

export async function runControl({native, id, observe, before, arm}) {
  if (!['original','masked'].includes(arm)) throw Error('unexpected control arm');
  const observed = {before:await stage(native,id,before)};
  let allowed;
  if (arm === 'masked') {
    allowed = await native(guard + `
      const rats = await eda.pcb_Document.getRatlines({net:'CS',limit:100});
      if (rats.hasMore || rats.items.length!==1) throw Error('expected one actual CS ratline');
      const rat=rats.items[0], anchors=await eda.pcb_PrimitiveLine.get([rat.startId,rat.endId]);
      if(anchors.length!==2 || rat.startId===rat.endId) throw Error('missing distinct anchors');
      const widths=[];
      for(const [id,point] of [[rat.startId,rat.start],[rat.endId,rat.end]]) {
        const l=anchors.find(a=>a.getState_PrimitiveId()===id);
        const matches=(x,y)=>Math.hypot(point.x-x,point.y-y)<1e-8;
        if(!l || l.getState_Net()!=='CS' || l.getState_Layer()!==2 ||
           !(matches(l.getState_StartX(),l.getState_StartY())||matches(l.getState_EndX(),l.getState_EndY()))) throw Error('invalid anchor');
        widths.push(l.getState_LineWidth());
      }
      if(widths[0]!==widths[1]||!Number.isFinite(widths[0])||widths[0]<=0) throw Error('ambiguous width');
      const a=rat.start,b=rat.end;
      const created=await eda.pcb_PrimitiveLine.create('CS',2,a.x,a.y,b.x,b.y,widths[0],false);
      if(!created) throw Error('native CS line not created');
      return {id:created.getState_PrimitiveId(),a,b,anchorIds:[rat.startId,rat.endId],widthMil:widths[0]};`, {id});
    const read = await observe(id);
    observed.afterCsLine={...await stage(native,id,read), ...recordDiff(before.records,read.records,allowed)};
  } else if (before.rats !== 0) throw Error('original control already has a CS ratline');
  const rebuilt = await native(guard + `const results=await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
    return results.map(p=>({id:p.getState_PrimitiveId(),parent:p.getState_PourPrimitiveId(),
      layer:p.getState_Layer(),fills:p.getState_PourFills().length}));`, {id});
  const after = await observe(id);
  observed.rebuilt = {...await stage(native,id,after),...recordDiff(before.records,after.records,allowed)};
  if(!await native(guard+'return await eda.pcb_Document.save();',{id}))throw Error('control save failed');
  await focus(native,id,true);
  const final = await observe(id);
  observed.reopened = {...await stage(native,id,final),...recordDiff(before.records,final.records,allowed),
    introducedDrc:newlyIntroduced(before.drc,final.drc).map(JSON.parse),
    resolvedDrc:newlyIntroduced(final.drc,before.drc).map(JSON.parse)};
  return {status:'diagnostic',arm,created:allowed,rebuilt,saved:true,observed};
}
