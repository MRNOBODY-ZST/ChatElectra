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
    expect(calls).toEqual([]);
  });
});
