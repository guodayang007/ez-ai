#!/usr/bin/env bash
# 重启后端（1020）与前端（1021），以后台进程运行，关闭终端/会话也不会断开。
# 用 setsid 让服务进入独立的会话与进程组：调用方（终端、Agent 的命令会话）结束时连带杀进程组也影响不到服务。
# 日志：logs/backend.log、logs/frontend.log
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND_PORT="${EZ_AI_PORT:-1020}"
FRONTEND_PORT="${EZ_AI_FRONTEND_PORT:-1021}"
mkdir -p "$ROOT/logs"
# 只用项目 runtime/ 内的工具链与浏览器（见 env.sh），缺失时先运行 ./setup.sh
source "$ROOT/env.sh"
for tool in uv pnpm; do
  [ -x "$EZ_AI_RUNTIME/bin/$tool" ] || [ -x "$EZ_AI_RUNTIME/node/bin/$tool" ] || { echo "缺少项目内的 $tool，请先运行 ./setup.sh"; exit 1; }
done

stop_port() {
  local pids
  pids="$(lsof -ti "tcp:$1" -sTCP:LISTEN || true)"
  if [ -n "$pids" ]; then
    kill $pids 2>/dev/null || true
    for _ in $(seq 20); do lsof -ti "tcp:$1" -sTCP:LISTEN >/dev/null || break; sleep 0.5; done
    pids="$(lsof -ti "tcp:$1" -sTCP:LISTEN || true)"
    [ -n "$pids" ] && kill -9 $pids 2>/dev/null || true
  fi
}

stop_port "$BACKEND_PORT"
stop_port "$FRONTEND_PORT"

# 脱离当前会话启动：$1 工作目录，$2 日志文件，其余为命令
detach() {
  python3 - "$@" <<'PY'
import os, sys
cwd, log, *cmd = sys.argv[1:]
if os.fork():
    sys.exit(0)
os.setsid()
if os.fork():
    os._exit(0)
os.chdir(cwd)
fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
null = os.open(os.devnull, os.O_RDONLY)
os.dup2(null, 0); os.dup2(fd, 1); os.dup2(fd, 2)
os.execvp(cmd[0], cmd)
PY
}

detach "$ROOT/backend" "$ROOT/logs/backend.log" uv run python -m app --no-reload
detach "$ROOT/frontend" "$ROOT/logs/frontend.log" pnpm dev

wait_port() {
  for _ in $(seq 60); do lsof -ti "tcp:$1" -sTCP:LISTEN >/dev/null && return 0; sleep 0.5; done
  return 1
}
wait_port "$BACKEND_PORT" && echo "后端已启动：http://127.0.0.1:$BACKEND_PORT" || { echo "后端启动失败，见 logs/backend.log"; tail -20 "$ROOT/logs/backend.log"; exit 1; }
wait_port "$FRONTEND_PORT" && echo "前端已启动：http://localhost:$FRONTEND_PORT" || { echo "前端启动失败，见 logs/frontend.log"; tail -20 "$ROOT/logs/frontend.log"; exit 1; }
