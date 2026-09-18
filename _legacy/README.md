# kege-portal（已归档：旧 Docker/FastAPI 架构）

> ⚠️ **本目录已归档（2026-09-13）**：以下内容描述的是项目早期的 Docker + FastAPI + Postgres + nginx 架构，
> **已不再维护、不再部署**。现行系统在根目录 [cloudflare/](../cloudflare/README.md)（Cloudflare Pages + Functions + D1 + KV）。
> 保留本目录仅作历史参考。
>
> **唯一活跃依赖**：现行系统的 PDF 补转脚本（cloudflare/scripts/backfill-preview.mjs）依赖本目录
> `docker-compose.yml` 定义的 **kege-api 容器**（内置 LibreOffice）。需要补转预览时：
> `cd _legacy && docker compose up -d api`。
>
> **安全提醒**：原根目录 `.env` 内含真实密钥（含 MCP_TOKEN），已随归档移入本目录且被 .gitignore 排除；
> 如该 token 曾外发，建议轮换。

---

「项目资料总看板」企业级补齐项目。前端保持 `项目资料总看板(1)(1).html` 不动，本仓库提供完整的后端 + 管理后台 + 部署。

## 架构

```
nginx (:80)
├─ /                  → 静态托管总看板 HTML（无改动）
├─ /api/v1/*          → api-service (FastAPI :8000)
├─ /admin/*           → admin-ui (Vue 3 :8080)
└─ /docs              → Swagger UI
```

## 快速开始

```bash
# 1. 复制环境变量
cp .env.example .env

# 2. 启动（首次会自动跑迁移 + seed）
docker compose up -d --build

# 3. 打开浏览器
# 公开面板  http://localhost/项目资料总看板(1)(1).html
# Swagger    http://localhost:8000/docs
# 管理后台  http://localhost:8080  （账号：.env 里的 ADMIN_PASSWORD）
```

## 目录结构

```
kege-portal/
├── docker-compose.yml
├── .env.example
├── services/
│   ├── api/                  # FastAPI 后端
│   └── admin-ui/             # 管理后台（已完成：单文件版位于 deploy/nginx/html/admin/）
├── deploy/
│   ├── nginx/
│   └── postgres/
└── docs/
```

## 最小切片（M0-M3）

| M | 内容 | 状态 |
|---|---|---|
| M0 | 仓库骨架 + docker-compose + /healthz | ✅ |
| M1 | 数据模型 + Alembic + seed 66 系统/22 任务/4 KPI | ✅ |
| M2 | 公开读接口 + 前端兼容层 | ✅ |
| M3 | 单密码登录 + JWT + 写接口中间件 + 最简管理页 | ✅ |

后续 M4-M7 迭代。

## 鉴权

单一管理员密码，存于 `.env` 的 `ADMIN_PASSWORD`，与 `kege-backend` 共享。
所有写接口必须带 `Authorization: Bearer <token>`，公开读接口无需鉴权。

## 与 kege-backend 的关系

- **同源密码**：共用 `ADMIN_PASSWORD` 和 `JWT_SECRET`，运维只需记一个
- **独立服务**：本项目端口 8000，可与 kege-backend（也是 8000）通过 docker network 隔离或修改端口
- **独立数据库**：`kege_portal` DB，与 `kege_files.db` 物理隔离
