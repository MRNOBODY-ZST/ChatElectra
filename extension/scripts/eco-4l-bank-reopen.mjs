import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { copyFile, cp, mkdir, readFile, readdir, writeFile, rm } from 'node:fs/promises';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { focus, withFixtureSession } from './routing-benchmark.mjs';
import { readInterface } from './eco-4l-board.mjs';
import { netlistSignature } from './eco-4l-link.mjs';
import { copperGraph, verifyMove } from './eco-4l-verify.mjs';
import { bank, contract, netNames } from './eco-4l-bank-design.mjs';
import { captureSnapshot } from '../../.agents/skills/review-route-copy/scripts/drc-snapshot.mjs';

const {values}=parseArgs({options:{from:{type:'string'},to:{type:'string'},help:{type:'boolean',short:'h'}}});
if(values.help||!values.from||!values.to){
  console.log('node extension/scripts/eco-4l-bank-reopen.mjs --from GENERATED_DIRECTORY --to NEW_DIRECTORY');
  if(!values.help)process.exitCode=1;
}else{
  const source=path.resolve(values.from),dest=path.resolve(values.to);
  const receipt=JSON.parse(await readFile(path.join(source,'bank-report.json'),'utf8'));
  assert.deepEqual(receipt.variants.map(v=>v.alternate),bank.alternates,'both registered moves are required');
  const manifests=(await readdir(source)).filter(n=>n.endsWith('.eprj3'));
  assert.equal(manifests.length,1);
  const projectPath=path.join(dest,manifests[0]);
  await mkdir(dest);
  await copyFile(path.join(source,manifests[0]),projectPath);
  for(const subdir of ['pcb','sch'])await cp(path.join(source,subdir),path.join(dest,subdir),{recursive:true});
  try{
    const report=await withFixtureSession({projectPath,pcbId:receipt.sourceBoardId},'lceda-pro','chatelectra-bank-reopen',async({native,invoke,session,ids,bridge})=>{
      const call=(name,args)=>invoke('return await external.chatElectra.'+name+'(__CLI__.args);',args);
      const expectedBoards=[receipt.sourceBoardId,...receipt.variants.flatMap(v=>[v.placementBoardId,v.replacement.copyId])].sort();
      assert.deepEqual(await ids(),expectedBoards);
      await focus(native,receipt.sheetId);
      const sch=await native("return ("+netlistSignature.toString()+")(JSON.parse(await eda.sch_Netlist.getNetlist('JLCEDA')));");
      assert.equal(sch.length,44);
      assert.equal(createHash('sha256').update(JSON.stringify(sch)).digest('hex'),receipt.mappedEndpointDigest);
      assert.deepEqual(await native('return await eda.sch_Drc.check(true,false,true);'),[]);
      const boards=[];
      let baseline;
      for(const boardId of [receipt.sourceBoardId,...receipt.variants.map(v=>v.replacement.copyId)]){
        await focus(native,boardId);
        const geometry=await native('return await ('+readInterface.toString()+')(__CLI__.args.boardId,__CLI__.args.contract);',
          {boardId,contract:{...contract,targetNets:netNames}});
        const positions=geometry.components.filter(c=>contract.allowedComponents.includes(c.ref)).map(c=>[c.ref,c.x,c.y,c.angle]);
        const delta=receipt.variants.find(v=>v.replacement.copyId===boardId)?.alternate || {dx:0,dy:0};
        const vias=await native('return (await eda.pcb_PrimitiveVia.getAll()).map(v=>[v.getState_PrimitiveId(),v.getState_Net(),v.getState_X(),v.getState_Y(),v.getState_PrimitiveLock()]).sort();');
        assert.deepEqual(vias,receipt.groundVias);
        const fixedLines=part=>part.lines.filter(line=>!contract.targetNets.includes(line.net));
        if (!baseline) {
          assert.equal(boardId,receipt.sourceBoardId);
          assert.equal(createHash('sha256').update(JSON.stringify(geometry)).digest('hex'),receipt.sourceGeometryDigest);
          baseline=geometry;
        } else {
          // Compare all fixed components, absolute pad geometries, layer stack, plane and non-target copper.
          verifyMove({...baseline,lines:fixedLines(baseline)}, {...geometry,lines:fixedLines(geometry)}, delta,contract);
          const variant=receipt.variants.find(v=>v.replacement.copyId===boardId);
          for(const target of variant.replacement.paths) {
            assert.ok(target.removeIds.every(id=>!geometry.lines.some(l=>l.id===id)));
            const segments=geometry.lines.filter(l=>l.net===target.net);
            const key=(a,b)=>[a,b].map(p=>p.map(x=>Math.round(x*1000)).join(',')).sort().join('/');
            const expected=target.points.slice(1).map((p,i)=>key([target.points[i].x,target.points[i].y],[p.x,p.y])).sort();
            assert.deepEqual(segments.map(l=>key(l.xy.slice(0,2),l.xy.slice(2))).sort(),expected);
            assert.ok(segments.every(l=>l.layer===target.layer && l.width===target.widthMil));
          }
        }
        for(const [ref,x,y,angle] of positions){
          const p=contract.parts.find(c=>c.ref===ref);assert.deepEqual([x,y,angle],[p.x+delta.dx,p.y+delta.dy,p.angle]);
        }
        // Independent of the editor's getNetlist fan-out when multiple PCBs are open.
        const physical=await native(`const items=[];for(const c of await eda.pcb_PrimitiveComponent.getAll()){
          const pads=await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
          items.push({ref:c.getState_Designator(),uid:c.getState_UniqueId(),pins:pads.map(p=>[p.getState_PadNumber(),p.getState_Net()]).sort()});
        }return items.sort((a,b)=>a.ref.localeCompare(b.ref));`);
        assert.deepEqual(physical,sch.map(({ref,uid,pins})=>({ref,uid,pins})));
        assert.ok(netNames.every(n=>geometry.ratlines[n]===0));
        const chains=netNames.filter(n=>n!==contract.reference.net).map(n=>copperGraph(n,geometry));
        assert.ok(chains.every(c=>c.status==='single-chain'));
        const drc=await captureSnapshot(call,session,boardId);
        assert.equal(drc.state,'passed');assert.equal(drc.failedItems,0);assert.equal(drc.totalCount,0);
        boards.push({boardId,positions,connectedDoubleEndedNets:chains.length,comparedParts:physical.length,
          checkedGroundVias:vias.length,protectedTracks:fixedLines(geometry).length,checkedPlane:geometry.fills.length,
          mappedPads:physical.reduce((n,c)=>n+c.pins.length,0),zeroRatlineNets:netNames.length,drc:drc.state,violations:drc.totalCount});
      }
      return {bridge,sourceBoardId:receipt.sourceBoardId,boardIds:expectedBoards,schematicDrc:[],boards};
    });
    await writeFile(path.join(dest,'reopen-report.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
    console.log(JSON.stringify({projectPath,verifiedBoardIds:report.boards.map(b=>b.boardId)}));
  }finally{await rm(path.join(dest,'invoke.js'),{force:true});}
}
