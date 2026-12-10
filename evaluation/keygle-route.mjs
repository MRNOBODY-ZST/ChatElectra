// No reference package, deleted ID, planned endpoints or expected width are
// passed to this process. Derive the operating window from the live gap.
import {readFile,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {performance} from 'node:perf_hooks';
import {runCli} from '../extension/scripts/fixture-project.mjs';
import {activateBridge,focus} from '../extension/scripts/routing-benchmark.mjs';
import {connect,initialize,invokeExternal} from '../extension/scripts/official-mcp.mjs';
import {planSelectedNet,applySelectedNet} from '../extension/scripts/plan-selected-net.mjs';

const cfg=JSON.parse(await readFile(process.argv[2],'utf8')), started=performance.now();
const local=path.relative(tmpdir(),cfg.work);
if(path.isAbsolute(local)||local.includes(path.sep)||!local.startsWith('ce-keygle-'))throw Error('unexpected routing project');
const client=connect('lceda-pro',45000), invoke=(code,args={})=>invokeExternal(client,cfg.session,45000,code,args);
const native=async(code,args={})=>{
  const file=path.join(cfg.work,'run-native.js');
  await writeFile(file,code);
  return runCli('lceda-pro','invoke','--session',cfg.session,'--code-file',file,'--args',JSON.stringify(args),'--timeout','45000');
};
const call=(name,args)=>invoke('return await external.chatElectra.'+name+'(__CLI__.args);',args);
try {
  await initialize(client,'chatelectra-keygle-one-gap');
  await focus(native,cfg.boardId);
  const bridge=await activateBridge(invoke,native);
  const board=await call('inspectBoard',{boardId:cfg.boardId,limit:1});
  const network=await call('inspectNet',{boardId:board.boardId,net:cfg.net,limit:100});
  if(network.ratlineCalculation!=='active'||network.ratlines.hasMore||network.ratlines.items.length!==1)throw Error('expected one observed current ratline');
  const gap=network.ratlines.items[0], [a,b]=[gap.start,gap.end];
  if(![a?.x,a?.y,b?.x,b?.y].every(Number.isFinite))throw Error('missing live ratline coordinates');
  const bounds={left:Math.min(a.x,b.x)-50,right:Math.max(a.x,b.x)+50,bottom:Math.min(a.y,b.y)-50,top:Math.max(a.y,b.y)+50};
  const input={session:cfg.session,boardId:cfg.boardId,net:cfg.net,layer:cfg.layer,bounds,invoke};
  const plan=await planSelectedNet(input);
  const receipt={bridge,boardId:cfg.boardId,net:cfg.net,layer:cfg.layer,gap,bounds,plan,requestId:cfg.requestId};
  if(plan.status==='planned')receipt.write=await applySelectedNet({...input,baselineId:plan.baselineId,requestId:cfg.requestId});
  receipt.solverWallSeconds=(performance.now()-started)/1000;
  console.log(JSON.stringify(receipt));
} finally {await client.close();}
