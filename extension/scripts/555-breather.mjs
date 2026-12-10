// Build only a new self-authored folder project. No user editor session is selected.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { parseArgs } from 'node:util';
import JSZip from 'jszip';
import { createFixtureProject } from './fixture-project.mjs';
import { captureEvidence, focus, withFixtureSession } from './routing-benchmark.mjs';
import { draw555Schematic } from './555-schematic.mjs';
import { design, placeComponents, routeBoard } from './555-board.mjs';
import { netlistSignature } from './eco-4l-link.mjs';

export async function captureSchematic(native, sheetId, region, output) {
  const data = await native(`const {sheetId,region}=__CLI__.args;
    const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if(doc?.uuid!==sheetId)throw Error('wrong schematic');
    if(!await eda.dmt_EditorControl.zoomToRegion(region.left,region.top,region.right,region.bottom,doc.tabId))throw Error('zoom');
    const blob=await eda.dmt_EditorControl.getCurrentRenderedAreaImage(doc.tabId);
    if(blob?.type!=='image/png')throw Error('schematic image unavailable');
    return await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=reject;reader.readAsDataURL(blob);});`,{sheetId,region});
  const bytes=Buffer.from(data,'base64');
  assert.equal(bytes.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
  await writeFile(output,bytes,{flag:'wx'});
}

async function archiveProject(dir, manifest) {
  const zip = new JSZip();
  async function add(relative) {
    const full=path.join(dir,relative);
    for (const entry of await readdir(full,{withFileTypes:true})) {
      const name=path.posix.join(relative,entry.name);
      if(entry.isDirectory()) await add(name);
      else if(entry.isFile()) zip.file(name,await readFile(path.join(dir,name)));
    }
  }
  zip.file(manifest,await readFile(path.join(dir,manifest)));
  for (const pathPart of ['pcb','sch']) await add(pathPart);
  const bytes=await zip.generateAsync({type:'nodebuffer',compression:'DEFLATE',compressionOptions:{level:9}});
  await writeFile(path.join(dir,'555-project.zip'),bytes,{flag:'wx'});
  return {file:'555-project.zip',bytes:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex'),
    entries:Object.keys(zip.files).filter(k=>!zip.files[k].dir)};
}

const {values}=parseArgs({options:{export:{type:'string'},help:{type:'boolean',short:'h'}}});
if (values.help || !values.export) {
  console.log('node extension/scripts/555-breather.mjs --export NEW_DIRECTORY');
  if (!values.help) process.exitCode=1;
} else {
  const dir=path.resolve(values.export);
  await mkdir(dir);
  const project=await createFixtureProject(dir,[],design.outline);
  const {profile}=JSON.parse(await readFile(project.projectPath,'utf8'));
  const [sheetId]=Object.keys(profile.sheets), [schematicId]=Object.keys(profile.schematics);
  try {
    const proof=await withFixtureSession(project,'lceda-pro','chatelectra-555-prerequisite',async host=>{
      const {native,invoke,bridge}=host;
      await focus(native,sheetId);
      const {sch,schDrc,region}=await draw555Schematic(native,sheetId,design.parts);
      await captureSchematic(native,sheetId,region,path.join(dir,'schematic.png'));
      await focus(native,project.pcbId);
      assert.equal(await native('return await eda.pcb_Document.importChanges(__CLI__.args.schematicId,true);',{schematicId}),true);
      await native('return await ('+placeComponents.toString()+')(__CLI__.args);',{boardId:project.pcbId,parts:design.parts});
      await focus(native,project.pcbId,true);
      const pcbNetlist=await native(`const raw=await eda.pcb_Net.getNetlist('JLCEDA');
        const tables=(Array.isArray(raw)?raw:[raw]).map(s=>(`+netlistSignature.toString()+`)(JSON.parse(s)));
        if(!tables.length || tables.some(t=>JSON.stringify(t)!==JSON.stringify(tables[0])))throw Error('ambiguous source');
        return tables[0];`);
      assert.deepEqual(pcbNetlist,sch,'native designator/unique ID/MPN/footprint/pin transfer');
      const result=await routeBoard(host,project.pcbId);
      const preview=await captureEvidence(invoke,result.boardId,path.join(dir,'pcb.png'),
        {left:-50,bottom:-50,right:design.outline.widthMil+50,top:design.outline.heightMil+50});
      const final=await native(`const list=[];for(const c of await eda.pcb_PrimitiveComponent.getAll()) {
        const pins=await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
        list.push({ref:c.getState_Designator(),uid:c.getState_UniqueId(),pins:pins.map(p=>[p.getState_PadNumber(),p.getState_Net()])});
      }return list;`);
      for(const {ref,uid,pins} of sch){
        const c=final.find(p=>p.ref===ref);
        assert.equal(c?.uid,uid,ref);
        for(const [pin,net] of pins)assert.ok(c.pins.some(([number,n])=>number===pin && n===net),ref+'.'+pin);
      }
      return {case:design.id,bridge,officialSkill:design.officialCliSkill,sheetId,schematicId,schematicDrc:schDrc,
        nativeNetlistsEqual:true,parts:sch.length,schematic:numbered(sch),routed:result,preview};
    });
    const manifest=path.basename(project.projectPath);
    proof.archive=await archiveProject(dir,manifest);
    await writeFile(path.join(dir,'run.json'),JSON.stringify(proof,null,2)+'\n',{flag:'wx'});
    assert.deepEqual(proof.routed.ratlines,[],'555 has remaining ratlines; inspect run.json');
    assert.deepEqual(proof.routed.drc,[],'555 has DRC violations; inspect run.json');
    console.log(JSON.stringify({archive:proof.archive.file,project:manifest,boardId:proof.routed.boardId,parts:proof.parts,
      nets:proof.routed.nets.length,drc:proof.routed.drc.length}));
  } finally {
    await rm(path.join(dir,'invoke.js'),{force:true});
  }
}

function numbered(sch) {
  return {terminals:sch.reduce((n,x)=>n+x.pins.length,0),identities:sch};
}
