# kege-portal 部署指南（多人访问）

> 目标：让团队里更多的人使用资料看板。访问者**无需账号**，打开浏览器即可浏览/预览/下载资料；上传同样开放；删改管理需要管理员密码。

---

## 当前部署（本机 Docker，已验证通过）

| 组件 | 容器 | 说明 |
|---|---|---|
| nginx :80 | kege-nginx | 静态看板 + 反代 API |
| API :18000 | kege-api | FastAPI（容器内 8000，宿主映射 18000 避开 portainer） |
| Postgres | kege-postgres | 正式数据库（替代本地 SQLite） |
| Redis | kege-redis | 预留 |

**局域网访问地址**：`http://192.168.1.14`（自动跳转到看板）
**管理后台**：`http://192.168.1.14/admin/`（密码 admin123，生产环境务必改，见下）

已放行 Windows 防火墙入站 80 端口（规则名 `kege-portal-http`）。

## 日常运维命令（在 kege-portal 目录执行）

```bash
docker compose ps                 # 查看容器状态
docker compose logs -f api        # 看 API 日志
docker compose restart api        # 重启 API（改了代码后）
docker compose down               # 停止（数据在 pg_data 卷里，不会丢）
docker compose up -d              # 再次启动
```

## 必做的两件事

1. **Docker Desktop 开机自启**：Docker Desktop → Settings → General → 勾选 "Start Docker Desktop when you sign in"。容器配置了 `restart: unless-stopped`，Docker 起来后整套服务自动恢复。
2. **改管理员密码**：编辑 `kege-portal/.env`，加一行 `API_` 不需要——直接给 api 服务加环境变量。在 `docker-compose.yml` 的 api 服务下加：
   ```yaml
   environment:
     - ADMIN_PASSWORD=你的强密码
   ```
   然后 `docker compose up -d api`。同时把 `/admin/` 页面登录密码同步改掉。

## 数据与备份

- 正式数据在 **Postgres**（docker 卷 `pg_data`）；资料文件在 `services/api/data/materials/`（本机目录挂载进容器）。
- 备份：`cd kege-portal/services/api && ./.venv/Scripts/python.exe backup_db.py`（该脚本备份的是本地 SQLite；**生产 Postgres 备份**用：`docker exec kege-postgres pg_dump -U kege kege_portal > backup_$(date +%F).sql`，建议加 Windows 计划任务每天执行）。

## 本地 SQLite → Postgres 数据说明

种子数据（66 系统/22 任务/4 KPI）启动时自动灌入；用户看板「东信集团·战略调研」已迁移完成。以后新增资料/看板直接在生产地址操作即可，本地 SQLite（dev_local）仅作开发用。

## 部署到云服务器（可选，公网访问）

1. 服务器装 Docker + Compose，把 `kege-portal/` 目录整个传上去
2. `docker compose up -d --build`
3. 域名解析到服务器 IP，nginx 加 HTTPS 证书（或前面挂一层 Caddy/宝塔）
4. 防火墙/安全组放行 80/443

注意：国内服务器拉镜像慢，需配置镜像加速（本机已在 `~/.docker/daemon.json` 配置了 daocloud 等三个加速源）。

## 已知修复记录（首次部署踩坑）

- Postgres 首次启动 seed 竞态：分组未 flush 就关联条目 → `run.py` 已加 flush 修复
- material 表缺 alembic 迁移 → 已补 `0002_material`
- nginx 单文件挂载与目录挂载嵌套冲突（WSL2）→ portal.html 改挂 `/srv/portal.html` + `alias`
- 宿主 8000 被 portainer 占用 → API 映射改为 18000（`.env` 的 `API_PORT`）

---

## 方案 B：Cloudflare Tunnel 跨局域网访问（无需云服务器）

原理：本机运行 cloudflared，主动连接 Cloudflare 边缘节点，公网请求经隧道进到本机 nginx(:80)。不暴露端口、不需要公网 IP。

### 快速隧道（临时网址，无需账号，已验证可用）

```bash
C:/Users/Administrator/.workbuddy/bin/cloudflared/cloudflared.exe tunnel --url http://localhost:80
```

启动后控制台会输出 `https://xxxx.trycloudflare.com` 即公网地址。**注意：网址随机、重启会变**，只适合临时分享。

### 固定网址（正式使用，需要一个域名）

1. 注册 Cloudflare 账号，把你的域名 DNS 托管到 Cloudflare（免费）
2. Zero Trust 控制台 → Networks → Tunnels → Create tunnel，按提示在服务器上执行 `cloudflared service install <token>`（装成 Windows 服务，开机自启、固定网址如 `kb.你的域名.com`）
3. 在 Tunnel 的 Public Hostname 里把该域名映射到 `http://localhost:80`

### 方案对比

| | Cloudflare 快速隧道 | Cloudflare 固定隧道 | 云服务器部署 |
|---|---|---|---|
| 成本 | 0 | 域名费 ~¥50/年 | 服务器已有则 0 |
| 网址稳定 | 每次重启变化 | 固定 | 固定 |
| 依赖本机开机 | 是 | 是 | 否 |
| 国内访问速度 | 一般（2~3s 首载） | 一般 | 快 |
| 适用 | 临时分享 | 预算有限的小团队 | 正式生产 |

---

## WorkBuddy MCP 连接器（成员 AI 任务直接调用看板后端）

后端已内置 MCP 服务（端点 `/mcp`，令牌鉴权），提供 7 个工具：
`list_materials`（查资料）、`list_boards`（查看板）、`list_tasks`（查任务）、`get_kpis`（查指标）、
`set_task_status`（改任务状态）、`update_kpi`（更新 KPI 数值）、`get_help`（使用说明）。

### 成员接入步骤（每人一次，约 1 分钟）

1. WorkBuddy → **设置 → 连接器 / MCP 服务 → 添加自定义 MCP**
2. 地址填（令牌已带在 URL 里，直接整段复制）：
   - 内网：`http://192.168.1.14/mcp?token=<向管理员索取>`
   - 外网：`https://<公网隧道地址>/mcp?token=<同上>`
3. 保存后在对话里即可让 AI 调用，例如「把『摸底与方案』任务改成已完成」「现在 KPI 是多少」

### 管理员须知

- 令牌在 `kege-portal/.env` 的 `MCP_TOKEN`，改动后需 `docker compose up -d api` 生效并重新分发
- 写操作（改任务/改 KPI）走 MCP 视为管理员级操作，令牌请勿外传
- MCP 端点已同时通过 nginx（:80）与公网隧道暴露，SSE 已配置关闭缓冲
