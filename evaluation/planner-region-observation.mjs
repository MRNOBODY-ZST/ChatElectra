// Record the actual bridge calls made by the shipping planner in the disposable
// evaluator, including cursor continuations and the layer/net rule provenance.
// This diagnostic only calls planSelectedNet. It never invokes a write method.
import { planSelectedNet } from '../extension/scripts/plan-selected-net.mjs';

export async function observeRegionPlan(input, native, records) {
  const calls = [];
  const invoke = async (code, args) => {
    const response = await input.invoke(code, args);
    const method = /^return await external\.chatElectra\.(\w+)\(__CLI__\.args\);$/.exec(code)?.[1];
    if (['bridgeInfo', 'inspectRegion', 'inspectNetRules', 'diagnoseConnection'].includes(method)) {
      calls.push({ method, args, response });
    }
    return response;
  };
  const plan = await planSelectedNet({ ...input, invoke });
  const ids = plan.objectIds ?? (plan.objectId ? [plan.objectId] : []);
  const items = calls.filter(c => c.method === 'inspectRegion').flatMap(c => c.response.items);
  const nativeRecords = [];
  for (const [header, data] of records) {
    const key = JSON.parse(header);
    if (ids.includes(key.id)) nativeRecords.push({ header: key, data });
  }
  const primitives = await native(`const {boardId, items} = __CLI__.args;
    if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('wrong PCB');
    const apis = {Pour: eda.pcb_PrimitivePour, Region: eda.pcb_PrimitiveRegion, Fill: eda.pcb_PrimitiveFill, Polyline:eda.pcb_PrimitivePolyline};
    const layers=(await eda.pcb_Layer.getAllLayers()).map(l=>({id:l.id,name:l.name,type:l.type,layerStatus:l.layerStatus}));
    const [allPoured, regions, rules, pairRules] = await Promise.all([eda.pcb_PrimitivePoured.getAll(),
      eda.pcb_PrimitiveRegion.getAll(), eda.pcb_Drc.getCurrentRuleConfiguration(), eda.pcb_Drc.getNetByNetRules()]);
    const pourSpacing = Object.entries(rules.config.Spacing['Safe Spacing']).map(([key, value]) => {
      const row = value.row?.indexOf('Copper/Plane Zone'), col = value.column?.indexOf('Track');
      return {key, unit:value.unit, row, col, entries:Object.entries(value.tables ?? {}).map(([table, cell]) =>
        ({table, status:cell.status, value:row >= 0 && col >= 0 ? cell.content?.[row]?.[col] ?? null : null}))};
    });
    const observed = [];
    for (const {id, type} of items) {
      const row = {id, type};
      const object = apis[type] ? await apis[type].get(id) : null;
      if (object) {
        if (object.getState_PrimitiveId() !== id) throw Error('mismatched primitive');
        Object.assign(row, {layer:object.getState_Layer(), net:object.getState_Net?.(), widthMil:object.getState_LineWidth(),
          path: type === 'Polyline' ? object.getState_Polygon()?.getSource?.() ?? null : object.getState_ComplexPolygon()?.getSource?.() ?? null });
        if (type === 'Pour') {
          const region = await object.getCopperRegion();
          Object.assign(row, {priority:object.getState_PourPriority(), fillMethod:object.getState_PourFillMethod(),
            preserveSilos:object.getState_PreserveSilos(), linkedRegion:region ? {
              id:region.getState_PrimitiveId(), parent:region.getState_PourPrimitiveId(), layer:region.getState_Layer(),
              fills:region.getState_PourFills().map(f => ({id:f.id, fill:f.fill, widthMil:f.lineWidth,
                paths:f.path?.getSourceStrictComplex?.() ?? null}))
            } : null});
        }
        if (type === 'Region') Object.assign(row, {name:object.getState_RegionName(), rules:object.getState_RuleType()});
        if (type === 'Fill') row.fillMode = object.getState_FillMode();
      }
      observed.push(row);
    }
    if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== boardId) throw Error('wrong PCB after geometry readback');
    return {observed,layers, pourSpacing, pairRules, regions:regions.map(r => ({id:r.getState_PrimitiveId(),
      layer:r.getState_Layer(), types:r.getState_RuleType()})), allPoured:allPoured.map(p => ({id:p.getState_PrimitiveId(),
      parent:p.getState_PourPrimitiveId(), layer:p.getState_Layer(), fillCount:p.getState_PourFills().length}))};`,
    { boardId: input.boardId, items: ids.map(id => {
      const item = items.find(row => row.id === id);
      if (!item) throw Error('planner primitive absent from the recorded region pages: ' + id);
      return {id, type:item.type};
    }) });
  return {kind:'read-only-planner-region-observation', net:input.net, layer:input.layer, unit:'mil',
    bounds:input.bounds, plan, calls, nativeRecords, primitives };
}
