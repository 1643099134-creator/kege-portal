# 项目资料总看板（kege-portal）— 现状梳理与 M0–M7 路线图

> 文档用途：在动手完善前，先对齐「现在有什么 / 缺什么 / 下一步做什么」。
> 已确认的方向决策：① 先出梳理与路线图，暂不改代码；② 前端总看板保持现有静态页，靠 `portal-compat.js` 兼容层接后端，不重建前端源码。

---

## 0. 一句话结论

项目**骨架已立、后端核心可用、但「能用的管理后台」几乎为零**。前端是一个写死的静态展示页，后端 API（M0–M3）已具备读/写/鉴权能力，唯独缺一个真正能让人去编辑内容的 Vue3 管理界面，以及若干已知的接线 bug。把它变成「完整项目」的重心在 **M4（做出 admin-ui）** 与 **M3.5（修接线缺陷）**。

---

## 1. 项目定位与架构

「项目资料总看板」= 凯格咨询的对外展示 + 对内运营面板。前端静态页保持不动，周边补齐后端、管理后台与部署。

```
浏览器
  │
  ├─ nginx (:80)
  │    ├─ /                        → 静态托管总看板 HTML（项目资料总看板(1)(1).html，不改动）
  │    ├─ /api/v1/*                → api-service (FastAPI :8000)
  │    ├─ /admin/*                 → admin-ui (Vue3 :8080)  ← 目前为空，仅有静态原型
  │    └─ /docs                    → Swagger UI
  │
  └─ portal-compat.js（由 nginx 注入到静态 HTML 的 </body> 前）
       把写死的 Hero 数字 / 系统链接 / KPI / 任务看板 / 问卷提交「接管」为后端实时数据
       接 API 失败时自动回退为静态展示
```

技术栈：FastAPI + SQLAlchemy(async) + SQLite(`kege_portal.db`，部署可换 Postgres) + Alembic + JWT（单管理员密码）。前端静态页为 Vite+React 单文件构建。

---

## 2. 当前完成度（M0–M3，已 ✅）

| 里程碑 | 内容 | 状态 | 说明 |
|---|---|---|---|
| M0 | 仓库骨架 + docker-compose + 探活 | ✅ | `/healthz`、`/readyz` 就绪，可接监控 |
| M1 | 数据模型 + Alembic + seed | ✅ | 66 系统 / 6 组 / 22 任务 / 4 KPI 已 seed |
| M2 | 公开读接口 + 前端兼容层 | ✅ | `/dashboard/bundle` 等；`portal-compat.js` 接管机制存在 |
| M3 | 单密码登录 + JWT + 写接口中间件 + 最简管理页 | ✅(骨架) | 写接口有鉴权与审计；管理页仅有 login + `tasks.html` 原型 |

### 后端接口清单（已实现）
- 公开（无需鉴权）：
  - `GET /api/v1/dashboard/bundle` 一次拿全部快照（stats/systems/kpis/tasks）
  - `GET /api/v1/dashboard/systems`、`/tasks`、`/kpis`
- 管理员（Bearer JWT）：
  - `POST /api/v1/auth/login`（单密码 → JWT）
  - `PATCH /api/v1/admin/tasks/{id}`（乐观锁 `version`，冲突返 409）
  - `PUT  /api/v1/admin/kpis`（批量追加 KPI 快照）
  - `PATCH /api/v1/admin/systems/{id}`
  - `POST /api/v1/admin/surveys`（**公开**匿名提交）
  - `GET  /api/v1/admin/surveys`（分页列表）、`GET /api/v1/admin/audit-logs`

---

## 3. 数据模型

| 模型 | 关键字段 | 现状 |
|---|---|---|
| `SystemGroup` | name, sort_order | seed 6 组（行业） |
| `SystemItem` | name, icon, url, description, is_active, sort_order, group_id | seed 66 条 |
| `Task` | title, owner, track(domestic/overseas), status(pending/progress/done/risk), deadline, version | seed 22 条 |
| `KpiSnapshot` | code(compute/model/app/revenue), label, value, unit, note, captured_at | 每 code 取最新一条 |
| `SurveySubmission` | dept, name, phone, submit_date, 答卷字段(A1–F4…) | 提交即存 |
| `AuditLog` | actor, action, resource, before/after, ip, ua | 写操作留痕 |

