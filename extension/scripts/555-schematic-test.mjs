import { mkdtemp, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { tmpdir } from 'node:os';
import { createFixtureProject } from './fixture-project.mjs';
import { focus, withFixtureSession } from './routing-benchmark.mjs';
import { draw555Schematic } from './555-schematic.mjs';
const design=JSON.parse(await readFile(new URL('../../tests/cases/555-breather/board.json',import.meta.url),'utf8'));
const dir=await mkdtemp(path.join(tmpdir(),'ce555-sch-'));
console.log(dir);
const project=await createFixtureProject(dir,[],design.outline);
const meta=JSON.parse(await readFile(project.projectPath,'utf8'));
const sheetId=Object.keys(meta.profile.sheets)[0];
await withFixtureSession(project,'lceda-pro','555-schematic-check',async({native})=>{
  await focus(native,sheetId);
  try {
    const result=await draw555Schematic(native,sheetId,design.parts);
    console.log(JSON.stringify({symbols:result.sch.length,erc:result.schDrc}));
    await writeFile(path.join(dir,'schematic-readback.json'),JSON.stringify(result,null,2));
  } finally {
    const image=await native(`const tab=(await eda.dmt_SelectControl.getCurrentDocumentInfo()).tabId;
    await eda.dmt_EditorControl.zoomToRegion(70,965,1450,65,tab);
    const data=await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tab);
    const read=new FileReader();return await new Promise(ok=>{read.onload=()=>ok(read.result.split(',')[1]);read.readAsDataURL(data);});`);
    await writeFile(path.join(dir,'schematic.png'),Buffer.from(image,'base64'));
    const netlist = await native("return JSON.parse(await eda.sch_Netlist.getNetlist('JLCEDA'));");
    await writeFile(path.join(dir,'netlist.json'),JSON.stringify(netlist,null,2));
    const erc=await native('return await eda.sch_Drc.check(true,false,true);');
    await writeFile(path.join(dir,'erc.json'),JSON.stringify(erc,null,2));
  }
});
