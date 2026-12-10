// KiCad imports preserve these exact footprint courtyard names on custom
// documentation layers. Never infer a layer's role from its numeric ID alone.
export async function readCourtyardGraphics(invoke, board, items) {
  const candidates = items.filter(p => p.type === 'Polyline' && p.net === '' &&
    typeof p.componentId === 'string' && p.componentId && typeof p.designator === 'string' && p.designator &&
    Number.isSafeInteger(p.layer) && p.layer >= 71 && p.layer <= 100 &&
    !board.copperLayers.some(layer => layer.id === p.layer));
  if (!candidates.length) return [];
  const layers = [...new Set(candidates.map(item => item.layer))];
  const result = await invoke(`const {boardId,projectId,layers}=__CLI__.args;
    const first=await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if(first?.uuid!==boardId || first.documentType!==3 || !first.tabId || first.parentProjectUuid!==projectId) throw Error('[BOARD_CHANGED] wrong PCB for courtyard metadata');
    const records=await eda.pcb_Layer.getAllLayers();
    const last=await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if(last?.uuid!==first.uuid || last.tabId!==first.tabId || last.parentProjectUuid!==first.parentProjectUuid) throw Error('[BOARD_CHANGED] PCB changed during layer read');
    return {boardId,projectId,layers:Array.isArray(records)?records.filter(l=>layers.includes(l.id)).map(l=>({id:l.id,name:l.name,type:l.type,layerStatus:l.layerStatus})):[]};`,
    {boardId:board.boardId,projectId:board.projectId,layers});
  if (!board.projectId || result?.boardId !== board.boardId || result.projectId !== board.projectId || !Array.isArray(result.layers)) return [];
  return candidates.flatMap(p => {
    const matching = result.layers.filter(l => l.id === p.layer);
    if (matching.length !== 1) return [];
    const layer = matching[0];
    if (layer.type !== 'CUSTOM' || !['F.CrtYd','B.CrtYd'].includes(layer.name) || ![1,2].includes(layer.layerStatus)) return [];
    return [{id:p.id,componentId:p.componentId,designator:p.designator,layer:layer.id,layerName:layer.name}];
  });
}
