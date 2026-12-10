import { expect, it } from 'vitest';
import { proveRectangularBarrier, proveLockedBarrier } from './enclosure-proof.mjs';

const corners = [[0,0],[0,40],[40,40],[40,0]];
const input = () => ({ guard:'G',target:'S',layers:[1,2],
  pads:[[20,20],[60,20]].map((center,i)=>({id:'P'+i,center,radius:4,net:'S',layer:1})),
  lines:[1,2].flatMap(layer=>corners.map((a,i)=>({id:layer+'-'+i,layer,net:'G',locked:true,width:4,a,b:corners[(i+1)%4]}))) });
it('certifies both projected layers and reversed sides', () => {
  const f=input();
  [f.lines[3].a,f.lines[3].b]=[f.lines[3].b,f.lines[3].a];
  expect(proveRectangularBarrier(f)).toMatchObject({status:'unreachable', witnesses:[{layer:1},{layer:2}]});
});
it.each([
  f=>f.lines.pop(), f=>f.lines[0].locked=false, f=>f.lines[5].b=[1,40],
  f=>f.layers.push(15), f=>f.pads[1].radius=30, f=>f.lines[1]={...f.lines[0]},
  f=>f.lines.filter(l=>l.layer===2).forEach(l=>{l.a=[l.a[0]+5,l.a[1]]; l.b=[l.b[0]+5,l.b[1]];}),
])('withholds the certificate if a precondition fails', change => {
  const f=input(); change(f); expect(proveRectangularBarrier(f).status).toBe('unknown');
});

function fromPolygon(polygon, centers, layers=[1,2]) {
  return {guard:'shield',target:'sense',layers, pads:centers.map((center,i) => ({
    center,radius:0.5,net:'sense',layer:layers[i%layers.length],id:'pad'+i,
  })), lines:layers.flatMap(layer => polygon.map((a,i) => ({
    a,b:polygon[(i+1)%polygon.length],layer,net:'shield',width:1,locked:true,id:layer+'-'+i,
  })))};
}

it('proves the common boundary of a concave ring across four layers despite different segmentation', () => {
  // One pad is in the notch, within the polygon's bounding box but strictly outside its copper wall.
  const ring = [[0,0],[60,0],[60,60],[40,60],[40,20],[20,20],[20,60],[0,60]];
  const f = fromPolygon(ring, [[8,40],[30,40]], [1,2,15,16]);
  const edge = f.lines.find(l=>l.layer===15 && l.id==='15-0');
  f.lines.push({...edge,id:'split',a:[30,0]});
  edge.b=[30,0];
  f.lines.push({...edge,id:'dead-end',a:[0,0],b:[-10,5]});
  f.lines.push({...edge,id:'unrelated',a:[100,100],b:[110,100]});
  for (const l of f.lines.filter(l => l.layer===2)) [l.a,l.b]=[l.b,l.a];
  f.lines.reverse();
  const proof = proveLockedBarrier(f);
  expect(proof).toMatchObject({status:'unreachable',reason:'closed-polygonal-barrier-on-every-layer',
    terminals:[{id:'pad0',side:'inside'},{id:'pad1',side:'outside'}]});
  expect(proof.polygon).toHaveLength(8);
  expect(proof.witnesses.map(w=>w.blockerIds.length)).toEqual([8,8,9,8]);
  expect(proof.witnesses[2].blockerIds).toContain('split');
  expect(proof.witnesses[2].blockerIds).not.toContain('dead-end');
  expect(proveRectangularBarrier(f).status).toBe('unknown');
});

it('bounds disks against the finite-width diagonal and its end caps using strict exact distances', () => {
  const f = fromPolygon([[0,0],[30,0],[0,40]], [[6,8],[30,30]]);
  expect(proveLockedBarrier(f).status).toBe('unreachable');
  // Center (9,13) has perpendicular distance 9 from the hypotenuse 4x+3y=120.
  f.pads[0].center=[9,13];
  f.pads[0].radius=8.5;
  expect(proveLockedBarrier(f).status).toBe('unknown');
  f.pads[0].radius=8.5-2**-40;
  expect(proveLockedBarrier(f).status).toBe('unreachable');
  f.pads[1].center=[-3,-4];
  f.pads[1].radius=4.5; // radius plus half the guard width exactly reaches (0,0).
  expect(proveLockedBarrier(f).status).toBe('unknown');
});

