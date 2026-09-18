// 预览补转工具：把线上「无 PDF 副本」的 Office 文件，用本机 Docker 的 LibreOffice 转成 PDF 并登记
// 依赖：本机 kege-api 容器在跑（docker exec soffice）
// 用法:
//   补转全部缺失:  node scripts/backfill-preview.mjs <baseURL>
//   只补某一份:    node scripts/backfill-preview.mjs https://kege-portal.pages.dev <material_id>
// 环境变量: ADMIN_PASSWORD（必填，不设默认值——防止误用生产密码的硬编码）
import { mkdtempSync, writeFileSync, readFileSync, existsSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, basename } from 'node:path';
import { execFileSync } from 'node:child_process';

// 修复(2026-09)：移除默认生产 URL 与默认密码（此前不带参数运行即对生产登录并上传）
if (!process.argv[2]) {
  console.error('用法: node scripts/backfill-preview.mjs <baseURL> [material_id]');
  console.error('并设置环境变量 ADMIN_PASSWORD（例: $env:ADMIN_PASSWORD="..." 后运行）');
  process.exit(1);
}
const BASE = process.argv[2].replace(/\/$/, '');
const ONLY = process.argv[3] || null;
const API = BASE + '/api/v1';
const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD;
if (!ADMIN_PASSWORD) {
  console.error('缺少环境变量 ADMIN_PASSWORD，拒绝运行（不再提供默认密码）');
  process.exit(1);
}
const CONTAINER = process.env.API_CONTAINER || 'kege-api';
const OFFICE = new Set(['doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx']);

async function convertViaDocker(inputPath, outDir) {
  const name = basename(inputPath);
  const inContainer = `/tmp/bp_${Date.now()}_${name}`;
  execFileSync('docker', ['cp', inputPath, `${CONTAINER}:${inContainer}`]);
  execFileSync('docker', ['exec', CONTAINER, 'bash', '-lc',
    `mkdir -p /tmp/bpout && soffice --headless --convert-to pdf --outdir /tmp/bpout ${inContainer}`]);
  // 产物名 = 容器内输入文件名换 .pdf 后缀（含 bp_时间戳 前缀）
  const pdfName = basename(inContainer).replace(/\.[^.]+$/, '.pdf');
  const localPdf = join(outDir, name.replace(/\.[^.]+$/, '.pdf'));
  execFileSync('docker', ['cp', `${CONTAINER}:/tmp/bpout/${pdfName}`, localPdf]);
  execFileSync('docker', ['exec', CONTAINER, 'bash', '-lc', `rm -f ${inContainer} /tmp/bpout/${pdfName}`]);
  return localPdf;
}

const login = await (await fetch(API + '/auth/login', {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ password: ADMIN_PASSWORD }),
})).json();
if (login.code !== 0) throw new Error('登录失败: ' + login.msg);
const AH = { Authorization: 'Bearer ' + login.data.access_token };

// Docker 预检：本机容器不在时静默跳过（定时任务场景下等下一轮）
try {
  execFileSync('docker', ['info'], { stdio: 'pipe' });
} catch {
  console.log(`[${new Date().toISOString()}] Docker 未运行，本轮跳过（待容器可用后自动补转）`);
  process.exit(0);
}

const bundle = await (await fetch(API + '/materials/bundle')).json();
// 目标：所有无 PDF 副本的可转换 Office 文件（包括超出微软查看器大小限制的）
const targets = bundle.data.materials.filter(
  (m) => OFFICE.has(m.ext) && !m.original_kind && (!ONLY || m.id === ONLY)
);
console.log(`[${new Date().toISOString()}] 待补转：${targets.length} 份`);

const tmp = mkdtempSync(join(tmpdir(), 'bp-'));
let okCount = 0, failCount = 0;
for (const m of targets) {
  try {
    // 下载原件（original_url 为无参数直链）
    const dl = await fetch(BASE + m.original_url);
    if (!dl.ok) throw new Error('下载失败 ' + dl.status);
    const buf = Buffer.from(await dl.arrayBuffer());
    const inputPath = join(tmp, m.id + '.' + m.ext);
    writeFileSync(inputPath, buf);
    // 转换
    const pdfPath = await convertViaDocker(inputPath, tmp);
    if (!existsSync(pdfPath)) throw new Error('未产出 PDF');
    const pdfBuf = readFileSync(pdfPath);
    // 登记预览副本
    const fd = new FormData();
    fd.append('file', new File([pdfBuf], 'preview.pdf', { type: 'application/pdf' }));
    const up = await (await fetch(`${API}/materials/${m.id}/preview-file`, {
      method: 'PUT', headers: AH, body: fd,
    })).json();
    if (up.code !== 0) throw new Error('登记失败 ' + up.msg);
    console.log(`  ✓ ${m.name}  (${(pdfBuf.length / 1024).toFixed(0)}KB PDF)`);
    okCount++;
  } catch (e) {
    console.warn(`  ✗ ${m.name}: ${e.message}`);
    failCount++;
  }
}
rmSync(tmp, { recursive: true, force: true });
console.log(`\n完成：成功 ${okCount}，失败 ${failCount}`);
