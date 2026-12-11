import {describe,expect,it,vi} from 'vitest';
import {createHash} from 'node:crypto';
import {compareScope,parseCanvas,nativeScopeHost} from '../scripts/native-route-scope.mjs';

const sha = value=>createHash('sha256').update(value).digest('hex');
const layers=[{id:1,type:'SIGNAL',locked:false},{id:2,type:'SIGNAL',locked:false}];
const line=(netName,layerId=1)=>({netName,layerId,startX:5,startY:0,endX:100,endY:0,width:5,locked:false});
const record=(type,id,payload)=>JSON.stringify({type,id})+'||'+JSON.stringify(payload)+'|';
const head=id=>record('DOCHEAD','header',{docType:'PCB',uuid:id});
const base=id=>[head(id),record('META','meta',{title:'board'}),record('RULE','rule',{value:4})];
const canvas=(id,rows)=>parseCanvas([...base(id),...rows].join('\n'),id);
function audit(left,right,requested=['A','B'],allowed=[1],physical=layers) {
  return compareScope(canvas('source',left),canvas('copy',right),requested,allowed,physical,0,2);
}

describe('native solver write scope',()=>{
  it('counts every foreign addition while returning a bounded detail page; keeps modified and removed copper distinct',()=>{
    const before=[record('LINE','fixed',line('GND')),record('LINE','deleted',line('BUS'))];
    const after=[record('LINE','fixed',line('A')),record('LINE','a',line('A')),record('LINE','b',line('B')),
      ...Array.from({length:84},(_,i)=>record('LINE','ground-'+i,line('GND')))];
    const report=audit(before,after);
    expect(report).toMatchObject({verdict:'out-of-scope',counts:{added:86,modified:1,removed:1,allowed:2,outside:86,unknown:0},
      total:88,hasMore:true});
    expect(report.items).toHaveLength(2);
    expect(report.groups).toEqual(expect.arrayContaining([
      {change:'modified',scope:'outside',type:'LINE',previousNet:'GND',newNet:'A',count:1},
      {change:'removed',scope:'outside',type:'LINE',previousNet:'BUS',newNet:null,count:1},
      {change:'added',scope:'outside',type:'LINE',previousNet:null,newNet:'GND',count:84}
    ]));
  });
  it('protects original rules, locks, target copper and unrequested layers, and rejects a partial via model',()=>{
    const via={viaType:'NORMAL',netName:'A',centerX:2,centerY:4,viaDiameter:16,holeDiameter:8,unusedInnerLayers:[],locked:false};
    for (const [left,right] of [
      [[record('LINE','q',line('A'))],[]],
      [[],[record('LINE','q',{...line('A'),locked:true})]],
      [[],[record('LINE','q',line('A',2))]],
      [[],[record('FILL','f',{netName:'A'})]],
      [[],[record('VIA','v',via)]]
    ]) expect(audit(left,right).verdict).toBe('out-of-scope');
    expect(audit([],[record('VIA','v',via)],['A'],[1,2]).verdict).toBe('in-scope');
    expect(audit([],[record('VIA','v',{...via,viaType:'BLIND'})],['A'],[1,2]).verdict).toBe('unknown');
    expect(audit([],[record('LINE','l',{...line('A'),width:0})]).verdict).toBe('unknown');
    const before=canvas('s',[]),after=canvas('c',[]);
    after.set([...after.keys()].find(k=>k.includes('RULE')),'{"value":3}');
    expect(compareScope(before,after,['A'],[1],layers,0,20).verdict).toBe('out-of-scope');
  });
  it('requires unambiguous native source document identity and unique headers',()=>{
    expect(()=>parseCanvas(base('s').join('\n'),'c')).toThrow('identity');
    expect(()=>parseCanvas(base('s').concat(base('s')[1]).join('\n'),'s')).toThrow('Duplicate');
    expect(()=>parseCanvas(base('s').slice(1).join('\n'),'s')).toThrow('Incomplete');
  });
});

