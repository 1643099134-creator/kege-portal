// 同步机制多设备场景复测（协议级：按 portal-compat.js 真实调用顺序模拟）
// 环境：本地 wrangler pages dev（模拟 D1/KV，读取 .dev.vars），不碰生产
// 2026-09 整改后语义：上传/删除均需管理员 token；游客设备仅本地保存（硬约束）。
//   portal-compat.js 的显式删除检测（快照差集 + 待删队列）属浏览器端逻辑，
//   本套件验证其服务端协议前提；客户端状态机回归依赖 E2E（Playwright）覆盖。
// 凭证来源（修复(2026-09e 审计#3)：脚本不硬编码密码/口令）：
//   优先环境变量 TEST_PWD / TEST_PASSCODE，否则从 .dev.vars 读取（本地 dev 值）
import { readFileSync } from 'node:fs';
const BASE = process.env.TEST_BASE || 'http://127.0.0.1:8799';
const API = BASE + '/api/v1';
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
const results = [];
function check(name, ok, detail = '') {
  results.push(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  | ' + detail : ''}`);
  ok ? pass++ : fail++;
}

// ---- compat.js 的真实调用形态 ----
// 设备上传（compat：管理员设备带 JWT，持口令设备带 X-Upload-Passcode；未授权设备不会发出请求）
async function upload(name, content, category = '其他', tk = null, passcode = null) {
  const fd = new FormData();
  fd.append('file', new File([Buffer.from(content)], name));
  fd.append('category', category);
  const headers = {};
  if (tk) headers.Authorization = 'Bearer ' + tk;
  else if (passcode) headers['X-Upload-Passcode'] = passcode;
  const r = await fetch(API + '/materials/upload', { method: 'POST', headers, body: fd });
  return await r.json(); // {code,data:{id,name,size,url...}}
}
// 同步桥每轮的第一步（compat：jget('/materials/bundle')）
async function bundle() {
  return (await (await fetch(API + '/materials/bundle')).json()).data;
}
// 管理员删除（compat：待删队列消费时带 token 的 DELETE）
async function adminDelete(id, token) {
  const r = await (await fetch(API + '/materials/' + id, {
    method: 'DELETE', headers: { Authorization: 'Bearer ' + token },
  })).json();
  return r;
}
// 游客删除尝试（compat 未登录时不会发出；显式发出以验证服务端防线）
async function anonDelete(id) {
  return (await (await fetch(API + '/materials/' + id, { method: 'DELETE' })).json());
}

// 登录（本地 dev 用 .dev.vars 的 ADMIN_PASSWORD）
const login = await (await fetch(API + '/auth/login', {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ password: TEST_PWD }),
})).json();
const TK = login.data.access_token;
const AH = { 'Content-Type': 'application/json', Authorization: 'Bearer ' + TK };
const cleanupIds = [];

// ============ T0 硬约束：无口令游客上传被拒；持口令游客可上传 ============
// 2026-09c：双轨——管理员 JWT 或 操作口令（X-Upload-Passcode）；两者皆无 → 403
{
  const up = await upload('同步测试-游客上传.txt', 'guest-should-not-upload');
  check('T0a 无口令上传被拒(403)', up.code === 40301, `code=${up.code}`);
  const up2 = await upload('同步测试-口令上传.txt', 'guest-with-passcode-' + Date.now(), '其他', null, TEST_PASSCODE);
  cleanupIds.push(up2.data.id);
  const b = await bundle();
  check('T0b 持口令游客上传成功且可见', up2.code === 0 && !!b.materials.find(m => m.id === up2.data.id),
    `code=${up2.code}`);
}

// ============ T1 跨设备可见：管理员设备A上传 → 设备B拉取 ============
{
  const up = await upload('同步测试-设备A上传.txt', 'device-A-content-' + Date.now(), '其他', TK);
  cleanupIds.push(up.data.id);
  const b = await bundle(); // 设备B的12秒轮询等价动作
  const found = b.materials.find((m) => m.id === up.data.id);
  check('T1 管理员上传→其他设备可见', up.code === 0 && !!found,
    found ? `name=${found.name} url=${found.url}` : 'bundle 中未找到');
}

// ============ T2 幂等去重：两台管理员设备传同名同大小文件 ============
{
  const content = 'same-content-' + Date.now();
  const u1 = await upload('同步测试-去重.txt', content, '其他', TK);
  const u2 = await upload('同步测试-去重.txt', content, '其他', TK); // 设备B传同一文件
  cleanupIds.push(u1.data.id);
  check('T2 同名同大小幂等（不产生重复记录）', u1.data.id === u2.data.id,
    `id1=${u1.data.id} id2=${u2.data.id}`);
}

