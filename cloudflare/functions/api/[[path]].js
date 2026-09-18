// kege-portal Cloudflare Pages Functions 后端
// 与原 FastAPI 契约 1:1 对齐（统一响应壳 {code,msg,data,trace_id}、业务码、JWT、乐观锁）
import { Hono } from 'hono';
import {
  Biz, BizCode, ok, errBody, nowIso,
  createToken, requireAdmin, d1all, d1first, d1run, writeAudit,
} from '../lib.js';

const app = new Hono();

// ---------- CORS（修复(2026-09)：仅同源/本机开发反射 Origin，去掉 credentials=true；
// 鉴权走 Authorization 头而非 Cookie，跨站请求无法自动携带凭证，无需开放全站跨源）----------
function corsAllowOrigin(c) {
  const origin = c.req.header('origin');
  if (!origin) return null;
  let self;
  try { self = new URL(c.req.url).origin; } catch { return null; }
  if (origin === self) return origin;
  if (/^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(origin)) return origin; // 本地开发
  return null;
}
const CORS_METHODS = 'GET,POST,PATCH,PUT,DELETE,OPTIONS';
const CORS_HEADERS = 'Content-Type,Authorization,Accept';
app.use('*', async (c, next) => {
  const allow = corsAllowOrigin(c);
  if (allow) {
    c.header('Access-Control-Allow-Origin', allow);
    c.header('Vary', 'Origin');
  }
  c.header('Access-Control-Allow-Methods', CORS_METHODS);
  c.header('Access-Control-Allow-Headers', CORS_HEADERS);
  await next();
});
app.options('*', (c) => {
  const h = { 'Access-Control-Allow-Methods': CORS_METHODS, 'Access-Control-Allow-Headers': CORS_HEADERS };
  const allow = corsAllowOrigin(c);
  if (allow) h['Access-Control-Allow-Origin'] = allow;
  return new Response(null, { status: 204, headers: h });
});

// ---------- 统一异常套壳 ----------
app.onError((err, c) => {
  if (err instanceof Biz) {
    return c.json(errBody(err.code, err.message, err.data), err.http);
  }
  console.error('unhandled:', err);
  return c.json(errBody(BizCode.INTERNAL, '服务器内部错误'), 500);
});
app.notFound((c) => c.json(errBody(BizCode.NOT_FOUND, '接口不存在'), 404));

const API = '/api/v1';

// ============================================================
// 鉴权
// ============================================================
// 登录失败限流（修复(2026-09)：内存级每 IP 计数，隔离实例重启即清零，
// 但足以显著抬高在线爆破成本；配合 Cloudflare WAF Rate Limiting 规则效果更佳）
const loginFails = new Map();   // ip -> { count, reset }
const LOGIN_MAX_FAILS = 10;
const LOGIN_WINDOW_MS = 15 * 60 * 1000;
// 操作口令（删除/上传通用）错误限流（与登录限流同参数）：防止访客爆破共享口令
const passcodeFails = new Map();
// 访客上传配额（内存级）：每 IP 每自然日最多 50 个文件，防止口令扩散后被滥用刷爆存储
const uploadQuota = new Map();  // ip -> { day, count }
const UPLOAD_DAILY_LIMIT = 50;

// 恒定时间字符串比较（登录/口令共用）
function constTimeEqual(a, b) {
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.min(a.length, b.length); i++) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return a.length === b.length && diff === 0;
}

// 从请求头提取操作口令（兼容两种头名）
function passcodeFrom(c) {
  return c.req.header('x-upload-passcode') || c.req.header('x-delete-passcode') || '';
}

// 校验访客操作口令：通过返回 'guest'，失败直接抛 403/429
async function verifyGuestPasscode(c, resourceId) {
  const expectCode = c.env.DELETE_PASSCODE;   // 历史命名：删除/上传共享同一口令
  if (!expectCode) {
    throw new Biz(BizCode.FORBIDDEN, '服务器未启用访客操作口令', 403);
  }
  const ip = c.req.header('cf-connecting-ip') || c.req.header('x-forwarded-for') || 'unknown';
  const now = Date.now();
  let rl = passcodeFails.get(ip);
  if (!rl || now >= rl.reset) { rl = { count: 0, reset: now + LOGIN_WINDOW_MS }; }
  if (rl.count >= LOGIN_MAX_FAILS) {
    await writeAudit(c, { actor: 'anonymous', action: 'PASSCODE_RATE_LIMITED', resource: 'material', resourceId }).catch(() => {});
    throw new Biz(BizCode.TOO_MANY, '口令错误次数过多，请 15 分钟后再试', 429);
  }
  if (!constTimeEqual(passcodeFrom(c), expectCode)) {
    rl.count++; passcodeFails.set(ip, rl);
    if (passcodeFails.size > 10000) {  // 修复(2026-09e 审计#5)：过期项清扫（与 loginFails 一致）
      for (const [k, v] of passcodeFails) { if (now >= v.reset) passcodeFails.delete(k); }
    }
    await writeAudit(c, { actor: 'anonymous', action: 'PASSCODE_FAIL', resource: 'material', resourceId }).catch(() => {});
    throw new Biz(BizCode.FORBIDDEN, '操作口令错误', 403);
  }
  passcodeFails.delete(ip);  // 修复(2026-09e 审计#6)：成功后清零失败计数（与登录路径一致）
  return ip;
}