---

## 4. 已知缺陷与风险（按优先级）

### 🔴 P0 — 问卷提交接口错位（会导致功能失效）
`deploy/nginx/html/portal-compat.js` 第 178 行 `takeoverSurvey()` 把问卷提交到
`POST /dashboard/surveys`，但**实际端点只在 `POST /api/v1/admin/surveys`**（且为公开）。
→ 走兼容层提交问卷会 **404**。修复：把 `/dashboard/surveys` 改为 `/admin/surveys`（一行）。

### 🟠 P1 — 前端源文件版本不一致
- 桌面 `项目资料总看板(1)(1).html`：`<title>凯格咨询资料看板</title>`
- `kege-portal/portal.html`：`<title>凯格咨询 — AI智能系统全景展示</title>`
两者 URL、标题、构建时间不同，疑似两次不同构建。**必须指定一个 canonical 源**，否则 nginx 托管与本地预览会出现「看的不是同一版」。
→ 建议：以对外要用的那一版为准，统一放入 `kege-portal` 并由 nginx 托管（可保留原名并在 README 锁定，或重命名为稳定名）。

### 🟡 P2 — 接管钩子需实跑验证
`portal-compat.js` 依赖原 HTML 中的 DOM 钩子：`.sys-item` / `.sys-item-name`、
`[data-hero-stat]`、`#kpi-compute`(compute/model/app/revenue)、`.task-card` / `[data-task]`。
已确认这些 class 在构建产物中存在（桌面 HTML 126 处、portal.html 136 处匹配），但**必须本地起服后看 console 是否打印 `[kege-portal] 数据已接管…`**，确认真正绑定而非静默回退。

### 🟢 P3 — 使用前置条件（设计如此，需文档化）
直接双击 `file://` 打开是**纯静态**，必须整套 nginx+api 跑起来才是「活」数据。需在 README/使用说明里写清。

---

## 5. 路线图建议（M4–M7）

### M3.5 — 接线修复（✅ 已完成 2026-09-04）
- [x] 修 P0 问卷接口错位：`/dashboard/surveys` → `/admin/surveys`；且兼容层不再依赖不存在的 `collectForm()`，改为自行收集（DOM 当前值优先，`dx_questionnaire_data`/`dx_questionnaire_mobile` localStorage 草稿兜底；`date→submit_date`、题号转小写）
- [x] 修 **P0 部署级缺陷**（本次新发现）：nginx 无 sub_filter 注入，compose 原挂载的桌面版 HTML 没有 compat.js 引用，接管永远不会生效 → compose 改挂载注入版 `./portal.html`，脚本版本号 v3→v4
- [x] P1 版本统一结论：**桌面 `项目资料总看板(1)(1).html` = 内容源（canonical）**，`kege-portal/portal.html` = 内容+注入 compat 脚本的部署产物（与桌面版 diff 仅 2 行：BOM + script 标签）
- [x] 本地实跑验证（全部通过）：
  - `dev_local.py`（:8001）`/api/v1/dashboard/bundle` 返回 code=0，66 系统/6 组/22 任务/4 KPI
  - 启动时 seed 幂等 upsert 全部走 update 分支（6/66/22/4 行数不变）
  - API 直提问卷 → 入库字段完整（a1/b3/f4）
  - **浏览器真实 E2E**（agent-browser + Edge）：控制台输出「[kege-portal] 数据已接管： 66 系统 / 22 任务 / 4 KPI」；写 localStorage 草稿后触发 saveFile → 问卷成功入库（dept/a2/f1 映射正确）
  - 新增 `services/api/local_preview.py`：本地一键预览（静态页 + /api 反代 :8001 → http://127.0.0.1:8082/portal.html）
