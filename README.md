# kege-portal 项目资料总看板

企业级资料门户：公开面板 + 资料库（多设备同步）+ 管理后台。
**线上地址**：https://kege-portal.pages.dev

## 仓库结构

```
kege-portal/
├── cloudflare/     ★ 现行系统（唯一活跃代码，详见 cloudflare/README.md）
│   ├── functions/        后端 API（Hono，Pages Functions，单文件路由）
│   ├── public/           前端（内联 React 门户 + admin/ 管理台 + portal-compat.js 同步桥）
│   ├── scripts/          测试与运维脚本（api_test / sync_multidevice_test / backfill 等）
│   ├── schema.sql        D1 库表（9 张表）
│   └── wrangler.toml     D1 + KV 绑定
├── 数据备份/        资料迁移源（db_*.sql + materials_*.zip），import-materials.mjs 依赖，长期保留
├── _legacy/         旧 Docker/FastAPI 架构（已归档，仅历史参考；含 kege-api 转换容器定义）
└── .gitignore
```

## 快速上手（现行系统）

```powershell
cd cloudflare
npm install          # 安装依赖（wrangler 已锁定 4.80，适配 Node 20）
npm run dev          # 本地开发 http://127.0.0.1:8799
npm test             # 全量回归（契约+安全 75 项 + 多设备同步 16 项）
npm run deploy       # 自动 bump 前端版本号 → 部署 Cloudflare Pages
```

部署前置（一次性，见 cloudflare/README.md）：D1/KV 绑定、`ADMIN_PASSWORD` 与 `JWT_SECRET` 两个 Pages secrets。

## 核心能力

| 能力 | 说明 |
|---|---|
| 公开面板 | 6 分组系统清单、双轨任务看板、KPI、问卷（匿名可读可提交） |
| 资料库 | 25MB/文件，Cloudflare KV 持久存储，多设备 ≤12 秒自动同步 |
| 权限 | 管理员密码（JWT）；访客上传/删除需操作口令（env `DELETE_PASSCODE`）；看板写仅管理员 |
| 预览 | PDF 浏览器内直读；Office 自动转 PDF（本机计划任务 + LibreOffice 容器）；HTML/SVG 强制 CSP 沙箱 |
| 审计 | 上传/删除/改分类/看板/登录全部留痕，管理台可查 |

## 鉴权与秘密策略（红线）

- 密码/秘密**绝不写死在代码或脚本里**：生产用 `wrangler pages secret put`；本地用 `cloudflare/.dev.vars`；
  定时任务用 `cloudflare/.secrets/`（均已 gitignore，且 Pages 部署只上传 public/ 与 functions/）
- 后端 fail-closed：秘密缺失时登录与管理接口直接拒绝（healthz 上报 `auth_configured` 供验收）
- 全部写操作恒定时间比较 + 限流 + 审计

## 验收清单

```powershell
curl https://kege-portal.pages.dev/api/v1/healthz   # 期望 auth_configured:true
cd cloudflare; npm test                              # 91 项全过
```
