import { spawn } from 'node:child_process';
import { parseArgs } from 'node:util';
import { createInterface } from 'node:readline';
import { once } from 'node:events';
import { performance } from 'node:perf_hooks';

const usage = `验证嘉立创 EDA 官方 stdio MCP 和 ChatElectra 扩展

  node scripts/smoke-mcp.mjs [--discovery-only]
  node scripts/smoke-mcp.mjs --session <测试会话 ID> [--board <预期 PCB UUID>]
  node scripts/smoke-mcp.mjs --session <测试会话 ID> --info-only

默认仅握手、枚举工具并读取 invoke 的调用规则，不会选择编辑器会话。
传入 --session 后会调用 external.chatElectra.bridgeInfo 和 inspectBoard。
--info-only 仅核对已安装扩展，不需要打开 PCB。
--cli <路径>          可执行文件（默认 lceda-pro）
--timeout-ms <毫秒>    每个 MCP 请求的预算（默认 30000）
--help                显示帮助

标准输出为 JSON 报告。失败返回非零退出码。耗时为本地墙钟时间。`;

function options() {
  const { values } = parseArgs({
    options: {
      help: { type: 'boolean', short: 'h' },
      'discovery-only': { type: 'boolean' },
      'info-only': { type: 'boolean' },
      session: { type: 'string' },
      board: { type: 'string' },
      cli: { type: 'string', default: 'lceda-pro' },
      'timeout-ms': { type: 'string', default: '30000' },
    },
  });
  if (values.help) return { help: true };
  const timeout = Number(values['timeout-ms']);
  if (!Number.isInteger(timeout) || timeout < 1 || timeout > 86400000) {
    throw new Error('--timeout-ms 必须为 1 至 86400000 的整数');
  }
  if (values.session !== undefined && !values.session.trim()) throw new Error('--session 不能为空');
  if (values.board !== undefined && !values.board.trim()) throw new Error('--board 不能为空');
  if ((values['info-only'] || values.board) && !values.session) throw new Error('请显式提供 --session');
  if (values['info-only'] && values.board) throw new Error('--info-only 与 --board 不可同时使用');
  if (values['discovery-only'] && values.session) throw new Error('--discovery-only 与 --session 不可同时使用');
  const mode = !values.session ? 'discovery' : values['info-only'] ? 'bridge' : 'board';
  return { cli: values.cli, session: values.session, board: values.board, mode, timeout };
}

// MCP stdio uses one JSON-RPC message per line. The Windows CLI also emits blank lines.
function connect(executable, timeout) {
  const child = spawn(executable, ['--mcp', 'stdio'], { windowsHide: true, stdio: 'pipe' });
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

function parseToolReply(reply) {
  const text = reply.content?.find(part => part.type === 'text')?.text;
  if (typeof text !== 'string') throw new Error('MCP 工具响应缺少文本结果');
  let result;
  try { result = JSON.parse(text); } catch { throw new Error('MCP 工具响应缺少 JSON 结果'); }
  if (reply.isError || result?.ok === false) {
    throw new Error(`${result?.error?.code ?? 'TOOL_ERROR'} ${result?.error?.message ?? text.slice(0,500)}`);
  }
  return result;
}

async function run(settings, report) {
  const client = connect(settings.cli, settings.timeout);
  const call = async (name, args) => parseToolReply(await client.request('tools/call', { name, arguments: args }));
  async function stage(name, action) {
    const start = performance.now();
    try { return await action(); }
    catch (error) { throw new Error(`${name} — ${error.message}`, { cause: error }); }
    finally { report.milliseconds[name] = Math.round((performance.now() - start) * 10) / 10; }
  }

  try {
    const server = await stage('initialize', () => client.request('initialize', {
      protocolVersion: '2025-06-18', clientInfo: { name: 'chatelectra-smoke', version: '1' }, capabilities: {},
    }));
    if (server.protocolVersion !== '2025-06-18' || !server.capabilities?.tools) {
      throw new Error('宿主没有协商预期的 MCP 2025-06-18 工具协议');
    }
    report.server = { ...server.serverInfo, protocolVersion: server.protocolVersion };
    client.initialized();
    const tools = await stage('tools/list', async () => {
      const tools = [];
      const seen = new Set();
      let cursor;
      do {
        if (seen.has(cursor)) throw new Error('tools/list 返回重复游标');
        seen.add(cursor);
        const page = await client.request('tools/list', cursor ? { cursor } : {});
        if (!Array.isArray(page.tools)) throw new Error('tools/list 缺少 tools 数组');
        tools.push(...page.tools);
        cursor = page.nextCursor;
      } while (cursor);
      return tools;
    });
    report.tools = tools.map(tool => tool.name);
    for (const [name, keys] of [['lceda-pro.help',['path']], ['lceda-pro.call',['path','input']]]) {
      const properties = tools.find(tool => tool.name === name)?.inputSchema?.properties;
      if (!properties || !keys.every(key => key in properties)) throw new Error('缺少预期工具契约 ' + name);
    }
    const help = await stage('help.invoke', () => call('lceda-pro.help', { path: 'invoke' }));
    if (help.path !== 'invoke' || !['session','code','args'].every(key => key in (help.inputSchema?.properties ?? {}))) {
      throw new Error('invoke 缺少预期的 session/code/args 参数');
    }
    if (settings.mode === 'discovery') return;

    async function invoke(code, args = {}) {
      const result = await call('lceda-pro.call', {
        path: 'invoke',
        input: { session: settings.session, code, args, timeout: settings.timeout },
      });
      if (result?.ok !== true || result.path !== 'invoke' || !result.data) {
        throw new Error('宿主执行结果缺少 invoke 成功标记或业务返回值');
      }
      return result.data;
    }
    const info = await stage('bridgeInfo', () => invoke('return await external.chatElectra.bridgeInfo();'));
    if (info.name !== 'ChatElectra' || info.protocolVersion !== 1 || !info.version || !Array.isArray(info.tools)) {
      throw new Error('bridgeInfo 与 ChatElectra 协议 v1 不符');
    }
    report.bridge = { name: info.name, version: info.version, protocolVersion: info.protocolVersion };
    if (settings.mode === 'bridge') return;
    const board = await stage('inspectBoard', () => invoke(
      'return await external.chatElectra.inspectBoard(__CLI__.args);',
      settings.board ? { boardId: settings.board } : {},
    ));
    if (typeof board.boardId !== 'string' || !board.boardId || !Number.isInteger(board.counts?.components)) {
      throw new Error('inspectBoard 未返回有效的 PCB 身份与器件数量');
    }
    if (settings.board && board.boardId !== settings.board) throw new Error('返回的 PCB UUID 与 --board 不符');
    report.board = { boardId: board.boardId, counts: board.counts };
  } finally {
    await client.close();
  }
}

const report = { ok: false, milliseconds: {} };
const start = performance.now();
try {
  const settings = options();
  if (settings.help) console.log(usage);
  else {
    report.mode = settings.mode;
    await run(settings, report);
    report.ok = true;
  }
} catch (error) {
  report.error = error.message;
  process.exitCode = 1;
}
if (report.mode || report.error) {
  report.totalMs = Math.round((performance.now() - start) * 10) / 10;
  console.log(JSON.stringify(report, null, 2));
}