- 备注：页面内含桌面/手机两套问卷工具，但第二段 `<script>` 因 `const fields` 重复声明在浏览器中 SyntaxError 不执行，实际生效的只有桌面版（键 `dx_questionnaire_data`）——手机版表单在当前 HTML 中为死代码，如需启用需另行处理

### M3.6 — 种子数据维护通道（✅ 已完成 2026-09-04）
- [x] `app/seed/run.py` 改为**幂等 upsert**（按自然键匹配：组按 `num`、系统按 `组+name`、任务按 `title`、KPI 按 `code`），重复跑不产生脏数据，改动会更新而非跳过
- [x] 支持 `--reset` 开关：清空 sys_group/sys_item/task/kpi_snapshot 后重灌（不动 survey_submission / audit_log）
- [x] 新增 `app/seed/manage_seed.py` 命令行工具：`export`（库→CSV）/ `import`（CSV→库）/ `reset`
- [x] 生成 4 份 Excel 可直接编辑的 CSV（`app/seed/seed_data/`：seed_groups/seed_items/seed_tasks/seed_kpis.csv，UTF-8 BOM 不乱码）
- [x] 实跑验证：export→import 幂等、受控修改 URL 后 import 生效、--reset+重灌行数正确（6/66/22/4）
- 详细用法见 `docs/SEED-GUIDE.md`

### M4 — 管理后台核心 CRUD（✅ 已完成 2026-09-04，采用单文件方案）
> 方案调整：未用 Vue3 脚手架（避免引入 node 构建链），改为**零依赖单文件 `deploy/nginx/html/admin/index.html`**（约 21KB，原生 JS），与 nginx 部署结构天然契合。

- [x] 登录：`POST /auth/login` → JWT 存 `kege_admin_token`，401 自动登出
- [x] 任务看板：22 任务分双轨展示，行内编辑标题/负责/截止/状态/排序，乐观锁 `version`（409 冲突提示并刷新）
- [x] 系统管理：6 分组/66 条目，行内改名称/地址/说明/排序/启用；**新增条目**（POST）、**删除条目**（DELETE，确认后执行）；分组标题/副标题编辑
- [x] KPI 管理：4 卡片展示当前值，改数值 → `PUT /admin/kpis` 追加快照（保留历史）
- [x] **后端补齐端点**：`POST /admin/systems`、`DELETE /admin/systems/{id}`、`PATCH /admin/groups/{id}`（均含审计）
- [x] **后端修复**：`BizException` 此前返回 `{"detail":…}` 不带业务码 → main.py 增加异常处理器统一套壳（409/404/401 前端可识别）

### M5 — 问卷与审计中心（✅ 已完成 2026-09-04，并入同一后台）
- [x] 问卷列表：分页 + total，`GET /admin/surveys` 增加全量**答案明细**
- [x] 明细弹窗：逐题查看答案
- [x] 导出 CSV（UTF-8 BOM，Excel 直接打开）
- [x] 审计日志页：最近 200 条，动作染色（CREATE/UPDATE/DELETE），before/after JSON 变更展示
- [x] 验证：API 级 9 项断言全过 + 浏览器 E2E（登录→5 标签遍历→界面改任务状态→问卷明细）全过，截图 `docs/admin-ui-preview.png`
- [x] 测试数据已清理（问卷 0 条、KPI 恢复 89456、任务状态回 pending）

### M6 — 内容生产与媒体（资料看板库真实存储 ✅ 2026-09-04）
> 用户确认前端保持原 HTML 样子（资料看板库页面），把「Demo 版·数据存浏览器」升级为真实服务器存储。方案：**IndexedDB 双向同步桥**（`portal-compat.js` takeoverMaterials），原 HTML 仍一行不改。

