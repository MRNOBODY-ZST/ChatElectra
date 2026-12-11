import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { nativeRecords } from './native-records.mjs';
import { stable } from './copper-inventory.mjs';

const [, , work, boardId] = process.argv;
async function extract(name) {
  const records = nativeRecords(await readFile(path.join(work,name+'.epcb2'),'utf8'),boardId);
  return [...records].flatMap(([key,body]) => {
    const {type,id} = JSON.parse(key);
    return ['COMPONENT','PAD_NET'].includes(type) || (type === 'ATTR' && body.key === 'Designator')
      ? [{type,id,canonicalBody:stable(body)}] : [];
  }).sort((a,b) => (a.type+a.id).localeCompare(b.type+b.id));
}
const before = await extract('before'), after = await extract('after');
if (stable(before) !== stable(after)) throw Error('native owner or pad source changed during capture');
console.log(JSON.stringify(before));
