import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { describe, expect, it } from 'vitest';
import { boardView, decodeBoardImage } from '../scripts/board-view.mjs';

const bytes = readFileSync(new URL('../../docs/evidence/visible-led/LED-after.png',import.meta.url));
const frame = {boardId:'copy',unit:'mil',image:{mimeType:'image/png',byteLength:bytes.length,base64:bytes.toString('base64')}};

describe('MCP canvas images', () => {
  it('returns the exact native image, plus its verified byte fingerprint', async () => {
    const packet = await boardView(async()=>frame,'capture_board_view',{boardId:'copy'});
    expect(packet.sha256).toBe(createHash('sha256').update(bytes).digest('hex'));
    expect(packet.image).toEqual({type:'image',mimeType:'image/png',data:frame.image.base64});
    expect(packet.byteLength).toBe(bytes.length);
  });
  it('refuses mismatched PCB identities, truncation and a wrong media type', () => {
    expect(()=>decodeBoardImage(frame,'other')).toThrow();
    for (const patch of [{base64:frame.image.base64.slice(4)}, {byteLength:4*1024*1024+1}, {mimeType:'image/jpeg'}]) {
      expect(()=>decodeBoardImage({...frame,image:{...frame.image,...patch}},'copy')).toThrow();
    }
  });
  it('refuses a wrong-board open acknowledgement and a partial project inventory', async () => {
    await expect(boardView(async()=>({projectId:'p',boardId:'b',tabId:'t',documentType:3}),
      'open_project_board',{projectId:'p',boardId:'other'})).rejects.toThrow();
    await expect(boardView(async()=>({projectId:'p',boards:[],pcbs:[]}), 'list_project_boards',{})).rejects.toThrow();
  });
  it('identifies the installed version before attempting an unavailable project write or zoom',async()=>{
    const calls=[];
    const external={chatElectra:{bridgeInfo:async()=>({version:'0.6.1',tools:['locateObject','captureBoard']}),
      locateObject:async()=>calls.push('zoom'),createProjectBoard:async()=>calls.push('write')}};
    const evaluate=(code,args)=>new Function('external','__CLI__','return (async()=>{'+code+'})()')(external,{args});
    await expect(boardView(evaluate,'create_project_board',{projectId:'p',requestId:'r'})).rejects.toThrow(/0\.6\.1.*0\.8\.0/);
    await expect(boardView(evaluate,'show_board_object',{boardId:'b',id:'x',scaleRatio:32})).rejects.toThrow(/0\.6\.1.*0\.7\.0/);
    await expect(boardView(evaluate,'locate_board_object',{boardId:'b',id:'x',scaleRatio:32})).rejects.toThrow(/0\.6\.1.*0\.7\.0/);
    expect(calls).toEqual([]);
  });
  it('fits legacy primitives without an optional argument and captures only when an image is requested',async()=>{
    const calls=[];
    const args={boardId:'copy',id:'line'};
    const bounds={left:1,right:3,bottom:2,top:4};
    const external={chatElectra:{
      bridgeInfo:async()=>({version:'0.7.0',tools:['openProjectBoard','locateObject','captureBoard']}),
      locateObject:async input=>{
        calls.push(input);
        return {...args,located:true,...('scaleRatio' in input ? {nativeViewportBounds:bounds} : {})};
      },
      captureBoard:async()=>{calls.push('capture'); return frame;},
    }};
    const evaluate=(code,input)=>new Function('external','__CLI__','return (async()=>{'+code+'})()')(external,{args:input});
    expect(await boardView(evaluate,'locate_board_object',args)).toEqual({...args,located:true});
    const scaled={...args,scaleRatio:32};
    const confirmation={...args,located:true,nativeViewportBounds:bounds};
    expect(await boardView(evaluate,'locate_board_object',scaled)).toEqual(confirmation);
    const shown=await boardView(evaluate,'show_board_object',scaled);
    expect(shown.location).toEqual(confirmation);
    expect(shown.image.type).toBe('image');
    expect(calls).toEqual([args,scaled,scaled,'capture']);
    for (const change of [{id:'elsewhere'},{boardId:'other'},{located:false},{nativeViewportBounds:{}},
      {nativeViewportBounds:{...bounds,right:bounds.left}}]) {
      external.chatElectra.locateObject=async()=>({...confirmation,...change});
      for (const action of ['locate_board_object','show_board_object'])
        await expect(boardView(evaluate,action,scaled)).rejects.toThrow(/did not confirm/);
    }
    expect(calls.filter(item=>item==='capture')).toHaveLength(1);
  });
});

