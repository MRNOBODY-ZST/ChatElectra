import { connect, initialize, invokeExternal, parseToolReply } from './official-mcp.mjs';
import { parseArgs } from 'node:util';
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
    const server = await stage('initialize', () => initialize(client, 'chatelectra-smoke'));
    report.server = { ...server.serverInfo, protocolVersion: server.protocolVersion };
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
    report.transportReady = true;

    const invoke = (code, args) => invokeExternal(client, settings.session, settings.timeout, code, args);
    const info = await stage('bridgeInfo', () => invoke('return await external.chatElectra.bridgeInfo();'));
    if (info.name !== 'ChatElectra' || info.protocolVersion !== 1 || !info.version || !Array.isArray(info.tools)) {
      throw new Error('bridgeInfo 与 ChatElectra 协议 v1 不符');
    }
    report.bridge = { name: info.name, version: info.version, protocolVersion: info.protocolVersion, hostVersion: info.hostVersion };
    if (settings.mode === 'bridge') return;
    const board = await stage('inspectBoard', () => invoke(
      'return await external.chatElectra.inspectBoard(__CLI__.args);',
      { limit: 1, ...(settings.board && { boardId: settings.board }) },
    ).catch(error => {
      if (/\[NO_ACTIVE_PCB\]/.test(error.message)) report.board = { status: 'NO_ACTIVE_PCB' };
      throw error;
    }));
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
