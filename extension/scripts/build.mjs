import { chmod, mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';
import JSZip from 'jszip';

const root = fileURLToPath(new URL('../', import.meta.url));
let manifestText = await readFile(path.join(root, 'extension.json'), 'utf8');
const manifest = JSON.parse(manifestText);
const pkg = JSON.parse(await readFile(path.join(root, 'package.json'), 'utf8'));
if (pkg.name !== manifest.name || pkg.version !== manifest.version) {
  throw new Error('package.json and extension.json must identify the same package');
}
const agent = process.argv.includes('--agent');
const profile = agent ? await (await import('./agent-profile.mjs')).agentProfile(root, manifest) : {};
if (agent) manifestText = JSON.stringify(manifest,null,2);
// LCEDA loads this exact global and resolves manifest.entry without the .js suffix.
const compiled = await build({
  absWorkingDir: root,
  ...profile,
  entryPoints: [agent ? 'src/agent.ts' : 'src/index.ts'],
  bundle: true,
  write: false,
  minify: false,
  format: 'iife',
  platform: 'browser',
  globalName: 'edaEsbuildExportName',
  target: 'es2022'
});
const archive = new JSZip();
// Stamp entries consistently so an identical source and lockfile produce the same artifact.
const options = { date: new Date('2026-01-01T00:00:00Z'), createFolders: false };
// Match the shipped Windows manifest byte-for-byte even in a Git LF checkout.
archive.file('extension.json', manifestText.replace(/\r\n|\r|\n/g, '\r\n'), options);
archive.file(manifest.entry.replace(/^\.\//, '') + '.js', compiled.outputFiles[0].contents, options);
for (const notice of ['js-sha256-LICENSE.txt','fflate-LICENSE.txt']) {
  const license = await readFile(path.join(root,'notices',notice),'utf8');
  archive.file('notices/'+notice,license.replace(/\r\n?/g,'\n'),options);
}
if (agent) archive.file('notices/pro-api-types-LICENSE.txt', await readFile(path.join(root,'node_modules/@jlceda/pro-api-types/LICENSE')), options);
const name = `${manifest.name}-${manifest.version}${agent ? '-private' : ''}.eext`;
await mkdir(path.join(root, 'build'), { recursive: true });
const output = path.join(root, 'build', name);
if (agent) {
  // Rebuilds can overwrite a package created before we set a private mode.
  try { await chmod(output, 0o600); } catch (error) { if (error.code !== 'ENOENT') throw error; }
}
await writeFile(output, await archive.generateAsync({
  type: 'nodebuffer', compression: 'DEFLATE', compressionOptions: { level: 9 }
}), agent ? {mode: 0o600} : undefined);
console.log(output);
