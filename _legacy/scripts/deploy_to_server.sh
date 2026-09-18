#!/usr/bin/env bash
# kege-portal 一键部署到云服务器（实现跨局域网访问）
#
# 用法：
#   ./deploy_to_server.sh <服务器IP> <SSH用户名> [SSH端口]
# 例：
#   ./deploy_to_server.sh 117.72.99.106 root 22
#
# 前提：
#   1. 服务器已装 Docker + Docker Compose（脚本会检测，未装会提示）
#   2. 有 SSH 访问权限（执行时会提示输密码；建议先配好 ssh-key）
#   3. 部署前先改强密码：编辑 kege-portal/.env 的 ADMIN_PASSWORD 与 JWT_SECRET
set -euo pipefail

HOST="${1:?用法: ./deploy_to_server.sh <IP> <用户名> [端口]}"
USER_="${2:?用法: ./deploy_to_server.sh <IP> <用户名> [端口]}"
PORT="${3:-22}"
LOCAL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
REMOTE_DIR="/opt/kege-portal"

echo "==> 打包 kege-portal（排除本地开发产物）"
TARFILE="/tmp/kege-portal-deploy.tar.gz"
tar -czf "$TARFILE" -C "$(dirname "$LOCAL_DIR")" \
  --exclude="kege-portal/services/api/.venv" \
  --exclude="kege-portal/services/api/backups" \
  --exclude="kege-portal/services/api/kege_portal.db" \
  --exclude="kege-portal/services/api/data" \
  --exclude="__pycache__" \
  --exclude="*.pyc" \
  --exclude=".git" \
  "$(basename "$LOCAL_DIR")"
echo "    包大小: $(du -h "$TARFILE" | cut -f1)"

echo "==> 上传到 $HOST"
scp -P "$PORT" "$TARFILE" "$USER_@$HOST:/tmp/"

echo "==> 远程解压 + 启动"
ssh -p "$PORT" "$USER_@$HOST" bash -s <<'REMOTE'
set -e
mkdir -p /opt && cd /opt
if [ -d kege-portal ]; then mv kege-portal kege-portal.bak.$(date +%s); fi
tar -xzf /tmp/kege-portal-deploy.tar.gz -C /opt/
cd /opt/kege-portal
if ! docker compose version >/dev/null 2>&1; then
  echo "!! 服务器未安装 Docker Compose，请先安装："
  echo "   curl -fsSL https://get.docker.com | bash"
  exit 1
fi
# 云服务器同样需要镜像加速（国内）
if [ ! -f /etc/docker/daemon.json ] || ! grep -q registry-mirrors /etc/docker/daemon.json; then
  mkdir -p /etc/docker
  echo '{"registry-mirrors":["https://docker.m.daocloud.io","https://docker.1ms.run"]}' > /etc/docker/daemon.json
  systemctl restart docker 2>/dev/null || service docker restart || true
  sleep 3
fi
docker compose up -d --build
sleep 8
docker compose ps
echo ""
echo "==> 部署完成。访问: http://$(curl -s ifconfig.me 2>/dev/null || echo 服务器IP)/"
REMOTE

echo "==> 清理本地临时包"
rm -f "$TARFILE"
echo "全部完成。记得：安全组放行 80 端口；浏览器打开 http://服务器IP 验证。"