app.post(`${API}/auth/login`, async (c) => {
  // 修复(2026-09)：秘密 fail-closed——未配置时拒绝服务，绝不回退 'admin123'
  const expect = c.env.ADMIN_PASSWORD;
  const jwtSecret = c.env.JWT_SECRET;
  if (!expect || !jwtSecret) {
    throw new Biz(BizCode.INTERNAL, '服务器未配置管理员密钥（ADMIN_PASSWORD/JWT_SECRET），拒绝登录', 500);
  }
  const body = await c.req.json().catch(() => ({}));
  const pwd = String(body.password || '');
  const ip = c.req.header('cf-connecting-ip') || c.req.header('x-forwarded-for') || 'unknown';

  const now = Date.now();
  let rl = loginFails.get(ip);
  if (!rl || now >= rl.reset) { rl = { count: 0, reset: now + LOGIN_WINDOW_MS }; }
  if (rl.count >= LOGIN_MAX_FAILS) {
    await writeAudit(c, { actor: 'anonymous', action: 'LOGIN_RATE_LIMITED', resource: 'auth', resourceId: ip }).catch(() => {});
    throw new Biz(BizCode.TOO_MANY, '失败次数过多，请 15 分钟后再试', 429);
  }

  // 恒定时间比较
  if (!constTimeEqual(pwd, expect)) {
    rl.count++; loginFails.set(ip, rl);
    if (loginFails.size > 10000) {  // 防内存膨胀：清理过期项
      for (const [k, v] of loginFails) { if (now >= v.reset) loginFails.delete(k); }
    }
    await writeAudit(c, { actor: 'anonymous', action: 'LOGIN_FAIL', resource: 'auth', resourceId: ip }).catch(() => {});
    throw new Biz(BizCode.UNAUTHORIZED, '密码错误', 401);
  }
  loginFails.delete(ip);
  await writeAudit(c, { action: 'LOGIN', resource: 'auth', resourceId: ip }).catch(() => {});
  const token = await createToken(jwtSecret, 1440);
  return c.json(ok({ access_token: token, token_type: 'bearer', expires_in: 24 * 3600 }));
});

// ============================================================
// 公开面板 dashboard
// ============================================================
async function loadGroups(c) {
  const groups = await d1all(c, 'SELECT * FROM sys_group ORDER BY sort_order');
  const items = await d1all(
    c,
    `SELECT id, group_id, name, icon, url, description, is_active, sort_order
     FROM sys_item ORDER BY sort_order`
  );
  return groups.map((g) => ({
    id: g.id, num: g.num, title: g.title, subtitle: g.subtitle, sort_order: g.sort_order,
    items: items.filter((it) => it.group_id === g.id).map(itemOut),
  }));
}
function itemOut(it) {
  return {
    id: it.id, name: it.name, icon: it.icon, url: it.url ?? null,
    description: it.description ?? null, is_active: !!it.is_active, sort_order: it.sort_order,
  };
}
async function latestKpis(c) {
  return d1all(
    c,
    `SELECT k.code, k.label, k.value, k.unit, k.captured_at FROM kpi_snapshot k
     JOIN (SELECT code, MAX(captured_at) mx FROM kpi_snapshot GROUP BY code) t
       ON k.code = t.code AND k.captured_at = t.mx
     ORDER BY k.code`
  );
}
function kpiOut(k) {
  return { code: k.code, label: k.label, value: k.value, unit: k.unit ?? null, captured_at: k.captured_at };
}
function taskOut(t) {
  return {
    id: t.id, title: t.title, owner: t.owner ?? null, track: t.track, status: t.status,
    deadline: t.deadline ?? null, sort_order: t.sort_order, version: t.version,
  };
}

app.get(`${API}/dashboard/bundle`, async (c) => {
  const groups = await loadGroups(c);
  const total = groups.reduce((n, g) => n + g.items.length, 0);
  const active = groups.reduce((n, g) => n + g.items.filter((i) => i.is_active).length, 0);
  const threshold = new Date(Date.now() - 30 * 86400000).toISOString();
  const row = await d1first(
    c, 'SELECT COUNT(*) AS n FROM sys_item WHERE is_active=1 AND created_at >= ?', threshold
  );
  const kpis = await latestKpis(c);
  const tasks = await d1all(c, 'SELECT * FROM task ORDER BY track, sort_order');
  return c.json(ok({
    stats: { systems_total: total, industries_total: groups.length, new_this_month: row?.n || 0 },
    systems: { groups, total, active },
    kpis: { current: kpis.map(kpiOut) },
    tasks: tasks.map(taskOut),
  }));
});

// 2026-09d 精简：删除零引用路由 GET /dashboard/systems、GET /dashboard/tasks
// （前端/管理台只消费 /dashboard/bundle；单独查询接口无任何调用方）

app.get(`${API}/dashboard/kpis`, async (c) => {
  const kpis = await latestKpis(c);
  return c.json(ok({ current: kpis.map(kpiOut) }));
});

// ============================================================
// 管理后台 admin
// ============================================================
app.get(`${API}/admin/tasks`, async (c) => {
  await requireAdmin(c);
  const rows = await d1all(c, 'SELECT * FROM task ORDER BY track, sort_order');
  return c.json(ok(rows.map(taskOut)));
});

