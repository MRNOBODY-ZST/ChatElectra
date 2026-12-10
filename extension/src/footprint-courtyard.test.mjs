import {it,expect,vi} from 'vitest';
import {readFileSync} from 'node:fs';
import {readCourtyardGraphics} from '../scripts/footprint-courtyard.mjs';
const saved=JSON.parse(readFileSync(new URL('../../evaluation/rule-regression/tinyfpga-imported-layer/tinyfpga-bx-R1-deterministic-1.json',import.meta.url)));
const diagnostic=saved.diagnostic;
const layers=diagnostic.primitives.layers;
const item=diagnostic.calls.find(c=>c.method==='inspectRegion').response.items.find(p=>p.id==='ie20ie35');
const board={boardId:saved.sourceBoardId,projectId:'project',copperLayers:layers.filter(l=>['SIGNAL','PLANE'].includes(l.type)&&l.layerStatus)};
const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
function host(table=layers) {
  const eda={dmt_SelectControl:{getCurrentDocumentInfo:async()=>({uuid:board.boardId,documentType:3,tabId:'tab',parentProjectUuid:board.projectId})},
    pcb_Layer:{getAllLayers:async()=>table}};
  return vi.fn((code,args)=>new AsyncFunction('eda','__CLI__',code)(eda,{args}));
}
it('classifies the registered J5 footprint child using its read-back layer metadata',async()=>{
  expect(await readCourtyardGraphics(host(),board,[item])).toEqual([{id:'ie20ie35',componentId:'ie20',designator:'J5',layer:75,layerName:'B.CrtYd'}]);
});
it.each([{type:'Region'},{net:'GND'},{componentId:undefined},{layer:1},{type:'Fill'}])('keeps independent copper and constraints %j',async change=>{
  const invoke=host();
  expect(await readCourtyardGraphics(invoke,board,[{...item,...change}])).toEqual([]);
  expect(invoke).not.toHaveBeenCalled();
});
it.each([{name:'Margin'},{type:'SIGNAL'},{layerStatus:0}])('rejects custom-layer ID alone %j',async change=>{
  const table=layers.map(l=>l.id===75?{...l,...change}:l);
  expect(await readCourtyardGraphics(host(table),board,[item])).toEqual([]);
});