- [x] **后端 materials 模块**：`GET /materials/bundle`（公开）、`POST /materials/upload`（公开 multipart，≤20MB）、`GET /materials/{id}/file`（公开下载/预览）、`PATCH /materials/{id}`（改分类）、`DELETE /materials/{id}`、看板 POST/PATCH/DELETE（写操作需管理员 JWT）。文件落盘 `services/api/data/materials/`，元数据入 SQLite（material_file / material_board）
- [x] **同步桥**（compat.js，脚本版本 v7）：
  - 拉：服务器资料 → 写入浏览器 IndexedDB（记录带 `url` 字段，页面直接用 url 预览/下载）；变更后自动刷新一次页面
  - 推：页面导入的文件（origin==="local"）→ 12 秒内自动上传服务器；记录 本地ID→服务器ID 映射
  - 删：本地删除已同步资料 → 同步删服务器副本（**需在 /admin/ 登录过产生 token**；未登录/离线时保留待办重试，不丢失）
  - 边界：内置演示资料（origin==="sample"）不同步；离线时页面照常可用
- [x] 验证（全过）：API 级 7 项断言；浏览器 E2E——拉取（服务器文件出现在页面）、推送（本地导入 12s 内自动上传）、删除（本地删→服务器删，console 确认）
- [x] local_preview.py 代理补齐 DELETE 方法与二进制/下载透传（此前 DELETE 返回 501 导致同步删除静默失败）

### M6.1 — 收尾增强（✅ 2026-09-04）
- [x] **看板(boards)跨设备同步**（compat v9）：本地新建看板推送服务器（沿用本地 id 免映射，材料引用换算成服务器 id）；拉取按 id upsert、成员并集合并（本地优先，内置资料引用保留）；本地删除 → 同步删服务器；服务器删除 → 移除本地。修复：删除同步必须先于拉取执行，否则会被拉取"复活"
- [x] **KPI 历史趋势图**：后端 `GET /admin/kpis/history`（按 code 分组快照，每指标留最近 50 点）；admin KPI 页新增趋势区（零依赖 SVG 折线 + 最新点标注）
- [x] **admin 资料管理标签**：服务器资料清单（名称/分类/类型/大小/时间）、在线查看、删除（删除后各设备看板自动同步移除）
- [x] **数据库自动备份**：`services/api/backup_db.py`（SQLite 在线 backup API，不锁库；备份到 `backups/`，默认保留 30 份自动清理）。定时执行见脚本头部说明（Windows 计划任务 schtasks 示例）
- [x] 验证：KPI 历史 API 断言、admin 两标签浏览器 E2E、看板推送/删除同步 E2E（console「看板已上传/服务器看板已删除」）；测试数据全部清理
- [ ] 待做：系统图标/封面图上传、看板成员增删的增量同步（当前仅创建时推送成员，之后并集合并）

### M7 — 生产化与体验
- [x] 自动备份 `kege_portal.db`（✅ backup_db.py，见 M6.1）
- [ ] HTTPS（需域名与证书，部署时配置）
- [ ] CI、移动端适配与无障碍
- [ ] 分享/SEO（静态页 meta 完善）
- [ ] 运维文档 + 监控告警（接已有 `/healthz` `/readyz`）
- [ ] （可选）与 `kege-backend` 统一身份/导航

---

## 6. 决策记录（本次确认）
- 前端总看板**保持现有静态页**，不重建前端源码；继续靠 `portal-compat.js` 兼容层接 API。
- 装数据方案定为 **B 先 + A 后**：先做幂等 seed + CSV 维护通道（✅ 已完成，见 M3.6），后续再排期 M4 admin-ui 在线增删改。
- 种子内容**以现有 data.py 的 66 系统/22 任务/4 KPI 为准**，后续在其基础上增改。

## 7. 建议的下一步动作（等你拍板）
1. 先做 **M3.5 接线修复**（最小风险、立竿见影，修 P0+P1+P2 验证）——我可直接改 `portal-compat.js` 并出一份「本地起服验证清单」。
2. 或先进入 **M4 admin-ui** 搭建（工作量最大，但才是「完整项目」的核心）。
3. 或仅把本文档作为基线，你再补充业务侧需求（还要哪些板块/角色/流程）后我重排优先级。