app.patch(`${API}/admin/tasks/:id`, async (c) => {
  await requireAdmin(c);
  const id = Number(c.req.param('id'));
  const body = await c.req.json();
  // 修复(2026-09e 审计#8)：status/track 白名单校验（与 POST 一致），
  // 防止非法值穿透到 D1 CHECK 约束抛未处理异常变 500
  if (body.status !== undefined && body.status !== null
    && !['pending', 'progress', 'done', 'risk'].includes(body.status)) {
    throw new Biz(BizCode.PARAM_ERROR, 'status 取值非法');
  }
  if (body.track !== undefined && body.track !== null
    && !['domestic', 'overseas'].includes(body.track)) {
    throw new Biz(BizCode.PARAM_ERROR, 'track 取值非法');
  }
  const t = await d1first(c, 'SELECT * FROM task WHERE id=?', id);
  if (!t) throw new Biz(BizCode.NOT_FOUND, '任务不存在', 404);
  if (t.version !== body.version) {
    throw new Biz(BizCode.CONFLICT, `版本冲突，当前版本 ${t.version}`, 409);
  }
  const before = {
    title: t.title, owner: t.owner, track: t.track,
    status: t.status, deadline: t.deadline, sort_order: t.sort_order,
  };
  const sets = [], args = [];
  for (const f of ['title', 'owner', 'track', 'status', 'deadline', 'sort_order']) {
    if (body[f] !== undefined && body[f] !== null) { sets.push(`${f}=?`); args.push(body[f]); }
  }
  const after = { ...before };
  for (const f of ['title', 'owner', 'track', 'status', 'deadline', 'sort_order']) {
    if (body[f] !== undefined && body[f] !== null) after[f] = body[f];
  }
  sets.push('version=?', 'updated_at=?');
  args.push(t.version + 1, nowIso());
  await d1run(c, `UPDATE task SET ${sets.join(',')} WHERE id=?`, ...args, id);
  await writeAudit(c, { action: 'UPDATE', resource: 'task', resourceId: String(id), before, after });
  return c.json(ok({ id, version: t.version + 1, ...after }));
});

// 新增任务（管理台「新增任务」入口；2026-09d 补齐此前缺失的增/删接口）
app.post(`${API}/admin/tasks`, async (c) => {
  await requireAdmin(c);
  const body = await c.req.json().catch(() => ({}));
  const title = String(body.title || '').trim();
  if (!title) throw new Biz(BizCode.PARAM_ERROR, '任务标题必填');
  const track = ['domestic', 'overseas'].includes(body.track) ? body.track : 'domestic';
  const status = ['pending', 'progress', 'done', 'risk'].includes(body.status) ? body.status : 'pending';
  const r = await d1run(
    c,
    `INSERT INTO task (title,owner,track,status,deadline,sort_order,version,created_at,updated_at)
     VALUES (?,?,?,?,?,?,1,?,?)`,
    title.slice(0, 200),
    body.owner ? String(body.owner).trim().slice(0, 64) : null,
    track,
    status,
    body.deadline ? String(body.deadline).slice(0, 32) : null,
    Number.isFinite(Number(body.sort_order)) ? Number(body.sort_order) : 0,
    nowIso(),
    nowIso()
  );
  const t = await d1first(c, 'SELECT * FROM task WHERE id=?', r.meta.last_row_id);
  await writeAudit(c, { action: 'CREATE', resource: 'task', resourceId: String(t.id), before: null, after: taskOut(t) });
  return c.json(ok(taskOut(t)));
});

app.delete(`${API}/admin/tasks/:id`, async (c) => {
  await requireAdmin(c);
  const id = Number(c.req.param('id'));
  const t = await d1first(c, 'SELECT * FROM task WHERE id=?', id);
  if (!t) throw new Biz(BizCode.NOT_FOUND, '任务不存在', 404);
  await d1run(c, 'DELETE FROM task WHERE id=?', id);
  await writeAudit(c, { action: 'DELETE', resource: 'task', resourceId: String(id), before: taskOut(t), after: null });
  return c.json(ok({ id }));
});

app.put(`${API}/admin/kpis`, async (c) => {
  await requireAdmin(c);
  const items = await c.req.json();
  const created = [];
  for (const it of items) {
    const r = await d1run(
      c,
      'INSERT INTO kpi_snapshot (code,label,value,unit,note,captured_at) VALUES (?,?,?,?,?,?)',
      it.code, it.label, it.value, it.unit ?? null, it.note ?? null, nowIso()
    );
    created.push(r.meta.last_row_id);
    await writeAudit(c, {
      action: 'UPDATE', resource: 'kpi', resourceId: it.code,
      before: null, after: { value: it.value, label: it.label, unit: it.unit },
    });
  }
  return c.json(ok({ created, count: created.length }));
});

app.get(`${API}/admin/kpis/history`, async (c) => {
  await requireAdmin(c);
  const limit = Number(c.req.query('limit_per_code') || 50);
  if (limit < 1 || limit > 500) throw new Biz(BizCode.PARAM_ERROR, 'limit_per_code 参数错误');
  // 修复(2026-09)：改用窗口函数在库内截取每 code 最近 N 条，替代全表加载后内存裁剪
  const rows = await d1all(
    c,
    `SELECT code, label, unit, value, captured_at, note FROM (
       SELECT *, ROW_NUMBER() OVER (PARTITION BY code ORDER BY captured_at DESC) AS rn
       FROM kpi_snapshot
     ) WHERE rn <= ? ORDER BY code, captured_at`,
    limit
  );
  const grouped = {};
  for (const r of rows) {
    const g = (grouped[r.code] ||= { code: r.code, label: r.label, unit: r.unit, points: [] });
    g.points.push({ value: r.value, captured_at: r.captured_at, note: r.note });
  }
  const out = Object.values(grouped);
  out.sort((a, b) => a.code.localeCompare(b.code));
  return c.json(ok(out));
});

app.patch(`${API}/admin/systems/:id`, async (c) => {
  await requireAdmin(c);
  const id = Number(c.req.param('id'));
  const body = await c.req.json();
  const it = await d1first(c, 'SELECT * FROM sys_item WHERE id=?', id);
  if (!it) throw new Biz(BizCode.NOT_FOUND, '系统不存在', 404);
  const before = { name: it.name, url: it.url, icon: it.icon, is_active: !!it.is_active, sort_order: it.sort_order };
  const sets = [], args = [], after = { ...before };
  for (const f of ['name', 'icon', 'url', 'description']) {
    if (body[f] !== undefined && body[f] !== null) { sets.push(`${f}=?`); args.push(body[f]); after[f] = body[f]; }
  }
  if (body.is_active !== undefined && body.is_active !== null) {
    sets.push('is_active=?'); args.push(body.is_active ? 1 : 0); after.is_active = !!body.is_active;
  }
  if (body.sort_order !== undefined && body.sort_order !== null) {
    sets.push('sort_order=?'); args.push(body.sort_order); after.sort_order = body.sort_order;
  }
  sets.push('updated_at=?'); args.push(nowIso());
  await d1run(c, `UPDATE sys_item SET ${sets.join(',')} WHERE id=?`, ...args, id);
  await writeAudit(c, { action: 'UPDATE', resource: 'system', resourceId: String(id), before, after });
  return c.json(ok({ id, ...after }));
});

