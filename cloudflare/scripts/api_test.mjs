// 端到端 API 契约测试（对照原 FastAPI 行为 + 2026-09 安全整改回归）
// 运行前置：cd cloudflare && npm run dev（wrangler pages dev，读取 .dev.vars）
// 说明：问卷提交为 append-only（无删除 API），测试数据以 __api_test__ 标记。
// 凭证来源（修复(2026-09e 审计#3)：脚本不硬编码任何密码/口令）：
//   优先环境变量 TEST_PWD / TEST_PASSCODE，否则从 .dev.vars 读取（本地 dev 值）
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
const BASE = process.env.TEST_BASE || 'http://127.0.0.1:8799/api/v1';
const HOST = BASE.replace(/\/api\/v1$/, '');
function devVar(key) {
  try {
    const line = readFileSync(new URL('../.dev.vars', import.meta.url), 'utf8')
      .split(/\r?\n/).find((l) => l.startsWith(key + '='));
    return line ? line.slice(key.length + 1).trim() : undefined;
  } catch { return undefined; }
}
const TEST_PWD = process.env.TEST_PWD || devVar('ADMIN_PASSWORD') || '';
const TEST_PASSCODE = process.env.TEST_PASSCODE || devVar('DELETE_PASSCODE') || '';
let pass = 0, fail = 0;
const J = async (r) => ({ status: r.status, body: await r.json().catch(() => null) });

function check(name, cond, extra = '') {
  if (cond) { pass++; console.log('  PASS ' + name); }
  else { fail++; console.log('  FAIL ' + name + ' ' + extra); }
}

// 1. 登录（含限流与错误路径）
let r = await fetch(BASE + '/auth/login', {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ password: 'wrong' }),
});
let j = await J(r);
check('登录-错误密码 401/40101', j.status === 401 && j.body.code === 40101);

r = await fetch(BASE + '/auth/login', {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ password: TEST_PWD }),
});
j = await J(r);
const token = j.body?.data?.access_token;
check('登录-成功', j.status === 200 && j.body.code === 0 && !!token && j.body.data.expires_in === 86400);
const AH = { 'Content-Type': 'application/json', Authorization: 'Bearer ' + token };
const TKONLY = { Authorization: 'Bearer ' + token };  // multipart 上传用（不可手动设 Content-Type）

// 1b. 探活：密钥必须已配置（fail-closed 生效后 healthz 上报）
j = await J(await fetch(BASE + '/healthz'));
check('healthz auth_configured', j.status === 200 && j.body.auth_configured === true,
  JSON.stringify(j.body));

// 1c. 未配置密钥时的 fail-closed 属部署问题，本地 .dev.vars 已配置，无法在此模拟

// 2. dashboard
j = await J(await fetch(BASE + '/dashboard/bundle'));
check('bundle 结构', j.body.code === 0 && j.body.data.systems.groups.length === 6
  && !('tasks' in j.body.data) && !('kpis' in j.body.data)
  && typeof j.body.data.stats.new_this_month === 'number');
check('bundle item 字段', j.body.data.systems.groups[0].items[0].is_active === true
  && 'sort_order' in j.body.data.systems.groups[0].items[0]);
// 2026-09 下线：任务/KPI 功能整体移除（后台页面/路由/bundle 字段），不再测试

// 3. 鉴权矩阵（2026-09 整改回归：全部写/敏感读端点匿名必须 401）
const ANON = { 'Content-Type': 'application/json' };
const authMatrix = [
  ['POST', '/admin/systems', ANON, { group_id: 1, name: 'x' }],
  ['PATCH', '/admin/systems/999999', ANON, {}],
  ['DELETE', '/admin/systems/999999', null, null],
  ['PATCH', '/admin/groups/999999', ANON, {}],
  ['GET', '/admin/surveys', null, null],
  ['GET', '/admin/audit-logs', null, null],
  ['PATCH', '/materials/nonexistent-id', ANON, { category: 'x' }],
  // DELETE /materials/:id 已开放"删除口令"双轨：匿名无口令 → 403（不再期待 401）
  ['PUT', '/materials/nonexistent-id/preview-file', null, null],
  ['POST', '/materials/boards', ANON, { name: 'x' }],
  ['PATCH', '/materials/boards/nonexistent-id', ANON, { name: 'x' }],
  ['DELETE', '/materials/boards/nonexistent-id', null, null],
];
for (const [method, path, hdrs, body] of authMatrix) {
  const opt = { method, headers: hdrs || {} };
  if (body !== null) opt.body = JSON.stringify(body);
  j = await J(await fetch(BASE + path, opt));
  check(`鉴权矩阵 ${method} ${path} → 401`, j.status === 401 && j.body?.code === 40101,
    `http=${j.status} code=${j.body?.code}`);
}
// 匿名上传（multipart）无口令 → 403（口令已配置；双轨：管理员 JWT 或 操作口令）
const fdAnon = new FormData();
fdAnon.append('file', new File([Buffer.from('anon')], 'anon.txt'));
j = await J(await fetch(BASE + '/materials/upload', { method: 'POST', body: fdAnon }));
check('鉴权矩阵 POST /materials/upload → 403(无口令)', j.status === 403 && j.body?.code === 40301,
  `http=${j.status} code=${j.body?.code}`);

