import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { createInterface } from 'node:readline';
import { once } from 'node:events';

export function resolveCli(executable, platform = process.platform, exists = existsSync) {
  if (executable !== 'lceda-pro') return executable;
  if (process.env.CHATELECTRA_LCEDA_CLI) return process.env.CHATELECTRA_LCEDA_CLI;
  const mac = '/Applications/嘉立创EDA(专业版).app/Contents/MacOS/LCEDA-Pro';
  return platform === 'darwin' && exists(mac) ? mac : executable;
}

// MCP stdio uses one JSON-RPC message per line. The Windows CLI also emits blank lines.
export function connect(executable, timeout) {
  const command = resolveCli(executable);
  const child = spawn(command, ['--mcp', 'stdio'], { windowsHide: true, stdio: 'pipe' });
  const input = createInterface({ input: child.stdout, crlfDelay: Infinity });
  const pending = new Map();
  let nextId = 1;
  let failure;
  let stderr = '';

  function fail(error) {
    failure ??= error;
    for (const item of pending.values()) {
      clearTimeout(item.timer);
      item.reject(failure);
    }
    pending.clear();
  }

  function send(message) {
    child.stdin.write(JSON.stringify({ jsonrpc: '2.0', ...message }) + '\n');
  }

  child.stderr.setEncoding('utf8');
  child.stderr.on('data', chunk => { stderr = (stderr + chunk).slice(-1200); });
  child.on('error', fail);
  child.stdin.on('error', fail);
  child.on('close', (code, signal) => {
    fail(new Error(`MCP 子进程退出（${signal ?? code}）${stderr.trim() ? ' ' + stderr.trim() : ''}`));
  });
  input.on('line', line => {
    if (!line.trim()) return;
    let packet;
    try {
      packet = JSON.parse(line);
      if (packet?.jsonrpc !== '2.0') throw new Error('JSON-RPC 版本无效');
    } catch (error) {
      fail(new Error('MCP 标准输出不是有效的协议消息。' + error.message));
      return;
    }
    if (packet.method) {
      if (packet.id !== undefined) {
        send(packet.method === 'ping' ? { id: packet.id, result: {} } :
          { id: packet.id, error: { code: -32601, message: 'Unsupported client method' } });
      }
      return;
    }
    const item = pending.get(packet.id);
    if (!item) return;
    pending.delete(packet.id);
    clearTimeout(item.timer);
    if (packet.error) item.reject(new Error(`MCP ${packet.error.code} ${packet.error.message}`));
    else if (!('result' in packet)) item.reject(new Error('MCP 响应缺少 result'));
    else item.resolve(packet.result);
  });

  function request(method, params) {
    if (failure) return Promise.reject(failure);
    const id = nextId++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(new Error(`${method} 超过 ${timeout} ms 请求预算`));
      }, timeout);
      pending.set(id, { timer, resolve, reject });
      send({ id, method, params });
    });
  }

  async function close() {
    if (child.exitCode !== null || child.signalCode !== null || !child.pid) return;
    const closed = once(child, 'close').catch(() => {});
    const timer = setTimeout(() => child.kill(), 600);
    child.stdin.end();
    try { await closed; } finally { clearTimeout(timer); }
  }

  return { request, initialized: () => send({ method: 'notifications/initialized' }), close };
}

export function parseToolReply(reply) {
  const text = reply.content?.find(part => part.type === 'text')?.text;
  if (typeof text !== 'string') throw new Error('MCP 工具响应缺少文本结果');
  let result;
  try { result = JSON.parse(text); } catch { throw new Error('MCP 工具响应缺少 JSON 结果'); }
  if (reply.isError || result?.ok === false) {
    throw new Error(`${result?.error?.code ?? 'TOOL_ERROR'} ${result?.error?.message ?? text.slice(0,500)}`);
  }
  return result;
}

export async function initialize(client, name) {
  const server = await client.request('initialize', {
    protocolVersion: '2025-06-18', clientInfo: { name, version: '1' }, capabilities: {},
  });
  if (server.protocolVersion !== '2025-06-18' || !server.capabilities?.tools) {
    throw new Error('宿主没有协商预期的 MCP 2025-06-18 工具协议');
  }
  client.initialized();
  return server;
}

export async function invokeExternal(client, session, timeout, code, args = {}) {
  const reply = await client.request('tools/call', {
    name: 'lceda-pro.call', arguments: { path: 'invoke', input: { session, code, args, timeout } },
  });
  const result = parseToolReply(reply);
  if (result?.ok !== true || result.path !== 'invoke' || !result.data) {
    throw new Error('宿主执行结果缺少 invoke 成功标记或业务返回值');
  }
  return result.data;
}