app.post(`${API}/admin/systems`, async (c) => {
  await requireAdmin(c);
  const body = await c.req.json();
  const grp = await d1first(c, 'SELECT * FROM sys_group WHERE id=?', body.group_id);
  if (!grp) throw new Biz(BizCode.NOT_FOUND, '分组不存在', 404);
  const dup = await d1first(
    c, 'SELECT id FROM sys_item WHERE group_id=? AND name=?', body.group_id, body.name
  );
  if (dup) throw new Biz(BizCode.CONFLICT, '该分组下同名系统已存在', 409);
  const r = await d1run(
    c,
    `INSERT INTO sys_item (group_id,name,icon,url,description,is_active,sort_order,created_at,updated_at)
     VALUES (?,?,?,?,?,?,?,?,?)`,
    body.group_id, body.name,
    body.icon || 'fas fa-rocket', body.url || '', body.description || '',
    body.is_active === undefined || body.is_active === null ? 1 : (body.is_active ? 1 : 0),
    body.sort_order ?? 999, nowIso(), nowIso()
  );
  const id = r.meta.last_row_id;
  await writeAudit(c, {
    action: 'CREATE', resource: 'system', resourceId: String(id),
    before: null, after: { group: grp.title, name: body.name, url: body.url || '' },
  });
  const it = await d1first(c, 'SELECT * FROM sys_item WHERE id=?', id);
  return c.json(ok(itemOut(it)));
});

app.delete(`${API}/admin/systems/:id`, async (c) => {
  await requireAdmin(c);
  const id = Number(c.req.param('id'));
  const it = await d1first(c, 'SELECT * FROM sys_item WHERE id=?', id);
  if (!it) throw new Biz(BizCode.NOT_FOUND, '系统不存在', 404);
  await d1run(c, 'DELETE FROM sys_item WHERE id=?', id);
  await writeAudit(c, {
    action: 'DELETE', resource: 'system', resourceId: String(id),
    before: { name: it.name, url: it.url, group_id: it.group_id }, after: null,
  });
  return c.json(ok({ deleted: id }));
});

app.patch(`${API}/admin/groups/:id`, async (c) => {
  await requireAdmin(c);
  const id = Number(c.req.param('id'));
  const body = await c.req.json();
  const grp = await d1first(c, 'SELECT * FROM sys_group WHERE id=?', id);
  if (!grp) throw new Biz(BizCode.NOT_FOUND, '分组不存在', 404);
  const before = { num: grp.num, title: grp.title, subtitle: grp.subtitle, sort_order: grp.sort_order };
  const sets = [], args = [], after = { ...before };
  for (const f of ['title', 'subtitle', 'sort_order']) {
    if (body[f] !== undefined && body[f] !== null) { sets.push(`${f}=?`); args.push(body[f]); after[f] = body[f]; }
  }
  if (!sets.length) return c.json(ok({ id, ...after }));
  await d1run(c, `UPDATE sys_group SET ${sets.join(',')} WHERE id=?`, ...args, id);
  await writeAudit(c, { action: 'UPDATE', resource: 'group', resourceId: String(id), before, after });
  return c.json(ok({ id, ...after }));
});

// ---------- 问卷 ----------
const SURVEY_FIELDS = [
  'dept', 'name', 'phone', 'submit_date',
  'a1', 'a2', 'a3', 'a4', 'b1', 'b2', 'b3', 'b4', 'b5', 'b6',
  'c1', 'c2', 'c3', 'c4', 'd1', 'd2', 'd3', 'd4',
  'e1', 'e2', 'e3', 'f1', 'f2', 'f3', 'f4',
];
// 匿名问卷频控（内存级，同登录限流模式）
const surveyReq = new Map();   // ip -> { count, reset }
const SURVEY_MAX = 5;
const SURVEY_WINDOW_MS = 60 * 60 * 1000;

app.post(`${API}/admin/surveys`, async (c) => {
  // 修复(2026-09e 审计#4)：匿名提交加每 IP 频控（5 条/小时），防刷 D1 行与写入配额
  const ip0 = c.req.header('cf-connecting-ip') || c.req.header('x-forwarded-for') || 'unknown';
  const now0 = Date.now();
  let sq = surveyReq.get(ip0);
  if (!sq || now0 >= sq.reset) { sq = { count: 0, reset: now0 + SURVEY_WINDOW_MS }; }
  if (sq.count >= SURVEY_MAX) {
    throw new Biz(BizCode.TOO_MANY, '提交过于频繁，请稍后再试', 429);
  }
  const body = await c.req.json().catch(() => ({}));
  const cols = [], args = [];
  for (const f of SURVEY_FIELDS) {
    if (body[f] !== undefined && body[f] !== null) {
      cols.push(f); args.push(String(body[f]).slice(0, 4000));
    }
  }
  sq.count++; surveyReq.set(ip0, sq);
  if (surveyReq.size > 10000) {
    for (const [k, v] of surveyReq) { if (now0 >= v.reset) surveyReq.delete(k); }
  }
  const ip = c.req.header('cf-connecting-ip') || c.req.header('x-forwarded-for') || null;
  cols.push('submitter_ip', 'submitted_at');
  args.push(ip, nowIso());
  const r = await d1run(
    c,
    `INSERT INTO survey_submission (${cols.join(',')}) VALUES (${cols.map(() => '?').join(',')})`,
    ...args
  );
  return c.json(ok({ id: r.meta.last_row_id, submitted_at: args[args.length - 1] }));
});

