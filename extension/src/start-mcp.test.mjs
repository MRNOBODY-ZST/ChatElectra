import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { serviceCommand } from '../scripts/start-mcp.mjs';

const launcher = fileURLToPath(new URL('../scripts/start-mcp.mjs',import.meta.url));
const online = ['.agents/skills/chatelectra-agent/scripts/server.py'];
const legacy = ['companion/online_mcp.py','--board-only'];
const official = ['--mcp','stdio'];

describe('checkout MCP launcher', () => {
  let directory;
  beforeEach(() => { directory = mkdtempSync(join(tmpdir(),'ChatElectra MCP ')); });
  afterEach(() => {
    vi.unstubAllEnvs();
    rmSync(directory,{force:true,recursive:true});
  });

  it('honours interpreter and official CLI overrides independently for all configured services', () => {
    vi.stubEnv('CHATELECTRA_PYTHON','custom python');
    vi.stubEnv('CHATELECTRA_LCEDA_CLI','custom CLI');
    expect(serviceCommand(official)).toBe('custom CLI');
    for (const args of [online,legacy,['companion/workbench_mcp.py'],['knowledge/mcp_server.py']]) {
      expect(serviceCommand(args)).toBe('custom python');
    }
  });

  it('retains python on Windows and uses python3 on macOS only if python is unavailable', () => {
    vi.stubEnv('CHATELECTRA_PYTHON',undefined);
    vi.stubEnv('PATH',directory);
    expect(serviceCommand(online,'win32')).toBe('python');
    expect(serviceCommand(online,'darwin')).toBe('python3');
    writeFileSync(join(directory,'python'),'',{mode:0o755});
    expect(serviceCommand(online,'darwin')).toBe('python');
  });

  it('rejects unexpected programs and modified startup arguments', () => {
    for (const args of [[],['--mcp'],['--mcp','http'],['other.py'],[legacy[0]],
      [...online,'--hub','0'],[...online,'--board-only'],[...legacy,'--other'],['companion/workbench_mcp.py','--bind-fixture','other']]) {
      expect(()=>serviceCommand(args)).toThrow('Unknown');
    }
  });

  it.skipIf(process.platform==='win32')('passes through arguments, binary stdio, EOF and the child exit code', () => {
    const fake = join(directory,'test service');
    writeFileSync(fake,`#!/usr/bin/env node
      process.stderr.write(JSON.stringify(process.argv.slice(2)));
      process.stdin.pipe(process.stdout);
      process.exitCode = 23;
    `,{mode:0o755});
    for (const args of [online,legacy,official]) {
      const input = Buffer.from('{"id":1,"params":"中文"}\r\n');
      const result = spawnSync(process.execPath,[launcher,...args],{input,timeout:5000,
        env:{...process.env,CHATELECTRA_LCEDA_CLI:fake,CHATELECTRA_PYTHON:fake}});
      expect(result.status).toBe(23);
      expect(result.stdout).toEqual(input);
      expect(JSON.parse(result.stderr)).toEqual(args);
    }
  });

  it.skipIf(process.platform==='win32')('forwards termination even with the original input still open', async () => {
    const fake = join(directory,'signal service');
    writeFileSync(fake,`#!/usr/bin/env node
      process.on('SIGTERM',()=>process.exit(24));
      process.stdin.resume();
      console.log('ready');
    `,{mode:0o755});
    const proc = spawn(process.execPath,[launcher,...online],{env:{...process.env,CHATELECTRA_PYTHON:fake}});
    try {
      const signal = AbortSignal.timeout(4000);
      await once(proc.stdout,'data',{signal});
      const closed = once(proc,'close',{signal});
      proc.kill('SIGTERM');
      expect(await closed).toEqual([24,null]);
    } finally {
      proc.stdin.end();
      if (proc.exitCode===null) proc.kill('SIGKILL');
    }
  });
});
