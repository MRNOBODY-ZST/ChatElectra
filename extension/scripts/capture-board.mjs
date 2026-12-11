import { writeFile } from 'node:fs/promises';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { connect, initialize, invokeExternal } from './official-mcp.mjs';
import { decodeBoardImage } from './board-view.mjs';

const usage = 'node extension/scripts/capture-board.mjs --session <id> --board <uuid> --out <image.png> [--region "left,bottom,right,top"] [--cli <lceda-pro>]';

async function main() {
  const { values } = parseArgs({ options: {
    session: { type: 'string' }, board: { type: 'string' }, out: { type: 'string' },
    region: { type: 'string' }, cli: { type: 'string', default: 'lceda-pro' },
    help: { type: 'boolean', short: 'h' },
  } });
  if (values.help) { console.log(usage); return; }
  if (![values.session, values.board, values.out].every(v => v?.trim())) throw Error(usage);
  let region;
  if (values.region !== undefined) {
    const parts = values.region.split(',');
    const [left, bottom, right, top] = parts.map(Number);
    if (parts.length !== 4 || parts.some(x => !x.trim() || !Number.isFinite(Number(x))) || left >= right || bottom >= top) {
      throw Error('--region 使用 mil 工程坐标，顺序为 left,bottom,right,top，区域须有正面积');
    }
    region = { left, right, top, bottom };
  }
  const timeout = 45000;
  const client = connect(values.cli, timeout);
  try {
    await initialize(client, 'chatelectra-capture');
    const result = await invokeExternal(client, values.session, timeout,
      'return await external.chatElectra.captureBoard(__CLI__.args);', { boardId: values.board, region });
    const img = result.image;
    const bytes = decodeBoardImage(result, values.board);
    const ext = path.extname(values.out).toLowerCase();
    if (!(img.mimeType === 'image/png' ? ext === '.png' : ['.jpg', '.jpeg'].includes(ext)))
      throw Error('文件后缀与宿主返回的截图格式不符：' + img.mimeType);
    const file = path.resolve(values.out);
    await writeFile(file, bytes, { flag: 'wx' });
    console.log(JSON.stringify({ file, boardId: result.boardId, region: result.region, byteLength: bytes.length, mimeType: img.mimeType }));
  } finally { await client.close(); }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
