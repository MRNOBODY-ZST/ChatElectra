import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { readGapCopper } from '../../evaluation/capture-gap-pour.mjs';
import { bottomCopperInventory } from '../../evaluation/bmp280-export-copper.mjs';
import { auditFillInventory, copperInventorySha256, fillMultiset, stable } from '../../evaluation/copper-inventory.mjs';

const layerNames = new Map([[48,'Component Shape Layer'],[49,'Component Marking Layer'],[50,'Pin Soldering Layer']]);
const childTypes = new Map([[48,'Polyline'],[49,'Fill'],[50,'Fill']]);
const text = value => typeof value === 'string' && value.length > 0;

function footprintGraphic(item) {
  return childTypes.has(item.layer) && childTypes.get(item.layer) === item.type && item.net === '' &&
    text(item.componentId) && text(item.designator) && item.id !== item.componentId;
}

// Classify only objects in the direct corridor. Any other unmodeled copper, hole or rule region
// stays with the original planner. No projected distance is used for a detour or another layer.
export async function reviewBottomGap(invoke, input, board, rat, widthMil, clearanceMil, rows, unresolved) {
  const objects = unresolved.objects;
  if (unresolved.objectCount !== objects.length || !objects.some(p => p.layer === 2 && ['Pour','Poured'].includes(p.type)) ||
      !objects.every(p => (p.layer === 2 && ['Pour','Poured'].includes(p.type)) || footprintGraphic(p))) return;
  const roles = await invoke(`
    const {boardId,projectId}=__CLI__.args;
    const check = async () => {
      const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
      if (doc?.uuid!==boardId || doc.parentProjectUuid!==projectId || doc.documentType!==3) throw Error('[BOARD_CHANGED]');
    };
    await check();
    const layers=(await eda.pcb_Layer.getAllLayers()).filter(l=>[48,49,50].includes(l.id))
      .map(({id,name,type,layerStatus})=>({id,name,type,layerStatus}));
    const nets=[...new Set((await eda.pcb_PrimitivePour.getAll()).filter(p=>p.getState_Layer()===2).map(p=>p.getState_Net()))].sort();
    const regions=await eda.pcb_PrimitiveRegion.getAll();
    await check();
    return {layers,nets,regionCount:Array.isArray(regions)?regions.length:null};`,
    {boardId:board.boardId,projectId:board.projectId});
  const graphics = objects.filter(footprintGraphic);
  if (!Array.isArray(roles?.layers) || roles.regionCount !== 0 ||
      !graphics.every(item => {
        const matches = roles.layers.filter(l => l.id === item.layer);
        return matches.length === 1 && matches[0].name === layerNames.get(item.layer) && matches[0].type === 'OTHER' &&
          matches[0].layerStatus === 1 && !board.copperLayers.some(l=>l.id===item.layer);
      })) return;
  if (!Array.isArray(roles.nets) || !roles.nets.length || !roles.nets.every(n=>text(n) && n!==input.net)) return;
  const [pourNet,...additionalPourNets] = roles.nets;
  const capture = await readGapCopper(invoke, {session:input.session, boardId:board.boardId, net:input.net,
    startId:rat.startId, endId:rat.endId, pourNet, additionalPourNets});
  const gap = capture.gap;
  if (capture.projectId!==board.projectId || capture.ratlineId!==rat.primitiveId || gap.widthMil!==widthMil ||
      gap.start[0]!==rat.start.x || gap.start[1]!==rat.start.y || gap.end[0]!==rat.end.x || gap.end[1]!==rat.end.y) {
    throw Error('source ratline, project or anchor width differs from the planning window');
  }
  const seen = new Set();
  const pours = objects.filter(p=>p.layer===2);
  for (const p of pours) {
    const owners = capture.frames.filter(f=>f.net===p.net && f.layer===p.layer && (p.type==='Pour'
      ? f.id===p.id && f.linked?.parent===p.id : f.linked?.fills.some(child=>child.id===p.id)));
    if (owners.length!==1 || seen.has(p.id)) throw Error('unmatched or ambiguous pour object in corridor: '+p.id);
    seen.add(p.id);
  }
  const program = fileURLToPath(new URL('../../companion/plan_gap_pour.py',import.meta.url));
  const pads = rows.filter(row=>row.layer===2 && ['Pad','ComponentPad'].includes(row.type) &&
    row.detail?.kind==='pad' && row.detail.shape?.[0]==='RECT' && row.detail.hole===null);
  const measured = spawnSync(process.env.CHATELECTRA_PYTHON || 'python', ['-X','utf8',program], {
    input:JSON.stringify({capture,pads,clearanceMil}),encoding:'utf8',timeout:60_000,maxBuffer:8*1024*1024,windowsHide:true});
  if (measured.error || measured.status!==0) throw Error('local pour measurement unavailable: '+
    (measured.error?.message || measured.stderr?.trim().split('\n').at(-1) || measured.status));
  const result = JSON.parse(measured.stdout);
  const nominal = result.nominalRuleReview;
  if (result.status!=='bounded' || nominal?.status!=='meets-nominal-matrix') {
    throw Error(result.reason || nominal?.reason || nominal?.status || 'incomplete bottom pour measurement');
  }
  const clearance = result.nativeCandidateClearance;
  return {captureId:result.captureId, projectId:board.projectId, tabId:result.tabId, gap, ratlineId:result.ratlineId,
    ruleSha256:nominal.ruleSha256, fillInventorySha256:result.fillInventorySha256, designSha256:result.designSha256,
    plotContentsSha256:result.plotContentsSha256, pourNets:result.pourNets,
    lowerNm:clearance.lowerNm, upperNm:clearance.upperNm, thresholdNm:nominal.thresholdNm,
    registeredPads:result.registeredPads.sort((a,b)=>a.id.localeCompare(b.id)), coveredPourIds:[...seen].sort(), footprintGraphics:graphics.map(({id,type,layer,componentId,designator})=>
      ({id,type,layer,componentId,designator,name:layerNames.get(layer)})).sort((a,b)=>a.id.localeCompare(b.id))};
}

