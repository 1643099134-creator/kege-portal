// 共享库：响应壳 / 业务异常 / JWT / 鉴权 / D1 助手
export const BizCode = {
  OK: 0,
  PARAM_ERROR: 40001,
  UNAUTHORIZED: 40101,
  TOKEN_EXPIRED: 40102,
  FORBIDDEN: 40301,
  NOT_FOUND: 40401,
  CONFLICT: 40901,
  TOO_MANY: 42901,
  INTERNAL: 50001,
};

export class Biz extends Error {
  constructor(code, msg, http = 400, data = null) {
    super(msg);
    this.code = code;
    this.http = http;
    this.data = data;
  }
}

export function traceId() {
  return crypto.randomUUID().replace(/-/g, '').slice(0, 16);
}

export function ok(data = null, msg = 'ok') {
  return { code: 0, msg, data, trace_id: traceId() };
}

export function errBody(code, msg, data = null) {
  return { code, msg, data, trace_id: traceId() };
}

export function nowIso() {
  return new Date().toISOString();
}

// ---------- base64url / HMAC ----------
function bytesToB64url(bytes) {
  let bin = '';
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
function strToB64url(s) {
  return bytesToB64url(new TextEncoder().encode(s));
}
function b64urlToStr(s) {
  s = s.replace(/-/g, '+').replace(/_/g, '/');
  while (s.length % 4) s += '=';
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return new TextDecoder().decode(out);
}
function b64urlToBytes(s) {
  s = s.replace(/-/g, '+').replace(/_/g, '/');
  while (s.length % 4) s += '=';
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
async function hmacSha256(secret, data) {
  const key = await crypto.subtle.importKey(
    'raw', new TextEncoder().encode(secret),
    { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']
  );
  return new Uint8Array(await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(data)));
}

// ---------- JWT（HS256，与原 pyjwt 互不依赖，独立签发）----------
export async function createToken(secret, minutes = 1440) {
  const now = Math.floor(Date.now() / 1000);
  const payload = { sub: 'admin', iat: now, exp: now + minutes * 60, type: 'access' };
  const h = strToB64url(JSON.stringify({ alg: 'HS256', typ: 'JWT' }));
  const p = strToB64url(JSON.stringify(payload));
  const sig = bytesToB64url(await hmacSha256(secret, h + '.' + p));
  return `${h}.${p}.${sig}`;
}

export async function verifyToken(secret, token) {
  const parts = String(token || '').split('.');
  if (parts.length !== 3) throw new Biz(BizCode.UNAUTHORIZED, 'token 无效', 401);
  const [h, p, s] = parts;
  const expect = await hmacSha256(secret, `${h}.${p}`);
  const got = b64urlToBytes(s);
  if (expect.length !== got.length) throw new Biz(BizCode.UNAUTHORIZED, 'token 无效', 401);
  let diff = 0;
  for (let i = 0; i < expect.length; i++) diff |= expect[i] ^ got[i];
  if (diff !== 0) throw new Biz(BizCode.UNAUTHORIZED, 'token 无效', 401);
  let payload;
  try { payload = JSON.parse(b64urlToStr(p)); }
  catch { throw new Biz(BizCode.UNAUTHORIZED, 'token 无效', 401); }
  if (payload.exp && payload.exp < Math.floor(Date.now() / 1000)) {
    throw new Biz(BizCode.TOKEN_EXPIRED, 'token 已过期', 401);
  }
  if (payload.sub !== 'admin') throw new Biz(BizCode.FORBIDDEN, '无权限', 403);
  return payload;
}

export async function requireAdmin(c) {
  // 修复(2026-09)：秘密 fail-closed——未配置 JWT_SECRET 时拒绝服务，
  // 绝不回退到公开默认值（否则任何人可离线伪造 admin token）
  const secret = c.env.JWT_SECRET;
  if (!secret) throw new Biz(BizCode.INTERNAL, '服务器未配置密钥（JWT_SECRET），拒绝服务', 500);
  const auth = c.req.header('authorization') || '';
  if (!auth.toLowerCase().startsWith('bearer ')) {
    throw new Biz(BizCode.UNAUTHORIZED, '缺少 Authorization 头', 401);
  }
  return verifyToken(secret, auth.slice(7).trim());
}

// ---------- D1 助手 ----------
export async function d1all(c, sql, ...args) {
  const { results } = await c.env.DB.prepare(sql).bind(...args).all();
  return results || [];
}
export async function d1first(c, sql, ...args) {
  return await c.env.DB.prepare(sql).bind(...args).first();
}
export async function d1run(c, sql, ...args) {
  return await c.env.DB.prepare(sql).bind(...args).run();
}

// ---------- 审计 ----------
// 保留期：7 天（企业合规），到期日志在写入/读取审计时惰性清理（幂等，走 idx_audit_time 索引）
const AUDIT_RETENTION_MS = 7 * 24 * 60 * 60 * 1000;

// 惰性清理：删除超过保留期的审计日志。失败不阻断主流程（清理属后台维护）。
export async function purgeAudit(c) {
  try {
    await d1run(
      c,
      'DELETE FROM audit_log WHERE created_at < ?',
      new Date(Date.now() - AUDIT_RETENTION_MS).toISOString()
    );
  } catch (e) {
    // 忽略清理失败，仅保留现有日志
  }
}

export async function writeAudit(c, { actor = 'admin', action, resource, resourceId, before, after }) {
  const ip = c.req.header('cf-connecting-ip') || c.req.header('x-forwarded-for') || null;
  const ua = (c.req.header('user-agent') || '').slice(0, 256);
  await d1run(
    c,
    `INSERT INTO audit_log (actor, action, resource, resource_id, before, after, ip, ua, created_at)
     VALUES (?,?,?,?,?,?,?,?,?)`,
    actor, action, resource, resourceId,
    before ? JSON.stringify(before) : null,
    after ? JSON.stringify(after) : null,
    ip, ua, nowIso()
  );
  await purgeAudit(c);
}