app.get(`${API}/admin/surveys`, async (c) => {
  await requireAdmin(c);
  const page = Number(c.req.query('page') || 1);
  const pageSize = Number(c.req.query('page_size') || 20);
  if (page < 1 || pageSize < 1 || pageSize > 200) throw new Biz(BizCode.PARAM_ERROR, '分页参数错误');
  const total = (await d1first(c, 'SELECT COUNT(*) AS n FROM survey_submission'))?.n || 0;
  const rows = await d1all(
    c,
    'SELECT * FROM survey_submission ORDER BY submitted_at DESC LIMIT ? OFFSET ?',
    pageSize, (page - 1) * pageSize
  );
  return c.json(ok({
    page, page_size: pageSize, total,
    items: rows.map((r) => ({
      id: r.id, dept: r.dept, name: r.name, phone: r.phone,
      submit_date: r.submit_date, submitted_at: r.submitted_at,
      answers: Object.fromEntries(SURVEY_FIELDS.map((f) => [f, r[f] ?? null])),
    })),
  }));
});

// ---------- 审计 ----------
app.get(`${API}/admin/audit-logs`, async (c) => {
  await requireAdmin(c);
  // 修复(2026-09)：加分页（此前固定 LIMIT 200，早期记录 API 永远读不到）
  const page = Number(c.req.query('page') || 1);
  const pageSize = Number(c.req.query('page_size') || 100);
  if (page < 1 || pageSize < 1 || pageSize > 200) throw new Biz(BizCode.PARAM_ERROR, '分页参数错误');
  const total = (await d1first(c, 'SELECT COUNT(*) AS n FROM audit_log'))?.n || 0;
  const rows = await d1all(
    c,
    'SELECT * FROM audit_log ORDER BY created_at DESC LIMIT ? OFFSET ?',
    pageSize, (page - 1) * pageSize
  );
  return c.json(ok({
    page, page_size: pageSize, total,
    items: rows.map((r) => ({
      id: r.id, actor: r.actor, action: r.action, resource: r.resource,
      resource_id: r.resource_id,
      before: r.before ? JSON.parse(r.before) : null,
      after: r.after ? JSON.parse(r.after) : null,
      ip: r.ip, ua: r.ua, created_at: r.created_at,
    })),
  }));
});

// ============================================================
// 资料库 materials（文件存 Workers KV，单值上限 25MiB）
// ============================================================
const KIND_MAP = {
  pdf: 'pdf', ppt: 'ppt', pptx: 'ppt', xls: 'excel', xlsx: 'excel',
  doc: 'word', docx: 'word', html: 'html', htm: 'html',
  png: 'image', jpg: 'image', jpeg: 'image', gif: 'image',
  webp: 'image', svg: 'image', mp4: 'video', webm: 'video',
  mp3: 'audio', wav: 'audio', txt: 'text', md: 'text', csv: 'text',
};
const CONVERTIBLE = new Set(['doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx']);
// 可执行脚本的高危类型：预览响应必须附带 CSP sandbox（禁脚本），见 downloadImpl
const HTML_LIKE = new Set(['html', 'htm', 'svg']);
const MAX_SIZE = 25 * 1024 * 1024;   // 修复(2026-09)：与产品口径统一为 25MB（KV 硬限 25MiB）

function detect(name) {
  const ext = name.includes('.') ? name.split('.').pop().toLowerCase() : '';
  return [ext, KIND_MAP[ext] || 'other'];
}
function safeName(name) {
  return (name.replace(/[^\w.\-\u4e00-\u9fff]+/g, '_').slice(0, 120)) || 'file';
}
function mediaType(ext) {
  return {
    pdf: 'application/pdf', html: 'text/html; charset=utf-8', htm: 'text/html; charset=utf-8',
    png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif',
    webp: 'image/webp', svg: 'image/svg+xml', mp4: 'video/mp4', webm: 'video/webm',
    mp3: 'audio/mpeg', wav: 'audio/wav', txt: 'text/plain; charset=utf-8',
    md: 'text/plain; charset=utf-8', csv: 'text/csv; charset=utf-8',
    // OOXML（微软 Office 查看器依赖正确 MIME 渲染）
    docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    doc: 'application/msword', xls: 'application/vnd.ms-excel', ppt: 'application/vnd.ms-powerpoint',
  }[ext] || 'application/octet-stream';
}
// 微软 Office 在线预览（方案 D）：原件直链给 view.officeapps.live.com 渲染，无需转 PDF
// 限制：Word/PPT ≤10MB、Excel ≤5MB，且源文件必须公网可访问
const OFFICE_VIEWABLE = new Set(['doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx']);
const OFFICE_SIZE_LIMIT_MB = { doc: 10, docx: 10, ppt: 10, pptx: 10, xls: 5, xlsx: 5 };

