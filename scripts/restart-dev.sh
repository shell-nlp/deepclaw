#!/usr/bin/env bash
# 一键重启 DeepClaw 本地开发前后端。
# 用法：
#   bash scripts/restart-dev.sh
# 可选环境变量：
#   BACKEND_PORT=7869 FRONTEND_PORT=3000 TIMEOUT_SECONDS=60

set -u

BACKEND_PORT="${BACKEND_PORT:-7869}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"
TIMEOUT_SECONDS="${TIMEOUT_SECONDS:-60}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
TMP_DIR="$ROOT_DIR/.tmp"
mkdir -p "$TMP_DIR"

# Git Bash 下优先使用 Windows 原生命令
is_windows() {
  case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*) return 0 ;;
    *) return 1 ;;
  esac
}

listening_pids() {
  local port="$1"
  if is_windows; then
    netstat -ano -p tcp 2>/dev/null \
      | awk -v p=":$port" '$1 == "TCP" && $2 ~ p"$" && $4 == "LISTENING" {print $5}' \
      | sort -u
  else
    (command -v lsof >/dev/null 2>&1 && lsof -ti tcp:"$port" -sTCP:LISTEN 2>/dev/null) || true
  fi
}

stop_port() {
  local port="$1"
  local pids
  pids="$(listening_pids "$port")"
  if [ -z "$pids" ]; then
    echo "Port $port is not in use."
    return 0
  fi
  for pid in $pids; do
    [ -z "$pid" ] && continue
    echo "Stopping process $pid on port $port ..."
    if is_windows; then
      taskkill //PID "$pid" //T //F >/dev/null 2>&1 || true
    else
      kill -9 "$pid" >/dev/null 2>&1 || true
    fi
  done
}

wait_http() {
  local name="$1"
  local url="$2"
  local deadline=$(( $(date +%s) + TIMEOUT_SECONDS ))
  while [ "$(date +%s)" -lt "$deadline" ]; do
    if curl -fsS --max-time 5 "$url" >/dev/null 2>&1; then
      echo "$name is ready: $url"
      return 0
    fi
    sleep 0.5
  done
  echo "$name did not become ready within ${TIMEOUT_SECONDS}s."
  return 1
}

stop_port "$BACKEND_PORT"
stop_port "$FRONTEND_PORT"
sleep 1

cd "$ROOT_DIR" || exit 1
nohup uv run python -m deepclaw.main \
  >"$TMP_DIR/backend-dev.log" 2>"$TMP_DIR/backend-dev.err.log" &
backend_pid=$!
echo "$backend_pid" >"$TMP_DIR/backend.pid"

(
  cd "$ROOT_DIR/frontend" || exit 1
  nohup pnpm dev \
    >"$TMP_DIR/frontend-dev.log" 2>"$TMP_DIR/frontend-dev.err.log" &
  echo $! >"$TMP_DIR/frontend.pid"
)
frontend_pid="$(cat "$TMP_DIR/frontend.pid" 2>/dev/null || true)"

echo "Started backend pid=$backend_pid, frontend pid=$frontend_pid"

backend_ready=0
frontend_ready=0
wait_http "Backend" "http://127.0.0.1:$BACKEND_PORT/health" && backend_ready=1
wait_http "Frontend" "http://127.0.0.1:$FRONTEND_PORT" && frontend_ready=1

if [ "$backend_ready" -ne 1 ]; then
  echo "--- backend stderr tail ---"
  tail -n 40 "$TMP_DIR/backend-dev.err.log" 2>/dev/null || true
fi
if [ "$frontend_ready" -ne 1 ]; then
  echo "--- frontend stderr tail ---"
  tail -n 40 "$TMP_DIR/frontend-dev.err.log" 2>/dev/null || true
fi

if [ "$backend_ready" -eq 1 ] && [ "$frontend_ready" -eq 1 ]; then
  exit 0
fi
exit 1