it('withholds when a via can cross between two differently projected, individually separating walls', () => {
  const f=input();
  for (const l of f.lines.filter(l=>l.layer===2)) {
    l.a=[l.a[0]+8,l.a[1]]; l.b=[l.b[0]+8,l.b[1]];
  }
  // From inner pad on bottom, go to x=44, switch to top, then go out.
  expect(proveLockedBarrier(f)).toMatchObject({status:'unknown',reason:'layer-rings-not-aligned'});
});

it('can select a separating loop from multiple disconnected guard loops', () => {
  const f = input();
  f.lines.push(...f.lines.map(e => ({...e, id:'other-'+e.id,
    a:[e.a[0]-100,e.a[1]], b:[e.b[0]-100,e.b[1]]})));
  const proof = proveLockedBarrier(f);
  expect(proof.status).toBe('unreachable');
  expect(proof.witnesses.flatMap(w=>w.blockerIds).every(id=>!id.startsWith('other-'))).toBe(true);
});

it('reports the side-count budget even when all the sides form a closed ring', () => {
  const many = Array.from({length:260}, (_,x) => [x,0]);
  const f = fromPolygon([...many,[259,40],[0,40]],[[10,10],[320,20]]);
  expect(proveLockedBarrier(f)).toMatchObject({status:'unknown',reason:'closed-ring-size-budget',layer:1});
});

it.each([
  [ [[0,0],[50,50],[0,50],[50,0]], 'crossed bow tie' ],
  [ [[0,0],[50,0],[20,0],[50,40],[0,40]], 'collinear reversal' ],
  [ [[0,0],[50,0],[50,40],[25,0],[0,40]], 'edge touched by a non-neighbor' ],
])('withholds for a non-simple path %j (%s)', (ring) => {
  const f=fromPolygon(ring, [[5,15],[65,15]]);
  expect(proveLockedBarrier(f).status).toBe('unknown');
});

it('never snaps a binary64 endpoint gap, and handles tiny binary64 geometry without underflow', () => {
  const f=fromPolygon([[0.3,0],[40,0],[40,40],[0.3,40]], [[10,10],[60,10]]);
  expect(proveLockedBarrier(f).status).toBe('unreachable');
  f.lines[0].a=[0.1+0.2,0];
  expect(proveLockedBarrier(f).status).toBe('unknown');
  const u = Number.MIN_VALUE;
  const tiny=fromPolygon([[0,0],[64*u,0],[64*u,64*u],[0,64*u]], [[32*u,32*u],[80*u,32*u]]);
  for (const l of tiny.lines) l.width=u;
  for (const p of tiny.pads) p.radius=u;
  expect(proveLockedBarrier(tiny).status).toBe('unreachable');
});

it.each([
  ['wrong layer ID', f=>{ f.layers[0]=3; }],
  ['unknown enabled layer', f=>{ f.layers[0]=undefined; }],
  ['silently omitted bottom layer', f=>{f.layers.pop();}],
  ['duplicate line ID', f=>{f.lines[1].id=f.lines[0].id;}],
  ['missing terminal ID', f=>{delete f.pads[0].id;}],
  ['duplicate terminal ID', f=>{f.pads[1].id=f.pads[0].id;}],
  ['non-boolean lock', f=>{f.lines[0].locked=1;}],
  ['missing guard net', f=>{delete f.lines[0].net;}],
  ['wrong guard primitive type', f=>{f.lines[0].type='Arc';}],
  ['open top wall', f=>{f.lines.shift();}],
  ['stepped endpoint in the wall', f=>{f.pads[1].center=[40,0];}],
  ['zero width', f=>{f.lines[2].width=0;}],
  ['nonfinite width', f=>{f.lines[2].width=Infinity;}],
  ['outside budget', f=>{f.lines=new Array(50_001);}],
  ['sparse terminal array', f=>{delete f.pads[0];}],
])('withholds incomplete or inconsistent source data (%s)', (_name, mutate) => {
  const f = input(); mutate(f); expect(proveLockedBarrier(f).status).toBe('unknown');
});