function host() {
  const s={id:'source',boards:['source'],sourceRows:[],copyRows:[record('LINE','a',line('A'))]};
  const current=()=>({uuid:s.id,documentType:3,tabId:s.id+'-tab',parentProjectUuid:'p'});
  const eda={dmt_SelectControl:{getCurrentDocumentInfo:async()=>current()},
    sys_FileManager:{getDocumentSource:async()=>[...base(s.id),...(s.id==='source'?s.sourceRows:s.copyRows)].join('\n')},
    dmt_Pcb:{getAllPcbsInfo:async()=>s.boards.map(uuid=>({uuid,parentProjectUuid:'p'})),
      getPcbInfo:async uuid=>({uuid,parentProjectUuid:'p'})},
    dmt_EditorControl:{activateDocument:vi.fn(async tab=>{s.id=tab.split('-')[0];return true;})}};
  const job={jobId:'j',requestId:'r',sourceBoardId:'source',copyId:'copy',nets:['A'],options:{layers:[1]},state:'completed',saved:false};
  const bridge={bridgeInfo:async()=>({protocolVersion:1,tools:['routeCopy','routeStatus','saveRouteCopy','inspectBoard']}),
    inspectBoard:async()=>({boardId:'source',projectId:'p',copperLayers:layers}),
    routeStatus:async()=>job,saveRouteCopy:vi.fn(async()=>({...job,saved:true}))};
  const invoke=(action,args)=>nativeScopeHost(action,args,sha,eda,bridge);
  async function setup() {
    const b=await invoke('capture',{boardId:'source'});
    s.boards.push('copy');s.id='copy';
    return {boardId:'copy',baseline:{...b,nets:['A'],layers:[1],routeRequestId:'r'},baselineId:'baseline',jobId:'j'};
  }
  return {s,job,bridge,eda,invoke,setup};
}

describe('native job identity and save',()=>{
  it('recomputes both designs inside guarded save and refuses stale or missing source evidence',async()=>{
    const {s,invoke,setup,bridge}=host(),args=await setup();
    const a=await invoke('review',args); expect(a).toMatchObject({status:'in-scope',sourceUnchanged:true,saved:false});
    expect(s.id).toBe('copy');
    s.copyRows.push(record('LINE','b',line('A')));
    expect(await invoke('save',{...args,reviewId:a.reviewId})).toMatchObject({saveDisposition:'refused-stale-review'});
    s.sourceRows.push(record('LINE','other',line('GND')));
    expect(await invoke('save',{...args,reviewId:a.reviewId})).toMatchObject({status:'unknown',sourceUnchanged:false});
    expect(bridge.saveRouteCopy).not.toHaveBeenCalled();
  });
  it.each(['canceled','running','unknown'])('never saves a %s job',async state=>{
    const {invoke,job,setup,bridge}=host(),args=await setup();
    job.state=state;
    expect(await invoke('save',{...args,reviewId:'old'})).toMatchObject({status:'unknown',jobState:state});
    expect(bridge.saveRouteCopy).not.toHaveBeenCalled();
  });
  it('rejects capture after a job created its copy and a different job request',async()=>{
    const {s,invoke,job,setup,bridge}=host();s.boards.push('copy');
    const args=await setup();
    expect(await invoke('review',args)).toMatchObject({status:'unknown'});
    args.baseline.existingPcbIds=['source'];job.requestId='different';
    expect(await invoke('save',{...args,reviewId:'old'})).toMatchObject({status:'unknown'});
    expect(bridge.saveRouteCopy).not.toHaveBeenCalled();
  });
  it('never claims a previously saved job was saved under the guard',async()=>{
    const {job,bridge,invoke,setup}=host(),args=await setup();
    job.saved=true;
    const audit=await invoke('review',args);
    expect(audit.evidenceTiming).toBe('after-host-save');
    expect(await invoke('save',{...args,reviewId:audit.reviewId})).toMatchObject({saveDisposition:'already-saved-before-this-check'});
    expect(bridge.saveRouteCopy).not.toHaveBeenCalled();
  });
  it('leaves a third tab alone and reports an unconfirmed write if focus moves during save',async()=>{
    const {s,bridge,invoke,eda,setup}=host(),args=await setup();
    const review=await invoke('review',args);
    bridge.saveRouteCopy.mockImplementationOnce(async()=>{s.id='third';return {saved:true};});
    const saved=await invoke('save',{...args,reviewId:review.reviewId});
    expect(saved).toMatchObject({status:'unknown',saved:null,saveDisposition:'outcome-unknown'});
    expect(s.id).toBe('third');
    eda.dmt_EditorControl.activateDocument.mockClear();
    expect((await invoke('review',args)).status).toBe('unknown');
    expect(eda.dmt_EditorControl.activateDocument).not.toHaveBeenCalled();
  });
});
