import { writeFile } from 'node:fs/promises';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { connect, initialize, invokeExternal } from './official-mcp.mjs';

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
    if (result.boardId !== values.board || !Number.isInteger(img?.byteLength) ||
        img.byteLength < 1 || img.byteLength > 4 * 1024 * 1024 ||
        typeof img.base64 !== 'string' || img.base64.length !== 4 * Math.ceil(img.byteLength / 3)) {
      throw Error('截图返回的板身份、大小或编码异常');
    }
    const bytes = Buffer.from(img.base64, 'base64');
    const ext = path.extname(values.out).toLowerCase();
    const png = img.mimeType === 'image/png' && ext === '.png' && bytes.subarray(0, 8).equals(Buffer.from('89504e470d0a1a0a', 'hex'));
    const jpeg = img.mimeType === 'image/jpeg' && ['.jpg', '.jpeg'].includes(ext) && bytes.readUInt16BE(0) === 0xffd8;
    if (bytes.length !== img.byteLength || (!png && !jpeg)) throw Error('文件后缀、图像格式或数据与宿主返回值不符：' + img.mimeType);
    const file = path.resolve(values.out);
    await writeFile(file, bytes, { flag: 'wx' });
    console.log(JSON.stringify({ file, boardId: result.boardId, region: result.region, byteLength: bytes.length, mimeType: img.mimeType }));
  } finally { await client.close(); }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
