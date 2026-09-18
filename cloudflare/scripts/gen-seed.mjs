// 把 数据备份/db_*.sql（pg_dump COPY 格式）转换为 Cloudflare D1 可导入的 seed.sql
// 用法: node scripts/gen-seed.mjs [dump.sql] [out.sql]
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dir = dirname(fileURLToPath(import.meta.url));
const dumpPath = process.argv[2] || resolve(__dir, '../../数据备份/db_20260906_121508.sql');
const outPath = process.argv[3] || resolve(__dir, '../seed.sql');

const raw = readFileSync(dumpPath, 'utf8');
const lines = raw.split(/\r?\n/);

// 1) 提取所有 COPY 块
const blocks = {}; // table -> {cols, rows[]}
let cur = null;
for (const line of lines) {
  const m = line.match(/^COPY public\.(\w+) \(([^)]+)\) FROM stdin;$/);
  if (m) {
    cur = { table: m[1], cols: m[2].split(', ').map((s) => s.trim()), rows: [] };
    blocks[cur.table] = cur;
    continue;
  }
  if (line === '\\.') { cur = null; continue; }
  if (cur) cur.rows.push(line.split('\t'));
}

// 2) 值转换
function convVal(col, v) {
  if (v === '\\N') return null;
  if (col === 'is_active') return v === 't' ? 1 : 0;
  if (/^(created_at|updated_at|captured_at|submitted_at|submit_date)$/.test(col)) {
    if (!v) return null;
    if (col === 'submit_date') return v; // 纯日期
    // '2026-09-05 11:44:13.683339+08' 或 naive（视为 UTC）
    let iso;
    if (/[+-]\d{2}(:\d{2})?$/.test(v)) {
      // '2026-09-05 11:44:13.683339+08' → '2026-09-05T11:44:13.683339+08:00'
      let s = v.replace(' ', 'T');
      s = s.replace(/([+-])(\d{2})$/, '$1$2:00');
      iso = new Date(s).toISOString();
    } else {
      iso = new Date(v.replace(' ', 'T') + 'Z').toISOString();
    }
    return iso;
  }
  return v;
}
function sqlLit(v) {
  if (v === null) return 'NULL';
  const s = String(v);
  if (/^-?\d+(\.\d+)?$/.test(s)) return s; // 数字列直接输出字面量
  return "'" + s.replace(/'/g, "''") + "'";
}

const TABLES = ['sys_group', 'sys_item', 'task', 'kpi_snapshot',
  'survey_submission', 'audit_log', 'material_file', 'material_board'];

let out = `-- 由 scripts/gen-seed.mjs 从 ${dumpPath.split(/[\\/]/).pop()} 生成
-- 导入: wrangler d1 execute kege-portal-db --local|--remote --file=./seed.sql
`;
// material_file 表新增 preview_key 列（schema.sql 已有），dump 里没有 → 显式列名插入
for (const t of TABLES) {
  const b = blocks[t];
  if (!b) { out += `-- (dump 中无 ${t} 数据)\n`; continue; }
  if (!b.rows.length) { out += `-- ${t}: 0 行\n`; continue; }
  const cols = b.cols;
  for (const r of b.rows) {
    const vals = cols.map((c, i) => convVal(c, r[i]));
    out += `INSERT OR REPLACE INTO ${t} (${cols.join(',')}) VALUES (${vals.map(sqlLit).join(',')});\n`;
  }
  out += `-- ${t}: ${b.rows.length} 行\n`;
}

writeFileSync(outPath, out, 'utf8');
const counts = TABLES.map((t) => `${t}=${blocks[t]?.rows.length ?? 0}`).join(' ');
console.log('已生成', outPath);
console.log(counts);
