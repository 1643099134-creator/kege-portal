# kege-portal 数据维护指南（装数据 / 改数据 / 重置）

> 面向使用者的操作手册。不需要懂 Python，改数据只需动 Excel/CSV。

---

## 1. 现在装数据有三种方式

| 方式 | 适合场景 | 操作难度 |
|---|---|---|
| ① 改 CSV → import | 日常增删改系统/任务/KPI（**推荐**） | 改表格即可 |
| ② 改 `app/seed/data.py` | 全量重构种子内容 | 需懂代码 |
| ③ 管理后台 admin-ui（M4） | 在线点选编辑 | 尚未开发 |

---

## 2. 方式①：改 CSV 同步入库（推荐）

### 2.1 文件位置

```
kege-portal/services/api/app/seed/seed_data/
├── seed_groups.csv   # 6 个分组（num/title/subtitle/sort_order）
├── seed_items.csv    # 66 个系统条目（group_num/name/icon/url/description/is_active/sort_order）
├── seed_tasks.csv    # 22 个任务（title/owner/track/status/deadline/sort_order）
└── seed_kpis.csv     # 4 个 KPI（code/label/value/unit/note）
```

- 编码为 UTF-8 带 BOM，**直接用 Excel 双击打开不会乱码**。
- 这些 CSV 同时也是「当前库的导出快照」，改完保存即可。

### 2.2 常用操作

先进入工作目录：

```bash
cd kege-portal/services/api
VENV=.venv/Scripts/python.exe   # Git Bash 写法；CMD/PowerShell 直接用 .venv\Scripts\python.exe
```

**① 把库里最新数据导出成 CSV**（先导出再改，保证 CSV 与库一致）：

```bash
"$VENV" -m app.seed.manage_seed export
```

**② 用 Excel 编辑 CSV**（加行 = 新增系统；改 url/名称 = 更新；删行 = 该条不会被删除，只是不更新，见 §3 注意事项）

**③ 同步入库**（幂等：存在的按名称匹配后更新，不存在的新增）：

```bash
"$VENV" -m app.seed.manage_seed import
```

**④ 清空重灌**（危险操作，见 §4）：

```bash
"$VENV" -m app.seed.run --reset     # 清空 + 自动重灌 data.py 的种子
"$VENV" -m app.seed.manage_seed import   # 如想灌 CSV 内容而不是 data.py，再跑一次 import
```

### 2.3 各表「身份字段」规则（import 按它判断是新增还是更新）

| 表 | 身份字段 | 含义 |
|---|---|---|
| seed_groups | `num` | 同编号 = 同一组，改 title 会更新 |
| seed_items | `group_num` + `name` | 同组同名 = 同一条目，改 url/icon 会更新 |
| seed_tasks | `title` | 同标题 = 同一任务，改状态/负责人会更新 |
| seed_kpis | `code` | app/compute/model/revenue 四个固定码 |

> ⚠️ 改名字 = 生成一条新记录。想重命名条目，先删旧行、加新行，然后手动在后台/库里删旧条（或用 --reset 重灌）。

### 2.4 task 的 status 合法值

`pending`（待启动）/ `progress`（进行中）/ `done`（已完成）/ `risk`（风险）

---

## 3. 注意事项

1. **import 只做「新增 + 更新」，不做删除**。CSV 里删掉的行，库里的记录会保留。需要删除请走 M4 管理后台，或用 `--reset`。
2. **改了 data.py 而不是 CSV**：直接跑 `"$VENV" -m app.seed.run` 即可，upsert 机制会把改动同步进库，**不再需要删库**（旧版行为）。
3. **KPI 的 value 是数字**，Excel 编辑时别加千分位逗号（如 `2,847,392` 会解析失败）。
4. **CSV 用 Excel 保存后**请确认仍是 CSV 格式（不要存成 .xlsx）。
5. 数据库位置：本地是 `services/api/kege_portal.db`（SQLite）；docker 部署走 Postgres，命令相同但需在容器内执行。

---

## 4. `--reset` 会动哪些表（风险说明）

**⚠️ 此操作清空数据后重灌，问卷提交与审计日志不受影响，但系统/任务/KPI 的手工改动会丢失。**

| 表 | --reset 行为 |
|---|---|
| sys_group / sys_item / task / kpi_snapshot | 清空 → 重灌 data.py 种子 |
| survey_submission（问卷提交） | **保留** |
| audit_log（审计日志） | **保留** |

---

## 5. 验证数据是否生效

```bash
# 1) 看库行数
"$VENV" -c "import sqlite3;c=sqlite3.connect('kege_portal.db');[print(t,c.execute(f'select count(*) from {t}').fetchone()[0]) for t in ('sys_group','sys_item','task','kpi_snapshot')]"

# 2) 起 API 看实时数据（页面接管的就是这个接口）
"$VENV" -m uvicorn app.main:app --port 8000
# 浏览器打开 http://127.0.0.1:8000/api/v1/dashboard/bundle
```

前端静态页通过 `portal-compat.js` 拉取 `/api/v1/dashboard/bundle`，API 有新数据页面即显示新数据；接不上时回退静态兜底。