describe('MCP editor controls', () => {
  const pcb = {boardId:'pcb'};
  const project = {projectId:'p'};
  const document = {...project, documentId:'doc'};
  const filters = [{key:'POUR', visible:false}];
  const layers = [{id:1,visible:true},{id:2,visible:false}];
  const schFilters = [{key:'wire', selectable:true}];
  const active = {tabId:'t',documentId:'pcb',documentType:3};
  const evaluate = bridge => (code,args) => new Function('external','__CLI__','return (async()=>{'+code+'})()')(
    {chatElectra:bridge}, {args});
  const command = 'view(zoom)';
  const examples = [
    ['list_editor_pages','listEditorPages',{}, {...project,pages:[],tabs:[],active:null}],
    ['switch_editor_page','switchEditorPage',{...project,documentId:'pcb'}, {...project,active}],
    ['open_pcb_preview','openPcbPreview',{...project,...pcb,mode:'2d'},
      {...project,...pcb,mode:'2d',sourceTabId:'t',active:{...active,tabId:'3d-pcb@p',documentType:12}}],
    ['inspect_pcb_filters','inspectPcbFilters',pcb,{...pcb,filters}],
    ['set_pcb_filters','setPcbFilters',{...pcb,filters},{...pcb,filters,verified:true}],
    ['set_pour_visibility','setPourVisibility',{...pcb,visible:false},{...pcb,filters,verified:true}],
    ['inspect_pcb_layers','inspectPcbLayers',pcb,{...pcb,layers,activeLayerId:1,verified:true}],
    ['set_pcb_layers','setPcbLayers',{...pcb,layers,activeLayerId:1},{...pcb,layers,activeLayerId:1,verified:true}],
    ['inspect_schematic_filters','inspectSchematicFilters',document,{...document,filters:schFilters}],
    ['set_schematic_filters','setSchematicFilters',{...document,filters:schFilters},{...document,filters:schFilters,verified:true}],
    ['pcb_tuning','pcbTuning',{...pcb,action:'inspect'},
      {...pcb,action:'inspect',netLengths:[],differentialPairs:[],equalLengthGroups:[]}],
    ['pcb_tuning','pcbTuning',{...pcb,action:'differential'},
      {...pcb,action:'differential',dispatched:true,state:'unconfirmed',requiresInteraction:true,geometryVerified:false}],
    ['list_editor_commands','listEditorCommands',{...document,query:"a'); throw Error() //"},{...document,commands:[]}],
    ['run_editor_command','runEditorCommand',{...document,command,confirm:command},
      {...document,command,tabId:'t',verified:false,state:'dispatched'}],
  ];

  it.each(examples)('runs only the named %s method with data passed separately and checks identity', async (name,method,args,reply) => {
    const received = [];
    const bridge = {bridgeInfo:async()=>({version:'0.10.0',tools:[method]}),
      [method]:async fields=>{received.push(fields); return reply;}};
    expect(await boardView(evaluate(bridge), name, args)).toEqual(reply);
    expect(received).toEqual([args]);
    const wrong = {...reply,projectId:args.projectId ? 'other' : undefined,boardId:'other'};
    await expect(boardView(async()=>wrong,name,args)).rejects.toThrow();
    bridge.bridgeInfo = async()=>({version:'0.9.0',tools:[]});
    await expect(boardView(evaluate(bridge),name,args)).rejects.toThrow(/0\.9\.0.*0\.10\.0/);
    expect(received).toHaveLength(1);
  });

  it('rejects target and readback mismatches even after a matching project or board', async () => {
    for (const [name,args,reply] of [
      ['switch_editor_page',{...project,documentId:'pcb'},{...project,active:{...active,documentType:12}}],
      ['open_pcb_preview',{...project,...pcb,mode:'3d'},{...project,...pcb,mode:'3d',active,sourceTabId:'source'}],
      ['set_pour_visibility',{...pcb,visible:true},{...pcb,verified:true,filters}],
      ['set_pcb_layers',{...pcb,activeLayerId:2},{...pcb,layers,activeLayerId:1,verified:true}],
      ['set_pcb_layers',{...pcb,layers:[{id:2,visible:true}]},{...pcb,layers,activeLayerId:1,verified:true}],
      ['set_pcb_filters',{...pcb,filters},{...pcb,verified:false,filters}],
      ['set_schematic_filters',{...document,filters:schFilters},{...document,documentId:'elsewhere',verified:true,filters:schFilters}],
      ['pcb_tuning',{...pcb,action:'cancel'},{...pcb,action:'single',dispatched:true,state:'drawing',requiresInteraction:true}],
      ['list_editor_commands',document,{...document,documentId:'elsewhere',commands:[]}],
      ['run_editor_command',{...document,command},{...document,command:'other',state:'dispatched',tabId:'t',verified:false}],
    ]) await expect(boardView(async()=>reply,name,args)).rejects.toThrow();
  });

  it('does not accept arbitrary command arguments, executable text or mismatched confirmation',async()=>{
    let invoked = false;
    for (const bad of [{args:[]},{code:'return 1'},{confirm:'other'},{command:null}]) {
      await expect(boardView(async()=>{invoked=true},'run_editor_command',{...document,command,...bad})).rejects.toThrow();
    }
    expect(invoked).toBe(false);
  });
});
