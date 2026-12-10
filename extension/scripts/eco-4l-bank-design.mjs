import { readFile } from 'node:fs/promises';

export const bank=JSON.parse(await readFile(new URL('../../tests/cases/eco-4l/bank/contract.json',import.meta.url),'utf8'));

function makeGroup(id,description,index,channels,series) {
  // Two columns of five conditioned interfaces, then the direct reference and ground connectors.
  const row=Math.floor(index/2), col=index%2;
  const x=220+col*1570,y=380+row*610;
  const sx=100+col*520,sy=800-row*130;
  const input=series?channels.map(n=>n+'_DUT'):channels;
  const output=series?channels.map(n=>n+'_RACK'):channels;
  const header=(ref,nets,dx,mirror)=>({ref,nets,mpn:'TSM-102-01-L-SV',x:x+dx,y,angle:90,locked:index!==0||dx===0,
    symbol:{x:sx+(dx===0?0:360),y:sy,mirror}});
  const parts=[header('J'+(2*index+1),input,0,true),header('J'+(2*index+2),output,940,false)];
  if(series)for(let i=0;i<2;i++)parts.push({ref:'R'+(index*2+i+1),nets:[input[i],output[i]],mpn:'0603WAF3300T5E',
    x:x+470,y:y+(i===0?-50:50),angle:0,locked:index!==0,symbol:{x:sx+180,y:sy+(i===0?20:-20),mirror:false}});
  return {id,description,parts,sx,sy};
}

export const groups=bank.groups.map((g,i)=>makeGroup(g.id,g.description,i,g.channels,true));
groups.push(makeGroup('REF','Direct reference pair',groups.length,[bank.referencePair.positive,bank.referencePair.negative],false));
groups.push(makeGroup('GND','Shared bench ground',groups.length,['GND','GND'],false));
export const parts=groups.flatMap(g=>g.parts);
export const netNames=[...new Set(parts.flatMap(p=>p.nets))];
export const contract={parts,reference:bank.referencePlane,protectedPair:bank.referencePair,fixedConnector:'J1',
  allowedComponents:['J2','R1','R2'],targetNets:groups[0].parts.slice(0,2).flatMap(p=>p.nets)};
