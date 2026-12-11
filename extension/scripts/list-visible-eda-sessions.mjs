import { pathToFileURL } from 'node:url';
import { connect, initialize, parseToolReply } from './official-mcp.mjs';

export async function listVisibleSessions(client) {
  const reply = await client.request('tools/call', {
    name: 'lceda-pro.call', arguments: { path: 'session.list', input: {} },
  });
  const result = parseToolReply(reply);
  if (result?.ok !== true || result.path !== 'session.list' || !Array.isArray(result.data)) {
    throw new Error('官方 MCP 返回的会话列表格式无效。');
  }
  const sessions = [];
  const seen = new Set();
  for (const row of result.data) {
    if (row?.status !== 'alive' || row.headless !== false) continue;
    if (typeof row.sessionId !== 'string' || !row.sessionId.trim() || seen.has(row.sessionId)) {
      throw new Error('可见 EDA 会话缺少唯一的 sessionId。');
    }
    seen.add(row.sessionId);
    sessions.push({
      session: row.sessionId,
      projectPath: typeof row.path === 'string' && row.path.trim() ? row.path : null,
      title: typeof row.title === 'string' && row.title.trim() ? row.title : null,
    });
  }
  return {sessions};
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const client = connect('lceda-pro', 15_000);
  try {
    await initialize(client, 'chatelectra-visible-eda-sessions');
    console.log(JSON.stringify(await listVisibleSessions(client)));
  } finally {
    await client.close();
  }
}
