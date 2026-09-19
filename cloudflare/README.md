# kege-portal · Cloudflare 部署与运维手册

架构：**Cloudflare Pages（静态前端）+ Pages Functions（Hono 后端）+ D1（元数据）+ Workers KV（资料文件，单文件 ≤25MB）**

> 旧 Docker/FastAPI/nginx 架构（含 kege-api 转换容器的 compose 定义）已整体归档至 `_legacy/`，
> 与本目录的活跃代码无关；根 [README.md](../README.md) 是全仓库总览。

## 1. 本地开发与测试

```powershell
cd cloudflare
npm install
npm run schema:local        # 建表（幂等）
npm run seed:local          # 灌种子数据（6 分组/系统清单）
npm run dev                 # wrangler pages dev，端口 8799，自动读取 .dev.vars
npm test                    # api_test + sync_multidevice_test（全部走本地，不碰生产）
```

`.dev.vars` 仅本地使用（ADMIN_PASSWORD=admin123 / JWT_SECRET=本地值），已列入 .gitignore，禁止提交。

## 2. 首次部署（一次性）

```powershell
npx wrangler login

# 2.1 创建资源并把 id 回填到 wrangler.toml
npx wrangler d1 create kege-portal-db
npx wrangler kv namespace create MATERIALS
# → 将输出中的 database_id / kv id 填入 wrangler.toml 对应字段

# 2.2 建表 + 种子（remote）
npm run schema:remote
npm run seed:remote

# 2.3 创建 Pages 项目
npx wrangler pages project create kege-portal

# 2.4 设置生产 secrets（必做！代码 fail-closed：未设置时登录与所有管理接口直接 500）
npx wrangler pages secret put ADMIN_PASSWORD --project-name kege-portal
npx wrangler pages secret put JWT_SECRET --project-name kege-portal   # ≥32 位随机串
npx wrangler pages secret put DELETE_PASSCODE --project-name kege-portal  # 访客上传/删除共享操作口令（不设置则访客上传/删除均不可用，fail-closed）

# 2.5 部署（自动 bump 前端 compat 版本号）
npm run deploy
```

## 3. 部署验收清单

```powershell
# 1) healthz 必须返回 auth_configured:true（false = secrets 未配置）
curl https://<pages域名>/api/v1/healthz

# 2) 匿名（不带 JWT 且不带口令）上传必须 403
curl -i -F file=@x.txt https://<pages域名>/api/v1/materials/upload   # 期望 403

# 3) 管理后台登录（真实密码）→ 资料页/审计页可打开
```

## 4. 日常升级与回滚

```powershell
npm run deploy                       # 升级（自动替换 ?v= 时间戳）
npx wrangler pages deployment list   # 列出历史版本
npx wrangler pages deployment rollback <deployment-id>   # 秒级回滚
```

## 5. 安全模型（整改后）

| 项 | 现状 |
|---|---|
| 资料上传 | **双轨**：管理员 JWT，或访客携带操作口令 `X-Upload-Passcode`（每 IP 每日 50 个文件配额）；无口令设备仅本地保存 |
| 资料删除 | **双轨**：管理员 JWT，或访客携带同一操作口令 `X-Delete-Passcode`（env `DELETE_PASSCODE`，未配置则访客上传/删除均禁用）；口令错误每 IP 15 分钟 10 次限流；全部操作入审计（admin/guest 区分） |
| 看板写 | 仅管理员 JWT |
| 秘密 | fail-closed：未配置 ADMIN_PASSWORD/JWT_SECRET 时登录与管理接口拒绝服务（healthz 可验收） |
| 登录 | 每 IP 15 分钟 10 次失败限流 + 登录成败入审计日志 |
| XSS | html/htm/svg 文件响应强制 `Content-Security-Policy: sandbox`（禁脚本）+ `X-Content-Type-Options: nosniff`；前端 iframe 沙箱无 allow-same-origin；管理后台无内联 onclick 拼接 |
| CORS | 仅同源/本机开发反射 Origin，无 credentials |
| 静态页面 | `public/_headers` 注入限制性 CSP（白名单 cdnjs/Google Fonts/officeapps）、nosniff、Referrer-Policy、Permissions-Policy；`migrate_id` 迁移路径仅限管理员（防持口令访客覆写资料字节） |
| 匿名提交 | 问卷每 IP 5 条/小时限流；操作口令错误每 IP 15 分钟 10 次限流 |
| 审计 | materials 上传/删除/分类/字节覆写(migrate)、boards CRUD、systems/groups CRUD、登录与口令失败事件全部留痕；**日志保留 7 天自动清理**（惰性 purge：写入与读取审计时删除过期行）；`GET /admin/audit-logs?page=&page_size=`（≤200/页），管理台展示操作者（admin/guest/anonymous）+ 北京时间 + 翻页 |

## 6. 运维注意事项

- **资料备份**：KV 无 point-in-time 恢复。定期（建议每周）导出：
  `npx wrangler d1 export kege-portal-db --remote --output=backup.sql`（元数据）+
  管理员脚本拉取 KV 文件清单（materials/bundle → 逐个下载）。
- **监控**：Cloudflare Dashboard → Workers/Pages → Logs 开启 Workers Logs；
  可用外部拨测探 `/api/v1/healthz`。
- **Office 预览**：点击「查看」优先用已登记的 PDF 副本（浏览器内直接预览，零第三方依赖）。
  **自动补转**：本机任务计划程序 `kege-preview-backfill` 每 30 分钟运行
  `scripts\backfill-task.ps1` → 把无 PDF 副本的 Office 文件用本机 Docker（kege-api 容器内 LibreOffice）
  转换并登记。Docker 未运行时该轮自动跳过；日志在 `cloudflare/logs/backfill.log`（2MB 自动轮转）。
  管理员密码读本机 `cloudflare\.secrets\admin_pwd`（不入库、不参与部署）；
  手动立即补转：`powershell -File scripts\backfill-task.ps1`。
  无副本的 Office 文件在补转完成前走微软 view.officeapps.live.com 兜底（大陆访问不稳定属已知降级）。
- **wrangler 版本**：package.json 锁定 4.80（本机 Node 20 上限）；`wrangler kv:namespace create` 是 v3 旧语法，v4 用 `wrangler kv namespace create`。
- **限制**：单文件 25MB；并发同名同大小上传依赖"先查后插"去重，极小概率产生重复记录（仅管理员操作，风险可控）。
