#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${TEST_BASE_URL:-http://127.0.0.1:5000}"
START_APP="${START_APP:-0}"
PROJECT_ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_ROOT"

if [ "$START_APP" = "1" ]; then
    echo "[1/5] 启动 Docker Compose 应用..."
    docker-compose up -d --build
    echo "等待服务就绪..."
    for i in $(seq 1 30); do
        if curl -fsS --max-time 2 "$BASE_URL/api/docks" >/dev/null 2>&1; then
            break
        fi
        sleep 2
    done
fi

echo "[2/5] 安装测试依赖..."
python3 -m pip install --disable-pip-version-check -q -r tests/requirements.txt

echo "[3/5] 安装 Playwright Chromium 浏览器..."
python3 -m playwright install chromium

echo "[4/5] 运行 E2E 测试 (BaseUrl=$BASE_URL)..."
TEST_BASE_URL="$BASE_URL" python3 -m pytest tests -v --tb=short