// ============ T3 服务端防线：游客无口令删除被拒；带删除口令可删 ============
// compat：未登录且未保存删除口令的设备不会发出 DELETE；即使发出也被服务端拒绝（403）。
// 2026-09b：访客持删除口令（X-Delete-Passcode）可删除服务器资料（产品决策）。
{
  const up = await upload('同步测试-游客删除.txt', 'to-be-deleted-locally', '其他', TK);
  cleanupIds.push(up.data.id);
  let res = await fetch(API + '/materials/' + up.data.id, { method: 'DELETE' });
  let j = await res.json();
  check('T3a 服务端拒绝无口令删除(403)', res.status === 403 && j.code === 40301,
    `http=${res.status} code=${j.code}`);
  res = await fetch(API + '/materials/' + up.data.id, {
    method: 'DELETE', headers: { 'X-Delete-Passcode': 'wrong-code' },
  });
  j = await res.json();
  check('T3b 服务端拒绝错误口令(403)', res.status === 403 && j.code === 40301,
    `http=${res.status} code=${j.code}`);
  res = await fetch(API + '/materials/' + up.data.id, {
    method: 'DELETE', headers: { 'X-Delete-Passcode': TEST_PASSCODE },
  });
  j = await res.json();
  check('T3c 访客持正确口令删除成功', j.code === 0, `code=${j.code}`);
  const ci = cleanupIds.indexOf(up.data.id);  // 已删，不再清理
  if (ci >= 0) cleanupIds.splice(ci, 1);
}

// ============ T4 管理员删除协议（预期行为记录）============
// 说明：服务端允许管理员 DELETE 属预期协议；本条为协议行为记录。
// 旧版"admin 上传 30 秒内自删"的 bug 根因在客户端（去重时未清 idMap + 缺席推断删除），
// 已由 portal-compat.js 修复：显式删除检测（快照差集）+ 待删队列，废除缺席推断。
{
  const up = await upload('同步测试-admin删除协议.txt', 'admin-delete-protocol', '其他', TK);
  const del = await adminDelete(up.data.id, TK);
  const b = await bundle();
  const gone = !b.materials.find((m) => m.id === up.data.id);
  check('T4 管理员DELETE生效且bundle不再返回（协议预期）',
    del.code === 0 && gone,
    `DELETE code=${del.code}, bundle 中已消失=${gone}`);
}

// ============ T5 管理员删除 → 全设备传播 ============
{
  const up = await upload('同步测试-管理员删除传播.txt', 'will-be-deleted-by-admin', '其他', TK);
  const del = await adminDelete(up.data.id, TK);
  const b = await bundle();
  check('T5 管理员删除后 bundle 不再返回（各设备拉取即移除）',
    del.code === 0 && !b.materials.find((m) => m.id === up.data.id));
}

// ============ T6 看板：匿名写被拒；带 token 建板可同步 ============
{
  const bid = 'sync-test-board-' + Date.now().toString(36);
  const anon = await (await fetch(API + '/materials/boards', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id: bid, name: '匿名板', materialIds: [] }),
  })).json();
  check('T6b 匿名新建看板被拒(401)（修复验证）',
    anon.code === 40101, `code=${anon.code}`);
  const mk = await (await fetch(API + '/materials/boards', {
    method: 'POST', headers: { ...AH, 'Content-Type': 'application/json' },
    body: JSON.stringify({ id: bid, name: '同步测试看板', materialIds: [] }),
  })).json();
  const b = await bundle();
  const seen = b.boards.find((x) => x.id === bid);
  check('T6a 新建看板进入 bundle（其他设备可见）', mk.code === 0 && !!seen);
  const patch = await (await fetch(API + '/materials/boards/' + bid, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: '被匿名改了' }),
  })).json();
  check('T6b2 匿名改写看板被拒(401)（修复验证）', patch.code === 40101, `code=${patch.code}`);
  const patch2 = await (await fetch(API + '/materials/boards/' + bid, {
    method: 'PATCH', headers: { ...AH, 'Content-Type': 'application/json' },
    body: JSON.stringify({ materialIds: ['fake-material-id'] }),
  })).json();
  check('T6c 服务端支持看板成员修改（带 token）',
    patch2.code === 0 && patch2.data.materialIds[0] === 'fake-material-id');
  // 匿名 DELETE 看板也应被拒
  const anonDel = await (await fetch(API + '/materials/boards/' + bid, { method: 'DELETE' })).json();
  check('T6d 匿名删除看板被拒(401)', anonDel.code === 40101, `code=${anonDel.code}`);
  // 清理
  await fetch(API + '/materials/boards/' + bid, { method: 'DELETE', headers: AH });
}

// ============ T7 重复推送防护（compat pushed 标记的服务端语义）============
{
  // compat：pushed.has(m.id) → 跳过上传。服务端层面同名同大小幂等兜底（T2 已证）。
  // 这里补验：不同名但同内容 → 各自成条（符合预期，不去重内容）
  const c = 'unique-content-' + Date.now();
  const u1 = await upload('同步测试-不同名A.txt', c, '其他', TK);
  const u2 = await upload('同步测试-不同名B.txt', c, '其他', TK);
  cleanupIds.push(u1.data.id, u2.data.id);
  check('T7 不同名同内容各自成条（预期行为）', u1.data.id !== u2.data.id);
}

// ============ 清理 ============
for (const id of cleanupIds) {
  await adminDelete(id, TK).catch(() => {});
}
const rest = await bundle();
const leftover = rest.materials.filter((m) => m.name.startsWith('同步测试-'));
check('清理完成', leftover.length === 0, `残留 ${leftover.length} 条`);

console.log(results.join('\n'));
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
