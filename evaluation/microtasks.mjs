import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { compareNetOrders } from '../extension/scripts/multi-net.mjs';
import { planTrace } from '../extension/scripts/route-planner.mjs';

const input = (await readFile(new URL('./microtasks-v1.json', import.meta.url), 'utf8')).replaceAll('\r\n','\n');
const pack = JSON.parse(input);
const box = ([left,bottom,right,top]) => ({left,bottom,right,top});
const epsilon = 1e-7;
const pointDistance = (a,b) => Math.hypot(a.x-b.x, a.y-b.y);
const cross = (a,b,c) => (b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);
function pointToSegment(p,a,b) {
  const d2 = (b.x-a.x)**2 + (b.y-a.y)**2;
  const t = Math.max(0, Math.min(1, ((p.x-a.x)*(b.x-a.x)+(p.y-a.y)*(b.y-a.y))/d2));
  return pointDistance(p, {x:a.x+t*(b.x-a.x), y:a.y+t*(b.y-a.y)});
}
function segmentGap(a,b,c,d) {
  if (cross(a,b,c)*cross(a,b,d)<0 && cross(c,d,a)*cross(c,d,b)<0) return 0;
  return Math.min(pointToSegment(a,c,d),pointToSegment(b,c,d),pointToSegment(c,a,b),pointToSegment(d,a,b));
}
function verify(problems, routes) {
  const segments = [];
  for (const route of routes) {
    const {trace} = problems.find(p=>p.metadata.net === route.net);
    const {widthMil, clearanceMil, bounds, obstacles} = trace;
    assert.deepEqual(route.points[0], trace.start);
    assert.deepEqual(route.points.at(-1), trace.end);
    let length = 0;
    for (let i=1; i<route.points.length; i++) {
      const a=route.points[i-1], b=route.points[i];
      const dx=Math.abs(a.x-b.x), dy=Math.abs(a.y-b.y);
      assert.ok(Math.min(dx,dy) < epsilon || Math.abs(dx-dy) < epsilon);
      for (const p of [a,b]) {
        assert.ok(p.x >= bounds.left+widthMil/2-epsilon && p.x <= bounds.right-widthMil/2+epsilon);
        assert.ok(p.y >= bounds.bottom+widthMil/2-epsilon && p.y <= bounds.top-widthMil/2+epsilon);
      }
      for (const {bbox} of obstacles) {
        const corners = [[bbox.left,bbox.bottom],[bbox.right,bbox.bottom],
          [bbox.right,bbox.top],[bbox.left,bbox.top]].map(([x,y])=>({x,y}));
        for (const p of [a,b]) assert.ok(p.x < bbox.left || p.x > bbox.right || p.y < bbox.bottom || p.y > bbox.top);
        for (let j=0; j<4; j++) assert.ok(segmentGap(a,b,corners[j],corners[(j+1)%4])+epsilon >= widthMil/2+clearanceMil);
      }
      for (const other of segments.filter(s=>s.net!==route.net)) {
        assert.ok(segmentGap(a,b,other.a,other.b)+epsilon >= (widthMil+other.width)/2+Math.max(clearanceMil,other.gap));
      }
      segments.push({net:route.net,a,b,width:widthMil,gap:clearanceMil});
      length+=pointDistance(a,b);
    }
    assert.ok(Math.abs(length-route.lengthMil)<epsilon);
  }
}

function run(spec) {
  const budget=pack.budget, maxStates=spec.maxStates ?? budget.maxStatesPerOrder;
  const problems=spec.nets.map(([x,y,u,v],i)=>({metadata:{net:'net-'+i,layer:1},trace:{
    start:{x,y},end:{x:u,y:v},bounds:box(spec.bounds ?? budget.bounds),
    widthMil:spec.widthMil ?? budget.widthMil, clearanceMil:spec.clearanceMil ?? budget.clearanceMil,
    gridMil:budget.gridMil,maxStates,obstacles:spec.boxes.map((b,i)=>({id:'box-'+i,bbox:box(b)}))}}));
  let routes,failures;
  if (problems.length===1) {
    const result=planTrace(problems[0].trace);
    routes=result.status==='planned' ? [{...result,net:problems[0].metadata.net}] : [];
    failures=routes.length ? [] : [{status:result.status,reason:result.reason}];
  } else {
    const orders=compareNetOrders(problems,maxStates);
    for (const order of orders) {
      assert.ok(order.expandedStates<=maxStates);
      verify(problems,order.routes);
    }
    ({routes,failures}=orders[0]);
  }
  verify(problems,routes);
  return {completed:routes.length, lengthMil:routes.reduce((n,r)=>n+r.lengthMil,0), failures};
}

const cases=pack.cases.map(c=>{
  try {
    const stages=[run(c.input)];
    if (c.input.after) stages.push(run(c.input.after));
    assert.deepEqual(stages.map(s=>s.completed), c.expectedCompleted);
    if (c.assertion==='length-changes') assert.notEqual(stages[0].lengthMil, stages[1].lengthMil);
    else if (c.assertion) assert.ok(stages.some(s=>s.failures.some(f=>f.reason===c.assertion)),c.assertion);
    return {id:c.id,category:c.category,passed:true,stages};
  } catch (error) {
    return {id:c.id,category:c.category,passed:false,error:error.message};
  }
});
const passed=cases.filter(c=>c.passed).length;
console.log(JSON.stringify({scope:'in-memory geometry and planner regression',sourceSha256:createHash('sha256').update(input).digest('hex'),
  cases:cases.length,passed,results:cases},null,2));
if (passed!==cases.length) process.exitCode=1;
