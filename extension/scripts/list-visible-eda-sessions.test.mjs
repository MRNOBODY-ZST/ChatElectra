import { describe, expect, it, vi } from 'vitest';
import { listVisibleSessions } from './list-visible-eda-sessions.mjs';

function client(data, path = 'session.list') {
  const result = { ok: true, path, data };
  return { request: vi.fn().mockResolvedValue({ content: [{type:'text', text:JSON.stringify(result)}] }) };
}

describe('visible EDA windows', () => {
  it('uses only session.list and includes both origins, without choosing or focusing either window', async () => {
    const live = { status:'alive', headless:false, sessionId:'manual', path:null, title:'Board A' };
    const official = { ...live, origin:'cli', sessionId:'cli-visible', path:'D:/board.eprj3', title:null, renderId:12 };
    const transport = client([
      { ...live, origin:'user' }, official, { ...official, headless:true },
      { ...live, status:'closed' }, { ...live, headless:undefined }, { ...live, headless:'false' },
      { ...live, status:undefined }, null,
    ]);
    await expect(listVisibleSessions(transport)).resolves.toEqual({sessions:[
      {session:'manual', projectPath:null, title:'Board A'}, {session:'cli-visible', projectPath:'D:/board.eprj3', title:null},
    ]});
    expect(transport.request.mock.calls).toEqual([['tools/call', {
      name:'lceda-pro.call', arguments:{path:'session.list',input:{}},
    }]]);
  });

  it('distinguishes an empty visible list from an invalid host reply or ambiguous session ID', async () => {
    await expect(listVisibleSessions(client([]))).resolves.toEqual({sessions:[]});
    await expect(listVisibleSessions(client({sessions:[]}))).rejects.toThrow();
    await expect(listVisibleSessions(client([], 'session.open'))).rejects.toThrow();
    const row = {status:'alive',headless:false,sessionId:'same'};
    await expect(listVisibleSessions(client([row,row]))).rejects.toThrow('sessionId');
    await expect(listVisibleSessions(client([{...row,sessionId:null}]))).rejects.toThrow('sessionId');
  });
});