function materialOut(m, origin) {
  const out = {
    id: m.id, name: m.name, ext: m.ext, kind: m.kind, size: m.size,
    category: m.category,
    addedAt: m.created_at ? new Date(m.created_at).getTime() : null,
    url: `/api/v1/materials/${m.id}/file`,
  };
  if (m.preview_key) {
    // 已有转好的 PDF 副本：优先用（更快更稳）
    out.original_kind = m.kind;
    out.original_url = out.url;
    out.kind = 'pdf';
    out.url = `/api/v1/materials/${m.id}/file?preview_copy=1&preview=1`;
  } else if (OFFICE_VIEWABLE.has(m.ext) && origin) {
    const limit = (OFFICE_SIZE_LIMIT_MB[m.ext] || 10) * 1024 * 1024;
    if (m.size && m.size <= limit) {
      out.original_kind = m.kind;
      out.original_url = out.url;
      out.kind = 'pdf';   // 让前端走 iframe 分支渲染 embed 页
      out.preview_via = 'officeapps';
      // URL 末尾带扩展名是微软查看器的硬性要求；&preview=1 用于让 compat.js 不再追加参数
      const src = encodeURIComponent(`${origin}/api/v1/materials/${m.id}/file.${m.ext}?preview=1`);
      out.url = `https://view.officeapps.live.com/op/embed.aspx?src=${src}&preview=1`;
    }
  }
  return out;
}
function boardOut(b) {
  return {
    id: b.id, name: b.name, client: b.client || '', note: b.note || '',
    createdAt: b.created_at ? new Date(b.created_at).getTime() : null,
    materialIds: (() => { try { return JSON.parse(b.material_ids || '[]'); } catch { return []; } })(),
  };
}

app.get(`${API}/materials/bundle`, async (c) => {
  const origin = new URL(c.req.url).origin;
  const ms = await d1all(c, 'SELECT * FROM material_file ORDER BY created_at DESC');
  const bs = await d1all(c, 'SELECT * FROM material_board ORDER BY created_at DESC');
  return c.json(ok({ materials: ms.map((m) => materialOut(m, origin)), boards: bs.map(boardOut) }));
});

app.post(`${API}/materials/upload`, async (c) => {
  // 鉴权（双轨，2026-09c 按产品决策调整）：管理员 JWT 优先；
  // 访客携带操作口令（X-Upload-Passcode / X-Delete-Passcode = env.DELETE_PASSCODE）也可上传，
  // 并受每 IP 每日 50 个文件的配额限制；未配置口令的部署自动禁用访客上传（fail-closed）
  let actor = 'admin';
  const auth = c.req.header('authorization') || '';
  if (auth.toLowerCase().startsWith('bearer ')) {
    await requireAdmin(c);
  } else {
    const ip = await verifyGuestPasscode(c, 'upload');
    // 修复(2026-09e 审计#2)：解析包体前先查 Content-Length（+64KB 容纳 multipart 边界开销），
    // 超限直接拒绝，避免超大包体先整缓冲进内存才报 413
    const cl = Number(c.req.header('content-length') || 0);
    if (cl > MAX_SIZE + 64 * 1024) {
      throw new Biz(BizCode.PARAM_ERROR, '文件超过 25MB 限制', 413);
    }
    const day = new Date().toISOString().slice(0, 10);
    let q = uploadQuota.get(ip);
    if (!q || q.day !== day) { q = { day, count: 0 }; }
    if (q.count >= UPLOAD_DAILY_LIMIT) {
      throw new Biz(BizCode.TOO_MANY, '今日上传数量已达上限（50 个/天）', 429);
    }
    q.count++; uploadQuota.set(ip, q);
    if (uploadQuota.size > 10000) {  // 修复(2026-09e 审计#5)：过期项清扫
      for (const [k, v] of uploadQuota) { if (v.day !== day) uploadQuota.delete(k); }
    }
    actor = 'guest';
  }
  const form = await c.req.formData();
  const file = form.get('file');
  // 修复(2026-09e 审计#7)：分类长度与 PATCH 路径对齐（32 字符）
  const category = String(form.get('category') || '其他').slice(0, 32) || '其他';
  const migrateId = form.get('migrate_id') ? String(form.get('migrate_id')) : null;
  if (!file || typeof file === 'string') throw new Biz(BizCode.PARAM_ERROR, '缺少文件');
  const buf = await file.arrayBuffer();
  if (buf.byteLength > MAX_SIZE) throw new Biz(BizCode.PARAM_ERROR, '文件超过 25MB 限制', 413);
  if (!buf.byteLength) throw new Biz(BizCode.PARAM_ERROR, '空文件');

  // 迁移模式（管理员）：保留原 id 与 stored_name，把文件字节写入 KV
  // 修复(2026-09e 审计#1 HIGH)：此前迁移分支可被持口令访客触达——可静默覆写任意资料字节、
  // 不留审计、不校验类型，构成投毒链。现强制管理员 JWT（迁移是纯管理员运维功能），
  // 并补审计、按原 ext 设置 KV contentType
  if (migrateId) {
    await requireAdmin(c);
    if (!/^[0-9a-f]{20}$/i.test(migrateId)) throw new Biz(BizCode.PARAM_ERROR, 'migrate_id 格式错误');
    const m = await d1first(c, 'SELECT * FROM material_file WHERE id=?', migrateId);
    if (m) {
      await c.env.MATERIALS.put(m.stored_name, buf, { httpMetadata: { contentType: mediaType(m.ext) } });
      await writeAudit(c, {
        actor: 'admin', action: 'UPDATE', resource: 'material_bytes', resourceId: m.id,
        before: { name: m.name, size: m.size, ext: m.ext },
        after: { name: m.name, size: buf.byteLength, ext: m.ext },
      });
      return c.json(ok(materialOut(m)));
    }
  }

  const name = file.name || 'unnamed';
  const [ext, kind] = detect(name);
  const dup = await d1first(
    c, 'SELECT * FROM material_file WHERE name=? AND size=?', name, buf.byteLength
  );
  if (dup) return c.json(ok(materialOut(dup)));
  const mid = crypto.randomUUID().replace(/-/g, '').slice(0, 20);
  const stored = `${mid}__${safeName(name)}`;
  await c.env.MATERIALS.put(stored, buf, {
    httpMetadata: { contentType: mediaType(ext) },
  });
  await d1run(
    c,
    `INSERT INTO material_file (id,name,ext,kind,size,category,stored_name,preview_key,created_at)
     VALUES (?,?,?,?,?,?,?,?,?)`,
    mid, name, ext, kind, buf.byteLength, category || '其他', stored, null, nowIso()
  );
  await writeAudit(c, {
    actor, action: 'UPLOAD', resource: 'material', resourceId: mid,
    before: null, after: { name, size: buf.byteLength, category: category || '其他' },
  });
  const m = await d1first(c, 'SELECT * FROM material_file WHERE id=?', mid);
  return c.json(ok(materialOut(m)));
});

