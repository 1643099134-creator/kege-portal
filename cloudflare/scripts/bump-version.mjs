// 部署前自动把页面引用的 portal-compat.js 版本号替换为构建时间戳。
// 解决手工 ?v=N 忘记递增导致客户端跑旧版同步桥的问题（历史上有真实数据风险）。
// 用法：node scripts/bump-version.mjs（npm run deploy 已自动串联）
import { readFileSync, writeFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const stamp = String(Date.now());
const files = ['index.html'];

for (const f of files) {
  const p = join(root, 'public', f);
  let html = readFileSync(p, 'utf8');
  const re = /(portal-compat\.js\?v=)(\d+)/g;
  if (!re.test(html)) {
    console.warn(`[bump-version] ${f} 中未找到 portal-compat.js?v= 引用，跳过`);
    continue;
  }
  html = html.replace(re, `$1${stamp}`);
  writeFileSync(p, html);
  console.log(`[bump-version] ${f} -> portal-compat.js?v=${stamp}`);
}
