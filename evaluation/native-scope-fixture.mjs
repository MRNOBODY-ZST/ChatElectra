import {mkdir} from 'node:fs/promises';
import {createFixtureProject} from '../extension/scripts/fixture-project.mjs';
import {nativeFixture} from '../extension/scripts/routing-benchmark.mjs';

const directory=process.argv[2];
await mkdir(directory);
const pads=[['A',300],['B',600]].flatMap(([net,y])=>[200,800].map((x,index)=>({net,x,y,diameter:60,number:net+index})));
console.log(JSON.stringify(await createFixtureProject(directory,nativeFixture(pads,[],1))));
