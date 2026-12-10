import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import path from 'node:path';
import { writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';

export async function runModel(dir,observation,harness='codex') {
  const input=path.join(dir,'observation.json');
  await writeFile(input,JSON.stringify(observation));
  const before=performance.now();
  let stdout;
  try {
    ({stdout}=await promisify(execFile)('python',[fileURLToPath(new URL('../../companion/model_barrier.py',import.meta.url)),input,'--provider',harness],
      {cwd:dir,timeout:165000,windowsHide:true,maxBuffer:2<<20}));
  } catch (error) {
    // Only the helper's bounded diagnostic belongs in this fixture receipt.
    const timeout=error.killed || /timed out|timeout/i.test(error.stderr ?? '');
    throw new Error(timeout ? 'model-timeout' : 'model-process-failed: '+(error.stderr || 'no diagnostic').trim().split(/\r?\n/).at(-1).slice(0,300));
  }
  const model=JSON.parse(stdout);
  if (model.rejected) {
    const error=new Error(model.reason);
    error.evidence=model;
    throw error;
  }
  const decision=model.answer;
  assert.equal(decision.action,'stop-and-restore');
  assert.equal(decision.boardId,observation.boardId);
  assert.deepEqual(decision.layers.toSorted(),observation.layers.toSorted());
  const allowed=observation.observations.witnesses.flatMap(w=>w.blockerIds).sort();
  assert.deepEqual(decision.blockerIds.toSorted(),allowed);
  assert.ok(typeof decision.basis==='string' && decision.basis.trim());
  return {...model,milliseconds:Math.round(performance.now()-before)};
}