// 带扩展名的直链（微软 Office 查看器要求 src 以文件扩展名结尾）：/materials/{id}/file.pptx
app.get(`${API}/materials/:id/:file`, async (c, next) => {
  const f = c.req.param('file') || '';
  const dot = f.lastIndexOf('.');
  const ext = dot >= 0 ? f.slice(dot + 1).toLowerCase() : '';
  if (!f.startsWith('file.') || !['doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'pdf'].includes(ext)) {
    return next();
  }
  return downloadImpl(c);
});

app.get(`${API}/materials/:id/file`, async (c) => downloadImpl(c));

async function downloadImpl(c) {
  const m = await d1first(c, 'SELECT * FROM material_file WHERE id=?', c.req.param('id'));
  if (!m) throw new Biz(BizCode.NOT_FOUND, '资料不存在', 404);
  const wantCopy = c.req.query('preview_copy') === '1';
  let key, isCopy = false;
  if (wantCopy) {
    if (!m.preview_key) {
      throw new Biz(
        BizCode.NOT_FOUND,
        CONVERTIBLE.has(m.ext) ? '该文件类型暂不支持在线预览，请下载后查看' : '预览副本尚未生成',
        404
      );
    }
    key = m.preview_key; isCopy = true;
  } else {
    key = m.stored_name;
  }
  // 修复(2026-09)：流式直通（此前 arrayBuffer 全量进 Worker 内存，多人并发下载大文件易 OOM）
  // 注意：KV get(type:'stream') 直接返回 ReadableStream（{value} 包装是 R2 的行为）
  const stream = await c.env.MATERIALS.get(key, { type: 'stream' });
  if (!stream) throw new Biz(BizCode.NOT_FOUND, '文件已丢失', 404);
  const ext = isCopy ? 'pdf' : m.ext;
  const preview = c.req.query('preview') === '1';
  const disp = `${preview ? 'inline' : 'attachment'}; filename*=UTF-8''${encodeURIComponent(m.name)}`;
  const headers = {
    'Content-Type': isCopy ? 'application/pdf' : mediaType(ext),
    'Content-Disposition': disp,
    'X-Content-Type-Options': 'nosniff',   // 修复(2026-09)：防 MIME 嗅探
    'Cache-Control': 'public, max-age=300',
  };
  if (!isCopy && m.size) headers['Content-Length'] = String(m.size);
  // 修复(2026-09)：html/htm/svg 一律附带 CSP sandbox（无 allow-scripts → 脚本禁用、
  // 强制独立源），配合前端 iframe 沙箱双重防线，封死"上传恶意 HTML → 同源 XSS"链
  if (!isCopy && HTML_LIKE.has(ext)) {
    headers['Content-Security-Policy'] = 'sandbox';
  }
  return new Response(stream, { headers });
}

app.patch(`${API}/materials/:id`, async (c) => {
  await requireAdmin(c);
  const body = await c.req.json().catch(() => ({}));
  const m = await d1first(c, 'SELECT * FROM material_file WHERE id=?', c.req.param('id'));
  if (!m) throw new Biz(BizCode.NOT_FOUND, '资料不存在', 404);
  if (body && body.category) {
    await d1run(c, 'UPDATE material_file SET category=? WHERE id=?', String(body.category).slice(0, 32), m.id);
    // 修复(2026-09)：分类变更为硬约束敏感操作，补审计留痕
    await writeAudit(c, {
      action: 'UPDATE', resource: 'material_category', resourceId: m.id,
      before: { category: m.category }, after: { category: String(body.category).slice(0, 32) },
    });
  }
  const fresh = await d1first(c, 'SELECT * FROM material_file WHERE id=?', m.id);
  return c.json(ok(materialOut(fresh)));
});

app.delete(`${API}/materials/:id`, async (c) => {
  // 鉴权（双轨，2026-09b/09c）：① 管理员 JWT（优先）② 访客操作口令（与上传同一口令）
  // 口令错误每 IP 15 分钟 10 次限流；全部删除行为写入审计（admin/guest 区分）
  let actor = 'admin';
  const auth = c.req.header('authorization') || '';
  if (auth.toLowerCase().startsWith('bearer ')) {
    await requireAdmin(c);
  } else {
    await verifyGuestPasscode(c, c.req.param('id'));
    actor = 'guest';
  }
  const m = await d1first(c, 'SELECT * FROM material_file WHERE id=?', c.req.param('id'));
  if (!m) throw new Biz(BizCode.NOT_FOUND, '资料不存在', 404);
  // 先删元数据再删文件（若 D1 失败会留下"文件已丢失"的悬空元数据；
  // KV 删除失败只会留下不可见的孤儿字节，危害更小）
  await d1run(c, 'DELETE FROM material_file WHERE id=?', m.id);
  await writeAudit(c, {
    actor, action: 'DELETE', resource: 'material', resourceId: m.id,
    before: { name: m.name, size: m.size, category: m.category }, after: null,
  });
  try { await c.env.MATERIALS.delete(m.stored_name); } catch (e) { console.warn('KV 删除失败:', e); }
  if (m.preview_key) { try { await c.env.MATERIALS.delete(m.preview_key); } catch (e) { console.warn(e); } }
  const bs = await d1all(c, 'SELECT * FROM material_board');
  for (const b of bs) {
    const ids = (() => { try { return JSON.parse(b.material_ids || '[]'); } catch { return []; } })();
    if (ids.includes(m.id)) {
      await d1run(c, 'UPDATE material_board SET material_ids=? WHERE id=?',
        JSON.stringify(ids.filter((x) => x !== m.id)), b.id);
    }
  }
  return c.json(ok({ deleted: m.id }));
});

// 管理员：为资料登记 PDF 预览副本（数据迁移/离线转换用）
app.put(`${API}/materials/:id/preview-file`, async (c) => {
  await requireAdmin(c);
  const m = await d1first(c, 'SELECT * FROM material_file WHERE id=?', c.req.param('id'));
  if (!m) throw new Biz(BizCode.NOT_FOUND, '资料不存在', 404);
  const form = await c.req.formData();
  const file = form.get('file');
  if (!file || typeof file === 'string') throw new Biz(BizCode.PARAM_ERROR, '缺少预览文件');
  const buf = await file.arrayBuffer();
  if (!buf.byteLength) throw new Biz(BizCode.PARAM_ERROR, '空文件');
  // 修复(2026-09)：与主上传一致的大小限制（此前无上限，超大文件在 KV put 处报裸错误）
  if (buf.byteLength > MAX_SIZE) throw new Biz(BizCode.PARAM_ERROR, '预览文件超过 25MB 限制', 413);
  const key = `${m.stored_name}.preview.pdf`;
  await c.env.MATERIALS.put(key, buf);
  await d1run(c, 'UPDATE material_file SET preview_key=? WHERE id=?', key, m.id);
  await writeAudit(c, {
    action: 'UPDATE', resource: 'material_preview', resourceId: m.id,
    before: null, after: { preview_key: key, size: buf.byteLength },
  });
  const fresh = await d1first(c, 'SELECT * FROM material_file WHERE id=?', m.id);
  return c.json(ok(materialOut(fresh)));
});

// ---------- 看板 boards ----------
app.post(`${API}/materials/boards`, async (c) => {
  await requireAdmin(c); // 修复(2026-09)：原 FastAPI 缺失此鉴权（summary 却写"管理员"），此处补齐
  const body = await c.req.json().catch(() => ({}));
  const name = String(body.name || '').trim();
  if (!name) throw new Biz(BizCode.PARAM_ERROR, '看板名称必填');
  const id = body.id || crypto.randomUUID().replace(/-/g, '').slice(0, 20);
  const exists = await d1first(c, 'SELECT id FROM material_board WHERE id=?', id);
  if (exists) throw new Biz(BizCode.CONFLICT, '看板 id 已存在', 409);
  await d1run(
    c,
    `INSERT INTO material_board (id,name,client,note,material_ids,created_at) VALUES (?,?,?,?,?,?)`,
    id, name.slice(0, 128), String(body.client || '').slice(0, 128),
    String(body.note || '').slice(0, 255),
    JSON.stringify(Array.isArray(body.materialIds) ? body.materialIds : []),
    nowIso()
  );
  const b = await d1first(c, 'SELECT * FROM material_board WHERE id=?', id);
  await writeAudit(c, {
    action: 'CREATE', resource: 'board', resourceId: id,
    before: null, after: { name, client: String(body.client || ''), materialIds: body.materialIds || [] },
  });
  return c.json(ok(boardOut(b)));
});

app.patch(`${API}/materials/boards/:id`, async (c) => {
  await requireAdmin(c); // 修复(2026-09)：补齐鉴权（与 DELETE 一致）
  const body = await c.req.json().catch(() => ({}));
  const b = await d1first(c, 'SELECT * FROM material_board WHERE id=?', c.req.param('id'));
  if (!b) throw new Biz(BizCode.NOT_FOUND, '看板不存在', 404);
  const next = {
    name: body.name !== undefined && String(body.name).trim() ? String(body.name).trim().slice(0, 128) : b.name,
    client: 'client' in body ? String(body.client || '').slice(0, 128) : b.client,
    note: 'note' in body ? String(body.note || '').slice(0, 255) : b.note,
    material_ids: Array.isArray(body.materialIds)
      ? JSON.stringify(body.materialIds.map(String)) : b.material_ids,
  };
  await d1run(
    c, 'UPDATE material_board SET name=?,client=?,note=?,material_ids=? WHERE id=?',
    next.name, next.client, next.note, next.material_ids, b.id
  );
  const fresh = await d1first(c, 'SELECT * FROM material_board WHERE id=?', b.id);
  await writeAudit(c, {
    action: 'UPDATE', resource: 'board', resourceId: b.id,
    before: { name: b.name, client: b.client, note: b.note, materialIds: boardOut(b).materialIds },
    after: { name: next.name, client: next.client, note: next.note, materialIds: boardOut(fresh).materialIds },
  });
  return c.json(ok(boardOut(fresh)));
});

app.delete(`${API}/materials/boards/:id`, async (c) => {
  await requireAdmin(c);
  const b = await d1first(c, 'SELECT * FROM material_board WHERE id=?', c.req.param('id'));
  if (!b) throw new Biz(BizCode.NOT_FOUND, '看板不存在', 404);
  await d1run(c, 'DELETE FROM material_board WHERE id=?', b.id);
  await writeAudit(c, {
    action: 'DELETE', resource: 'board', resourceId: b.id,
    before: { name: b.name, client: b.client }, after: null,
  });
  return c.json(ok({ deleted: b.id }));
});

// ---------- 探活 ----------
app.get(`${API}/healthz`, (c) => c.json({
  status: 'ok',
  ts: Math.floor(Date.now() / 1000),
  // 部署验收用：true 表示 ADMIN_PASSWORD/JWT_SECRET 已配置（不泄露任何值）
  auth_configured: !!(c.env.ADMIN_PASSWORD && c.env.JWT_SECRET),
}));

// Pages Functions 入口：必须导出 onRequest（而非 Workers 的 default.fetch）
export const onRequest = (context) =>
  app.fetch(context.request, context.env, context.ctx);
