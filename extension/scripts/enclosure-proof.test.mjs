import { expect, it } from 'vitest';
import { proveRectangularBarrier } from './enclosure-proof.mjs';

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