// 3b. 伪造 token 必须被拒
j = await J(await fetch(BASE + '/admin/surveys?page=1&page_size=1', { headers: { Authorization: 'Bearer bad.token.here' } }));
check('admin 坏 token 401', j.status === 401);

// 4. 系统 CRUD
j = await J(await fetch(BASE + '/admin/systems', {
  method: 'POST', headers: AH, body: JSON.stringify({ group_id: 1, name: '__测试系统__', url: 'http://x' }),
}));
const newSys = j.body.data;
check('新增系统', j.body.code === 0 && newSys.name === '__测试系统__' && newSys.sort_order === 999);
j = await J(await fetch(BASE + '/admin/systems/' + newSys.id, {
  method: 'PATCH', headers: AH, body: JSON.stringify({ is_active: false }),
}));
check('更新系统 is_active', j.body.code === 0 && j.body.data.is_active === false);
j = await J(await fetch(BASE + '/admin/systems/' + newSys.id, { method: 'DELETE', headers: AH }));
check('删除系统', j.body.code === 0 && j.body.data.deleted === newSys.id);
j = await J(await fetch(BASE + '/admin/systems/' + newSys.id, { method: 'DELETE', headers: AH }));
check('删除不存在 404/40401', j.status === 404 && j.body.code === 40401);

// 7. 分组
j = await J(await fetch(BASE + '/admin/groups/6', {
  method: 'PATCH', headers: AH, body: JSON.stringify({ subtitle: 'IM & QC' }),
}));
check('更新分组', j.body.code === 0 && j.body.data.subtitle === 'IM & QC');

// 8. 问卷
j = await J(await fetch(BASE + '/admin/surveys', {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ dept: '测试部', name: '__api_test__', a1: '答案A1', submit_date: '2026-09-08' }),
}));
check('问卷提交(公开)', j.body.code === 0 && j.body.data.id && j.body.data.submitted_at);
j = await J(await fetch(BASE + '/admin/surveys?page=1&page_size=20', { headers: AH }));
check('问卷列表', j.body.data.total >= 1 && j.body.data.items.some(s => s.answers.a1 === '答案A1'));

// 9. 审计（分页结构 + 记录存在）
j = await J(await fetch(BASE + '/admin/audit-logs?page=1&page_size=100', { headers: AH }));
check('审计日志(分页)', j.body.code === 0 && Array.isArray(j.body.data.items)
  && j.body.data.items.length >= 4 && j.body.data.items.some(r2 => r2.resource === 'system')
  && typeof j.body.data.items[0].before === 'object');
j = await J(await fetch(BASE + '/admin/audit-logs?page=0&page_size=999', { headers: AH }));
check('审计分页参数错误', j.body.code === 40001);

// 9b. 审计保留期：超过 7 天的日志在读取时被惰性清理
function seedExpiredAudit() {
  const wr = fileURLToPath(new URL('../node_modules/wrangler/bin/wrangler.js', import.meta.url));
  execFileSync(process.execPath, [
    wr, 'd1', 'execute', 'kege-portal-db', '--local',
    '--command',
    "INSERT INTO audit_log (actor,action,resource,resource_id,created_at) VALUES ('admin','TEST_EXPIRED','test','old',strftime('%Y-%m-%dT%H:%M:%fZ','now','-8 days'))",
  ], { stdio: 'pipe' });
}
seedExpiredAudit();
j = await J(await fetch(BASE + '/admin/audit-logs?page=1&page_size=200', { headers: AH }));
const auditLastPage = Math.max(1, Math.ceil((j.body.data.total || 0) / 200));
j = await J(await fetch(BASE + '/admin/audit-logs?page=' + auditLastPage + '&page_size=200', { headers: AH }));
check('审计7天自动清理', Array.isArray(j.body.data.items)
  && !j.body.data.items.some(r => r.action === 'TEST_EXPIRED'),
  `lastPage=${auditLastPage} hasExpired=${j.body.data.items.some(r => r.action === 'TEST_EXPIRED')}`);

