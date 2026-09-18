-- kege-portal Cloudflare D1 表结构（对齐原 Postgres 模型）
-- 时间戳统一存 UTC ISO 字符串（YYYY-MM-DDTHH:MM:SS.sssZ），保证字典序即时间序

CREATE TABLE IF NOT EXISTS sys_group (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  num TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  subtitle TEXT,
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE IF NOT EXISTS sys_item (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  group_id INTEGER NOT NULL REFERENCES sys_group(id),
  name TEXT NOT NULL,
  icon TEXT NOT NULL DEFAULT 'fas fa-robot',
  url TEXT,
  description TEXT,
  is_active INTEGER NOT NULL DEFAULT 1,
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  UNIQUE(group_id, name)
);
CREATE INDEX IF NOT EXISTS idx_sys_item_group_active ON sys_item(group_id, is_active);

CREATE TABLE IF NOT EXISTS task (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  owner TEXT,
  track TEXT NOT NULL DEFAULT 'domestic' CHECK(track IN ('domestic','overseas')),
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','progress','done','risk')),
  deadline TEXT,
  sort_order INTEGER NOT NULL DEFAULT 0,
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_task_track_status ON task(track, status);

CREATE TABLE IF NOT EXISTS kpi_snapshot (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL,
  label TEXT NOT NULL,
  value INTEGER NOT NULL DEFAULT 0,
  unit TEXT,
  note TEXT,
  captured_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_kpi_code_time ON kpi_snapshot(code, captured_at);

CREATE TABLE IF NOT EXISTS survey_submission (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dept TEXT, name TEXT, phone TEXT,
  submit_date TEXT,
  submitted_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  submitter_ip TEXT,
  a1 TEXT, a2 TEXT, a3 TEXT, a4 TEXT,
  b1 TEXT, b2 TEXT, b3 TEXT, b4 TEXT, b5 TEXT, b6 TEXT,
  c1 TEXT, c2 TEXT, c3 TEXT, c4 TEXT,
  d1 TEXT, d2 TEXT, d3 TEXT, d4 TEXT,
  e1 TEXT, e2 TEXT, e3 TEXT,
  f1 TEXT, f2 TEXT, f3 TEXT, f4 TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  actor TEXT NOT NULL DEFAULT 'admin',
  action TEXT NOT NULL,
  resource TEXT NOT NULL,
  resource_id TEXT,
  before TEXT,
  after TEXT,
  ip TEXT,
  ua TEXT,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_audit_resource ON audit_log(resource, resource_id);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_log(created_at);

CREATE TABLE IF NOT EXISTS material_file (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  ext TEXT DEFAULT '',
  kind TEXT DEFAULT 'other',
  size INTEGER DEFAULT 0,
  category TEXT DEFAULT '其他',
  stored_name TEXT NOT NULL,
  preview_key TEXT,               -- R2 中预转换 PDF 副本的 key（替代原磁盘 .preview.pdf）
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE IF NOT EXISTS material_board (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  client TEXT DEFAULT '',
  note TEXT DEFAULT '',
  material_ids TEXT DEFAULT '[]', -- JSON 数组
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
