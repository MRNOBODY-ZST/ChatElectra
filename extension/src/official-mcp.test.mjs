import { afterEach, describe, expect, it, vi } from 'vitest';
import { invokeExternal, negotiateTools, resolveCli } from '../scripts/official-mcp.mjs';

describe('official MCP executable discovery', () => {
  afterEach(() => vi.unstubAllEnvs());

  it('respects explicit paths and the environment override before testing the application bundle', () => {
    const exists = vi.fn(() => true);
    vi.stubEnv('CHATELECTRA_LCEDA_CLI', '/opt/tool');
    expect(resolveCli('/local/cli', 'darwin', exists)).toBe('/local/cli');
    expect(resolveCli('lceda-pro', 'darwin', exists)).toBe('/opt/tool');
    expect(exists).not.toHaveBeenCalled();
  });

  it('finds the macOS app only when installed and preserves PATH resolution otherwise', () => {
    vi.stubEnv('CHATELECTRA_LCEDA_CLI', undefined);
    const binary = '/Applications/嘉立创EDA(专业版).app/Contents/MacOS/LCEDA-Pro';
    const exists = vi.fn(p => p === binary);
    for (const platform of ['win32', 'linux']) expect(resolveCli('lceda-pro', platform, exists)).toBe('lceda-pro');
    expect(exists).not.toHaveBeenCalled();
    expect(resolveCli('lceda-pro', 'darwin', exists)).toBe(binary);
    expect(resolveCli('lceda-pro', 'darwin', () => false)).toBe('lceda-pro');
  });
});

describe('case-sensitive official MCP tool names', () => {
  it.each(['LCEDA-Pro','lceda-pro'])('uses the advertised %s namespace and reads paginated tools once', async prefix => {
    const first = {tools:[{name:prefix+'.help'}],nextCursor:'page-2'};
    const second = {tools:[{name:prefix+'.call'},{name:prefix+'.discover'}]};
    const send = vi.fn(async (method,params) => {
      if (method === 'tools/list') return params.cursor ? second : first;
      return {content:[{type:'text',text:JSON.stringify({ok:true,path:'invoke',data:{ok:true}})}]};
    });
    const client = negotiateTools(send);
    expect(await invokeExternal(client,'test',123,'return 1')).toEqual({ok:true});
    expect(await client.listTools()).toEqual([...first.tools,...second.tools]);
    await client.request('tools/call',{name:'lceda-pro.help',arguments:{path:'invoke'}});
    expect(send.mock.calls).toEqual([
      ['tools/list',{}], ['tools/list',{cursor:'page-2'}],
      ['tools/call',{name:prefix+'.call',arguments:{path:'invoke',input:{session:'test',timeout:123,code:'return 1',args:{}}}}],
      ['tools/call',{name:prefix+'.help',arguments:{path:'invoke'}}]
    ]);
  });

  it('prevents dispatch if names or cursors are ambiguous and never retries a tool call', async () => {
    for (const page of [{tools:[]},{tools:[{name:'LCEDA-Pro.call'},{name:'lceda-pro.call'}]},
      {tools:[],nextCursor:'again'},{tools:[{}]}]) {
      const send = vi.fn(async () => page);
      await expect(invokeExternal(negotiateTools(send),'test',123,'return 1')).rejects.toThrow();
      expect(send.mock.calls.every(([method])=>method==='tools/list')).toBe(true);
    }
    const send = vi.fn().mockResolvedValueOnce({tools:[{name:'LCEDA-Pro.call'}]}).mockRejectedValueOnce(Error('lost'));
    await expect(invokeExternal(negotiateTools(send),'test',123,'return 1')).rejects.toThrow('lost');
    expect(send).toHaveBeenCalledTimes(2);
  });
});
