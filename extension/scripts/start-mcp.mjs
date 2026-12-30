import { spawn } from 'node:child_process';
import { accessSync, constants, statSync } from 'node:fs';
import { constants as os } from 'node:os';
import { delimiter, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { resolveCli } from './official-mcp.mjs';

const services = [
  ['--mcp', 'stdio'],
  ['knowledge/mcp_server.py'],
  ['companion/workbench_mcp.py'],
  ['.agents/skills/chatelectra-agent/scripts/server.py'],
  // Previous checkouts and manual clients can still start the pairing server.
  ['companion/online_mcp.py', '--board-only'],
];

function hasPython() {
  return (process.env.PATH ?? '').split(delimiter).some(dir => {
    const file = join(dir, 'python');
    try {
      accessSync(file, constants.X_OK);
      return statSync(file).isFile();
    } catch { return false; }
  });
}

export function serviceCommand(args, platform = process.platform) {
  if (!services.some(s => s.length === args.length && s.every((v,i) => v === args[i]))) {
    throw Error('Unknown ChatElectra stdio service or arguments');
  }
  if (args[0] === '--mcp') return resolveCli('lceda-pro', platform);
  return process.env.CHATELECTRA_PYTHON || (platform === 'darwin' && !hasPython() ? 'python3' : 'python');
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const args = process.argv.slice(2);
  // Inherit the original descriptors. No encoding, framing, or stdout logs.
  const child = spawn(serviceCommand(args), args, {
    cwd: fileURLToPath(new URL('../../', import.meta.url)), stdio: 'inherit', windowsHide: true,
  });
  for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) {
    process.once(signal, () => {
      child.kill(signal);
      setTimeout(() => child.kill('SIGKILL'), 2000).unref();
    });
  }
  child.once('error', error => {
    console.error(error.message);
    process.exitCode = 1;
  });
  child.once('exit', (code, signal) => {
    process.exitCode = code ?? 128 + (os.signals[signal] ?? 0);
  });
}
