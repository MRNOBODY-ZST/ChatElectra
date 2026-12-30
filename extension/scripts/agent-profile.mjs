import ts from 'typescript';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { randomBytes } from 'node:crypto';
import { homedir } from 'node:os';
import path from 'node:path';

export async function agentProfile(root, manifest) {
  const sdk = path.join(root, 'node_modules/@jlceda/pro-api-types');
  const file = ts.createSourceFile('index.d.ts', await readFile(path.join(sdk,'index.d.ts'),'utf8'),
    ts.ScriptTarget.Latest, true);
  const classes = new Map();
  function visit(node) {
    if (ts.isClassDeclaration(node) && node.name) classes.set(node.name.text,node);
    else ts.forEachChild(node,visit);
  }
  visit(file);
  const catalog = {};
  const modules = new Set();
  for (const prop of classes.get('EDA').members) {
    if (!ts.isPropertyDeclaration(prop) || !prop.name.getText().includes('_')) continue;
    const module = prop.name.getText();
    modules.add(module);
    let cls = classes.get(prop.type.getText());
    if (!cls) throw Error('Unknown SDK module '+module);
    while (cls) {
      for (const m of cls.members) {
        if (!ts.isMethodDeclaration(m) || !ts.isIdentifier(m.name) ||
            m.modifiers?.some(mod => ['private','protected','static'].includes(mod.getText())) ||
            ts.getJSDocTags(m).some(tag=>tag.tagName.text==='internal')) continue;
        const signature = m.getText().replace(/\s+/g,' ').replace(/^public /,'');
        const doc = m.jsDoc?.[0]?.comment;
        const params = m.parameters;
        const row = {
          signature, summary: typeof doc==='string' ? doc.split('\n')[0] : '',
          min:params.filter(p=>!p.questionToken && !p.dotDotDotToken && !p.initializer).length,
          max:params.some(p=>p.dotDotDotToken) ? null : params.length,
          callbacks:params.flatMap((p,i)=>p.type?.getText().includes('=>') ? [i] : [])
        };
        (catalog[module+'.'+m.name.text] ??= []).push(row);
      }
      const base = cls.heritageClauses?.find(h=>h.token===ts.SyntaxKind.ExtendsKeyword);
      cls = base && classes.get(base.types[0].expression.getText());
    }
  }
  const version = JSON.parse(await readFile(path.join(sdk,'package.json'),'utf8')).version;
  await mkdir(path.join(root,'build'),{recursive:true});
  await writeFile(path.join(root,'build','pro-api-catalog.json'),JSON.stringify({version,catalog},null,2));
  console.log('SDK',version,modules.size,'modules',Object.keys(catalog).length,'paths');
  const dir = path.join(homedir(),'.chatelectra');
  await mkdir(dir,{recursive:true,mode:0o700});
  const keyPath = path.join(dir,'agent.key');
  try { await writeFile(keyPath,randomBytes(32).toString('hex'),{flag:'wx',mode:0o600}); }
  catch (e) { if (e.code!=='EEXIST') throw e; }
  const key = await readFile(keyPath,'utf8');
  if (!/^[a-f0-9]{64}$/.test(key)) throw Error('Invalid local agent key');
  manifest.displayName = 'ChatElectra 本机 Agent';
  manifest.description = '本机 MCP 自动连接与专业版 API 目录。仅限本机使用。';
  manifest.version = '0.16.2';
  const menus = ['home','pcb','sch'].map(view=>[view,[{
    id:'ce'+view,title:'ChatElectra',menuItems:[
      ['showStatus','桥接状态'],['pairReadOnly','本窗口仅限只读'],
      ['pairWrites','允许本次连接操作工程'],
      ['allowAlways','始终允许本机 Agent 操作工程…'],
      ['revokeAlways','撤销始终允许并切换为只读'],
      ['disconnectOnline','断开本机 MCP'],
      ...(view==='pcb' ? [['pinReviewSource','记录当前板为原图'],['compareReviewBoard','与原图对比']] : [])
    ].map(([registerFn,title])=>({id:'ce'+view+registerFn,title,registerFn}))
  }]]);
  manifest.headerMenus = Object.fromEntries(menus);
  return {define:{AGENT_KEY:JSON.stringify(key), SDK_VERSION:JSON.stringify(version),
    SDK_CATALOG:JSON.stringify(catalog)}, plugins:[{
      name:'agent-manifest', setup(b) {
        b.onLoad({filter:/extension\.json$/},()=>({contents:JSON.stringify(manifest),loader:'json'}));
      }
    }]};
}
