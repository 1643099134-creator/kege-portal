// 把 数据备份/materials_*.zip 里的资料导入运行中的 kege-portal（本地 dev 或线上 Pages）
// 用法:
//   本地: node scripts/import-materials.mjs [zip路径] http://127.0.0.1:8799
//   线上: node scripts/import-materials.mjs [zip路径] https://<你的pages域名>
// 环境变量: ADMIN_PASSWORD（必填；本地 dev 为 admin123，线上用真实密码）
// 原理：zip 内文件名即 "<material_id>__<safe_name>"，原件走 /materials/upload，
//       *.preview.pdf 走管理员端点 /materials/{id}/preview-file 登记为在线预览副本。
import { readFileSync } from 'node:fs';
import { resolve, dirname, basename } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { inflateRawSync } = require('node:zlib');

const __dir = dirname(fileURLToPath(import.meta.url));
const zipPath = process.argv[2] || resolve(__dir, '../../数据备份/materials_20260906_121508.zip');
const BASE = (process.argv[3] || 'http://127.0.0.1:8799').replace(/\/$/, '');
const API = BASE + '/api/v1';
// 修复(2026-09)：不再硬编码密码，未设置环境变量时给出明确提示后退出
const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD;
if (!ADMIN_PASSWORD) {
  console.error('缺少环境变量 ADMIN_PASSWORD（本地 dev 可设为 admin123）');
  process.exit(1);
}

function readZip(buf) {
  let eocd = -1;
  for (let i = buf.length - 22; i >= 0; i--) {
    if (buf.readUInt32LE(i) === 0x06054b50) { eocd = i; break; }
  }
  if (eocd < 0) throw new Error('不是合法 zip（未找到 EOCD）');
  const count = buf.readUInt16LE(eocd + 10);
  let off = buf.readUInt32LE(eocd + 16);
  const entries = [];
  for (let n = 0; n < count; n++) {
    if (buf.readUInt32LE(off) !== 0x02014b50) break;
    const method = buf.readUInt16LE(off + 10);
    const compSize = buf.readUInt32LE(off + 20);
    const nameLen = buf.readUInt16LE(off + 28);
    const extraLen = buf.readUInt16LE(off + 30);
    const commentLen = buf.readUInt16LE(off + 32);
    const localOff = buf.readUInt32LE(off + 42);
    const name = buf.slice(off + 46, off + 46 + nameLen).toString('utf8');
    const lNameLen = buf.readUInt16LE(localOff + 26);
    const lExtraLen = buf.readUInt16LE(localOff + 28);
    const dataStart = localOff + 30 + lNameLen + lExtraLen;
    const raw = buf.slice(dataStart, dataStart + compSize);
    entries.push({ name, data: method === 0 ? raw : inflateRawSync(raw) });
    off += 46 + nameLen + extraLen + commentLen;
  }
  return entries;
}

const files = readZip(readFileSync(zipPath));
const originals = files.filter((f) => !f.name.endsWith('.preview.pdf'));
const previews = new Map(
  files.filter((f) => f.name.endsWith('.preview.pdf'))
    .map((f) => [basename(f.name).slice(0, -'.preview.pdf'.length), f.data])
);
console.log(`zip: ${originals.length} 份原件, ${previews.size} 份 PDF 预览副本`);

const login = await (await fetch(API + '/auth/login', {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ password: ADMIN_PASSWORD }),
})).json();
if (login.code !== 0) throw new Error('登录失败: ' + login.msg);
const AH = { Authorization: 'Bearer ' + login.data.access_token };

// 已有资料 id 集合（幂等判断用）
const bundle = await (await fetch(API + '/materials/bundle')).json();
const existing = new Map((bundle.data?.materials || []).map((m) => [m.id, m]));

let uploaded = 0, dedup = 0, linked = 0;
for (const f of originals) {
  const stored = basename(f.name);
  const mid = stored.slice(0, 20);
  // 真实展示名优先用 DB 里已导入的种子记录
  const realName = existing.get(mid)?.name || stored.replace(/^[0-9a-f]{20}__/, '');

  const fd = new FormData();
  fd.append('file', new File([f.data], realName));
  fd.append('category', existing.get(mid)?.category || '其他');
  const headers = { ...AH };
  if (existing.has(mid)) {
    fd.append('migrate_id', mid); // 迁移模式：保留原 id，文件字节写入 R2
    dedup++;
  } else {
    uploaded++;
  }
  const r = await (await fetch(API + '/materials/upload', { method: 'POST', body: fd, headers })).json();
  if (r.code !== 0) { console.warn('上传失败', realName, r.msg); uploaded--; continue; }

  const pv = previews.get(stored);
  if (pv) {
    const pfd = new FormData();
    pfd.append('file', new File([pv], 'preview.pdf', { type: 'application/pdf' }));
    const lr = await (await fetch(`${API}/materials/${r.data.id}/preview-file`, {
      method: 'PUT', headers: AH, body: pfd,
    })).json();
    if (lr.code === 0) linked++;
    else console.warn('预览登记失败', realName, lr.msg);
  }
}
console.log(`完成：新上传 ${uploaded}，幂等命中 ${dedup}，预览副本登记 ${linked}`);
