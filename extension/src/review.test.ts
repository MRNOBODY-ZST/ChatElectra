import { describe, expect, it, vi } from 'vitest';
import { compareRecords, createBoardReview } from './review';

const key = (id: string) => JSON.stringify({type:'LINE',id});
const record = (locked:boolean, width:number) => JSON.stringify({locked,width,netName:'LED'});
const before = new Map([[key('fixed'),record(true,8)], [key('old'),record(false,8)], [key('moved'),record(true,10)]]);
const after = new Map([[key('fixed'),record(true,8)], [key('new'),record(false,8)], [key('moved'),record(false,10)]]);
const native = (records: Map<string,string>) => '{"type":"DOCHEAD","id":"PCB"}||{"docType":"PCB"}|\n' +
  [...records].map(([k,v]) => k+'||'+v+'|').join('\n');

describe('review PCB copies', () => {
  it('keeps removed and unlocked records in the original protection list', () => {
    const delta=compareRecords(before,after);
    expect(delta.counts).toEqual({added:1,removed:1,modified:1,lockedChanges:1});
    expect(delta.locked.map(r=>r.id)).toEqual(['fixed','moved']);
    expect(delta.changed.find(r=>r.id==='old')).toMatchObject({change:'removed',locatable:true});
  });

  it('opens a removed object on its source PCB and refuses changed or foreign boards', async () => {
    let board='source',project='p';
    const frames = new Map([['source', before],['copy',after]]);
    const select = vi.fn(), info=vi.fn(), zoom=vi.fn(async()=>true);
    const api={
      dmt_SelectControl:{getCurrentDocumentInfo:async()=>({uuid:board,tabId:board,documentType:3,parentProjectUuid:project})},
      dmt_EditorControl:{openDocument:async(id:string)=>(board=id),waitForDocumentReady:async()=>true,zoomToRegion:zoom},
      pcb_Primitive:{getPrimitivesBBox:async()=>({minX:0,maxX:1,minY:0,maxY:1})},
      sys_Dialog:{showInformationMessage:info,showSelectDialog:select},
      sys_FileManager:{getDocumentSource:async()=>native(frames.get(board)!)}
    } as unknown as EDA;
    const review=createBoardReview(api);
    await review.pinMenu();
    board='copy';
    await review.compareMenu();
    const answer=async(value:string)=>select.mock.lastCall![6](value);
    await answer('changes');
    const removed=select.mock.lastCall![0].find((o:ISYS_DialogSelectOption)=>o.displayContent.includes('old'));
    await answer(removed.value);
    expect(board).toBe('source');
    expect(zoom).toHaveBeenCalledWith(-12,13,13,-12,'source');
    board='copy';
    await review.compareMenu();
    frames.set('copy',before);
    await answer('target');
    expect(info.mock.lastCall![0]).toContain('画布已改变');
    project='other';
    await expect(review.compare('copy','source')).rejects.toThrow('同一工程');
    await expect(review.compare('copy','unknown')).rejects.toThrow('基线');
  });
});
