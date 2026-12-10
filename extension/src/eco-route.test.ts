import { describe, expect, it } from 'vitest';
import { verifyEcoRecords, createEcoRouteWriter } from './eco-route';
import { createBoardWriteGate } from './board-copy';

const point=(x:number,y:number)=>({x,y});
const key=(type:string,id:string)=>JSON.stringify({type,id});
const line=(x:number,y:number,endX:number,endY:number,locked=false)=>JSON.stringify({
  netName:'GPIO',layerId:1,width:10,startX:x,startY:y,endX,endY,locked});
const path={net:'GPIO',layer:1 as const,widthMil:10,removeIds:['old'],points:[point(0,0),point(10,10),point(40,10)]};
const original=new Map([[key('LINE','old'),line(0,0,40,0)],[key('FILL','plane'),'{"net":"GND"}'],
  [key('LINE','lock'),line(0,30,40,30,true)]]);
const fresh=()=>new Map([[key('FILL','plane'),'{"net":"GND"}'],[key('LINE','lock'),line(0,30,40,30,true)],
  [key('LINE','new-a'),line(10,10,0,0)],[key('LINE','new-b'),line(10,10,40,10)]]);

describe('limited ECO replacement',()=>{
  it('accepts reversed native endpoints and checks exact new copper in both directions',()=>{
    expect(verifyEcoRecords(original,fresh(),[path])).toBe(true);
    const missing=fresh();missing.delete(key('LINE','new-a'));expect(verifyEcoRecords(original,missing,[path])).toBe(false);
    const added=fresh();added.set(key('LINE','extra'),line(0,0,15,15));expect(verifyEcoRecords(original,added,[path])).toBe(false);
    const retained=fresh();retained.set(key('LINE','old'),line(0,0,40,0));expect(verifyEcoRecords(original,retained,[path])).toBe(false);
  });
  it('rejects changes to the protected GND plane or remaining locked copper',()=>{
    const moved=fresh();moved.set(key('FILL','plane'),'{}');expect(verifyEcoRecords(original,moved,[path])).toBe(false);
    const unlocked=fresh();unlocked.set(key('LINE','lock'),line(0,30,40,30,false));expect(verifyEcoRecords(original,unlocked,[path])).toBe(false);
    expect(verifyEcoRecords(original,fresh(),[{...path,removeIds:['other']}])).toBe(false);
  });
  it('rejects duplicate line IDs and unknown previews before touching the active document',async()=>{
    const writer=createEcoRouteWriter({} as EDA,createBoardWriteGate());
    await expect(writer.previewEcoRoute({boardId:'s',paths:[path,{...path,net:'OTHER'}]})).rejects.toMatchObject({code:'INVALID_ECO'});
    await expect(writer.applyEcoRouteCopy({boardId:'s',previewId:'other',requestId:'r'})).rejects.toMatchObject({code:'UNKNOWN_PREVIEW'});
  });
});
