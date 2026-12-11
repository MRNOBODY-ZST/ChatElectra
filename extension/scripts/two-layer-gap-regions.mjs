// Runs inside the official editor invoke. Classify regional rules separately
// from footprint graphics and from the outline verified in the source revision.
export async function checkTwoLayerGapRegions({boardId,projectId,outlineIds,rat,anchorWidth}) {
  const focus = async () => {
    const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if (!doc?.tabId || doc.documentType !== 3 || doc.uuid !== boardId || doc.parentProjectUuid !== projectId)
      throw Error('[BOARD_CHANGED] unexpected PCB for region rules');
    return doc.tabId;
  };
  const tab = await focus();
  let actual, page;
  try {
    [actual,page] = await Promise.all([eda.pcb_PrimitiveRegion.getAll(),
      eda.pcb_Primitive.findPrimitives({types:['Region'],limit:1000})]);
  } catch { return null; }
  if (await focus() !== tab) throw Error('[BOARD_CHANGED] region tab changed');
  if (!Array.isArray(actual) || !Array.isArray(page?.items) || page.hasMore !== false ||
      page.items.length !== page.total) return null;
  const primitives = new Map(actual.map(r => [r.getState_PrimitiveId(),r]));
  if (primitives.size !== actual.length) return null;
  const ids = new Set(), assessed = [];
  for (const item of page.items) {
    const {primitiveId:id,layerId:layer,bbox} = item;
    if (!id || ids.has(id) || item.type !== 'Region' || !bbox ||
        ![bbox.top,bbox.bottom,bbox.left,bbox.right].every(Number.isFinite) || bbox.left > bbox.right || bbox.bottom > bbox.top) return null;
    ids.add(id);
    const dx = Math.max(0, bbox.left-Math.max(rat.start.x,rat.end.x)-anchorWidth/2, Math.min(rat.start.x,rat.end.x)-anchorWidth/2-bbox.right);
    const dy = Math.max(0, bbox.bottom-Math.max(rat.start.y,rat.end.y)-anchorWidth/2, Math.min(rat.start.y,rat.end.y)-anchorWidth/2-bbox.top);
    const gap = Math.hypot(dx,dy);
    const rule = primitives.get(id);
    if (!rule) {
      // A board outline also appears as Region. An unrelated component graphic
      // can be excluded geometrically; don't assume a layer ID is decorative.
      if (!(layer === 11 && outlineIds.includes(id)) && !(item.componentId && gap > 0)) return null;
      continue;
    }
    const types = rule.getState_RuleType();
    if (rule.getState_Layer() !== layer || ![1,2].includes(layer) || !Array.isArray(types) || !types.length ||
        !types.every(t => t===5 || t===7) || new Set(types).size !== types.length) return null;
    if (layer === 2 && types.includes(5) && gap <= 0) return null;
    assessed.push({id,layer,types,gapLowerBoundMil:Math.floor(gap*1000)/1000});
  }
  if (assessed.length !== primitives.size) return null;
  return {boardId,projectId,checkedRegionSummaries:ids.size,regions:assessed};
}
