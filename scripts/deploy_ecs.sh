#!/usr/bin/env bash
# 阿里云 ECS 一键安全更新脚本：拉取 GitHub 最新代码、重新构建前端并重启服务。
# 不会触碰 /opt/zhiyu/.env、/opt/zhiyu/data/ 数据库或 /opt/zhiyu/models/ 模型权重。

set -euo pipefail

APP_DIR="${ZHIYU_DIR:-/opt/zhiyu}"
BRANCH="${ZHIYU_BRANCH:-main}"

cd "$APP_DIR"

echo "[1/5] 同步最新代码 ($BRANCH)..."
git fetch origin "$BRANCH"
git checkout "$BRANCH"
git pull --ff-only origin "$BRANCH"

echo "[2/5] 安装/校验前端依赖..."
pnpm install --frozen-lockfile

echo "[3/5] 编译 Next.js 生产构建..."
pnpm build

echo "[4/5] 重启系统服务..."
systemctl restart zhiyu-voice zhiyu-api zhiyu-web
nginx -t
systemctl reload nginx

echo "[5/5] 健康检查 (最多等待 20 秒)..."
for item in \
  "http3000|http://127.0.0.1:3000/" \
  "https3001|https://127.0.0.1:3001/" \
  "api|http://127.0.0.1:8000/health" \
  "voice|http://127.0.0.1:8010/health"
do
  name="${item%%|*}"
  url="${item#*|}"
  code="000"
  for _ in $(seq 1 20); do
    code="$(curl -sk --max-time 2 -o /dev/null -w '%{http_code}' "$url" || true)"
    if [[ "$code" == "200" ]]; then
      break
    fi
    sleep 1
  done
  echo "  ${name}: ${code}"
done