export function projectedCopperBaseline(proof) {
  // Capture directory names and text line numbers can change between identical plots.
  // The plot signatures retain effective apertures, every drawn command and their order.
  const {captureId, registeredPads, ...geometry} = proof;
  return {...geometry, registeredPads:registeredPads.map(({flashLine, ...pad}) => pad)};
}

// The derived fill geometry can change independently of the stored PCB records. Recheck both
// inventories and the live ratline on the bound tab in the same host call as copying.
export const guardBottomGap = `
    const proof=__CLI__.args.pourGuard;
    const checkTab=async()=>{
      const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
      if (doc?.documentType!==3 || doc.uuid!==__CLI__.args.boardId || doc.tabId!==proof.tabId || doc.parentProjectUuid!==proof.projectId)
        throw Error('[STALE_BASELINE] 铺铜测量的活动图页已变化。');
    };
    await checkTab();
    const stable=(${stable.toString()});
    const sha=object=>sha256(stable(object));
    const fillMultiset=(${fillMultiset.toString()});
    const {frames,global}=await (${bottomCopperInventory.toString()})();
    (${auditFillInventory.toString()})(frames,global);
    if ((${copperInventorySha256.toString()})(frames,proof.gap)!==proof.fillInventorySha256)
      throw Error('[STALE_BASELINE] 当前底层实际填充已变化。');
    const target=await external.chatElectra.inspectNet({boardId:__CLI__.args.boardId,net:proof.gap.net,limit:1});
    const rat=target.ratlines?.items?.[0];
    const tipMatches=(id,point)=>['start','end'].some(k=>rat?.[k+'Id']===id && rat[k]?.x===point[0] && rat[k]?.y===point[1]);
    if (target.boardId!==__CLI__.args.boardId || target.net!==proof.gap.net || target.ratlineCalculation!=='active' ||
        target.ratlines?.hasMore!==false || target.ratlines.items.length!==1 || rat?.primitiveId!==proof.ratlineId ||
        !tipMatches(proof.gap.startId,proof.gap.start) || !tipMatches(proof.gap.endId,proof.gap.end))
      throw Error('[STALE_BASELINE] 待补飞线已变化。');
    await checkTab();
`;
