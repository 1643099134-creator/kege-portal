# kege-portal 自动补转 PDF 预览副本 —— 计划任务入口
# 由 Windows 任务计划程序每 30 分钟调用；Docker 未运行时静默跳过。
# 管理员密码从本机文件读取（优先 cloudflare/.secrets/admin_pwd，其次 %USERPROFILE%\.kege\admin_pwd），
# 绝不写死在脚本或仓库代码里；.secrets/ 已列入 .gitignore，且 Pages 部署只上传 public/ 与 functions/。

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot          # cloudflare/
$pwdFiles = @(
  (Join-Path $root '.secrets\admin_pwd'),
  (Join-Path $env:USERPROFILE '.kege\admin_pwd')
)
$pwdFile = $pwdFiles | Where-Object { Test-Path $_ } | Select-Object -First 1
$logDir  = Join-Path $root 'logs'
$logFile = Join-Path $logDir 'backfill.log'

if (-not $pwdFile) { exit 0 }                     # 未配置密码：静默退出
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

# 日志轮转：超过 2MB 时重命名保留一份
if ((Test-Path $logFile) -and ((Get-Item $logFile).Length -gt 2MB)) {
  Move-Item $logFile ($logFile + '.1') -Force
}

$env:ADMIN_PASSWORD = (Get-Content $pwdFile -Raw).Trim()
$env:API_CONTAINER  = 'kege-api'

$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
"[$stamp] === 计划任务触发 ===" | Out-File $logFile -Append -Encoding utf8

try {
  $out = & node (Join-Path $root 'scripts\backfill-preview.mjs') 'https://kege-portal.pages.dev' 2>&1
  $out | ForEach-Object { "$_" } | Out-File $logFile -Append -Encoding utf8
} catch {
  "[$stamp] 执行异常: $_" | Out-File $logFile -Append -Encoding utf8
}