// 10. 资料库（2026-09 整改：上传需管理员；大小限制；HTML 预览 CSP）
// 10a. 管理员上传 txt
const fd = new FormData();
fd.append('file', new File([Buffer.from('hello 资料测试')], '测试文件.txt', { type: 'text/plain' }));
fd.append('category', '测试');
j = await J(await fetch(BASE + '/materials/upload', { method: 'POST', headers: TKONLY, body: fd }));
const mat = j.body.data;
check('上传资料(管理员)', j.body.code === 0 && mat.kind === 'text' && mat.name === '测试文件.txt' && mat.addedAt,
  JSON.stringify(j.body).slice(0, 120));
j = await J(await fetch(BASE + '/materials/upload', {
  method: 'POST', headers: TKONLY,
  body: (() => { const f2 = new FormData(); f2.append('file', new File([Buffer.from('hello 资料测试')], '测试文件.txt')); f2.append('category', '测试'); return f2; })(),
}));
check('上传幂等(同名同大小)', j.body.data.id === mat.id);
j = await J(await fetch(BASE + '/materials/bundle'));
check('资料 bundle 含新文件', j.body.data.materials.some(m => m.id === mat.id) && Array.isArray(j.body.data.boards));
const fr = await fetch(HOST + mat.url + '?preview=1');
const frTxt = await fr.text();
// 注：流式直通（KV stream）下运行时按 chunked 传输，Content-Length 不保证存在
check('文件下载 inline+nosniff', fr.status === 200 && frTxt === 'hello 资料测试'
  && (fr.headers.get('content-disposition') || '').startsWith('inline')
  && fr.headers.get('x-content-type-options') === 'nosniff',
  `status=${fr.status} cd=${fr.headers.get('content-disposition')} cl=${fr.headers.get('content-length')}`);
j = await J(await fetch(BASE + '/materials/' + mat.id, {
  method: 'PATCH', headers: AH, body: JSON.stringify({ category: '改后' }),
}));
check('改分类', j.body.data.category === '改后');

// 10b. 超限 25MB+1 → 413；空文件 → 400
const fdBig = new FormData();
fdBig.append('file', new File([Buffer.alloc(25 * 1024 * 1024 + 1)], 'big.bin'));
j = await J(await fetch(BASE + '/materials/upload', { method: 'POST', headers: TKONLY, body: fdBig }));
check('超25MB上传 413', j.status === 413 && j.body.code === 40001, `http=${j.status}`);
const fdEmpty = new FormData();
fdEmpty.append('file', new File([Buffer.alloc(0)], 'empty.txt'));
j = await J(await fetch(BASE + '/materials/upload', { method: 'POST', headers: TKONLY, body: fdEmpty }));
check('空文件 400', j.status === 400 && j.body.code === 40001, `http=${j.status}`);

// 10c. HTML 预览必须 CSP sandbox + nosniff（XSS 整改回归）
const fdHtml = new FormData();
fdHtml.append('file', new File([Buffer.from('<script>alert(1)</script><b>html资料</b>')], '页面.html'));
fdHtml.append('category', '测试');
j = await J(await fetch(BASE + '/materials/upload', { method: 'POST', headers: TKONLY, body: fdHtml }));
const htmlMat = j.body.data;
check('上传HTML(管理员)', j.body.code === 0 && htmlMat.kind === 'html');
const frH = await fetch(HOST + htmlMat.url + '?preview=1');
check('HTML预览 CSP sandbox+nosniff', frH.status === 200
  && frH.headers.get('content-security-policy') === 'sandbox'
  && frH.headers.get('x-content-type-options') === 'nosniff'
  && (frH.headers.get('content-disposition') || '').startsWith('inline'),
  `csp=${frH.headers.get('content-security-policy')}`);
const frH2 = await fetch(HOST + htmlMat.url);
check('HTML非预览 attachment', frH2.status === 200
  && (frH2.headers.get('content-disposition') || '').startsWith('attachment'));

// 10d. 看板（唯一 id 保证幂等重跑）
const boardId = 'test-board-' + Date.now().toString(36);
j = await J(await fetch(BASE + '/materials/boards', {
  method: 'POST', headers: AH,
  body: JSON.stringify({ id: boardId, name: '测试看板', materialIds: [mat.id] }),
}));
check('新建看板(管理员)', j.body.code === 0 && j.body.data.materialIds[0] === mat.id && j.body.data.createdAt);
j = await J(await fetch(BASE + '/materials/boards/' + boardId, {
  method: 'PATCH', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ client: '客户X', materialIds: [] }),
}));
check('匿名更新看板被拒(401)', j.status === 401);
j = await J(await fetch(BASE + '/materials/boards/' + boardId, {
  method: 'PATCH', headers: AH,
  body: JSON.stringify({ client: '客户X', materialIds: [] }),
}));
check('更新看板(管理员)', j.body.code === 0 && j.body.data.client === '客户X' && j.body.data.materialIds.length === 0);
j = await J(await fetch(BASE + '/materials/boards/' + boardId, { method: 'DELETE', headers: AH }));
check('删除看板', j.body.code === 0);

// 10e. 访客操作口令（上传 + 删除 双轨回归）
const fdGuest = new FormData();
fdGuest.append('file', new File([Buffer.from('guest upload test')], '口令上传测试.txt'));
fdGuest.append('category', '预览验证');
j = await J(await fetch(BASE + '/materials/upload', {
  method: 'POST', headers: { 'X-Upload-Passcode': 'wrong' }, body: fdGuest,
}));
check('错误口令上传 403', j.status === 403 && j.body.code === 40301, `http=${j.status}`);
const fdGuest2 = new FormData();
fdGuest2.append('file', new File([Buffer.from('guest upload ok')], '口令上传测试.txt'));
fdGuest2.append('category', '预览验证');
j = await J(await fetch(BASE + '/materials/upload', {
  method: 'POST', headers: { 'X-Upload-Passcode': TEST_PASSCODE }, body: fdGuest2,
}));
const guestMat = j.body.data;
check('正确口令上传(访客路径)', j.body.code === 0 && guestMat.name === '口令上传测试.txt',
  `http=${j.status} code=${j.body?.code}`);

// #1 HIGH 回归：访客（仅口令）不得触达 migrate_id 迁移分支——覆写任意资料字节需管理员 JWT
const fdMig = new FormData();
fdMig.append('file', new File([Buffer.from('poison attempt')], 'x.txt'));
fdMig.append('migrate_id', mat.id);
j = await J(await fetch(BASE + '/materials/upload', {
  method: 'POST', headers: { 'X-Upload-Passcode': TEST_PASSCODE }, body: fdMig,
}));
check('访客 migrate_id 迁移被拒 401', j.status === 401 && j.body?.code === 40101, `http=${j.status}`);
// 管理员路径：migrate_id 格式错误必须业务码 400（不落 KV）
const fdMig2 = new FormData();
fdMig2.append('file', new File([Buffer.from('x')], 'x.txt'));
fdMig2.append('migrate_id', 'short');
j = await J(await fetch(BASE + '/materials/upload', { method: 'POST', headers: TKONLY, body: fdMig2 }));
check('管理员 migrate_id 格式错误 400', j.status === 400 && j.body?.code === 40001, `http=${j.status}`);

const fdDel = new FormData();
fdDel.append('file', new File([Buffer.from('guest delete test')], '口令删除测试.txt'));
j = await J(await fetch(BASE + '/materials/upload', { method: 'POST', headers: TKONLY, body: fdDel }));
const delMat = j.body.data;
check('上传待删文件(管理员)', j.body.code === 0 && !!delMat.id);
j = await J(await fetch(BASE + '/materials/' + delMat.id, {
  method: 'DELETE', headers: { 'X-Delete-Passcode': 'wrong-passcode' },
}));
check('错误口令删除 403', j.status === 403 && j.body.code === 40301, `http=${j.status} code=${j.body?.code}`);
j = await J(await fetch(BASE + '/materials/' + delMat.id, {
  method: 'DELETE', headers: { 'X-Delete-Passcode': TEST_PASSCODE },
}));
check('正确口令删除(访客路径)', j.body.code === 0 && j.body.data.deleted === delMat.id,
  `http=${j.status} code=${j.body?.code}`);
j = await J(await fetch(HOST + delMat.url));
check('口令删除后文件 404', j.status === 404 && j.body.code === 40401);
j = await J(await fetch(BASE + '/admin/audit-logs?page=1&page_size=20', { headers: AH }));
check('口令失败入审计(PASSCODE_FAIL)', j.body.data.items.some(r2 => r2.action === 'PASSCODE_FAIL'));
check('访客上传入审计(actor=guest)', j.body.data.items.some(r2 => r2.action === 'UPLOAD' && r2.actor === 'guest'));

// 10f. 清理资料（先删 HTML 与 txt，验证删除后文件 404）
for (const m of [guestMat, htmlMat, mat]) {
  j = await J(await fetch(BASE + '/materials/' + m.id, { method: 'DELETE', headers: AH }));
  check('删除资料 ' + m.name, j.body.code === 0);
  j = await J(await fetch(HOST + m.url));
  check('删除后文件 404 ' + m.name, j.status === 404 && j.body.code === 40401);
}

// 11. 404 套壳
j = await J(await fetch(BASE + '/nope'));
check('未知路径 404 套壳', j.status === 404 && j.body.code === 40401);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
