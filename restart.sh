#!/usr/bin/env bash
# 重启开发环境：后端（1020，含 noVNC 浏览器画面 1023）与前端（1021）都在 Docker 容器里运行。
# 容器由 Docker 守护进程托管（restart: unless-stopped），与终端/会话无关，关闭终端也不会停；Docker Desktop 重启后自动拉起。
# 日志：logs/backend.log、logs/frontend.log（也可用 docker compose logs -f）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
mkdir -p logs

docker info >/dev/null 2>&1 || { echo "Docker 未运行，请先启动 Docker Desktop"; exit 1; }
docker volume inspect ez-ai_camoufox >/dev/null 2>&1 || { echo "开发环境尚未准备，请先运行 ./setup.sh"; exit 1; }

# 重启会中断正在运行或暂停（调试暂停 / 人工检查点）的执行，浏览器现场随之丢失。有这类执行时默认不重启，--force 强制
if [ "${1:-}" != "--force" ]; then
  active="$(curl -fsS -m 3 -H 'X-User-Id: admin' http://127.0.0.1:1020/api/executions 2>/dev/null \
    | python3 -c 'import json,sys
for e in json.load(sys.stdin):
    if e["status"] in ("running", "waiting_for_user"):
        print("  %s  %s  %s" % (e["code"], e["status"], e["workflow_name"]))' 2>/dev/null || true)"
  if [ -n "$active" ]; then
    echo "有执行正在运行或暂停，重启会中断它们："
    echo "$active"
    echo "等它们结束（或在页面上结束调试）后再重启；确定要重启请运行 ./restart.sh --force"
    exit 1
  fi
fi

# 加密密钥保存在 macOS 钥匙串（服务 ez-ai / 账户 vault-key），容器里没有钥匙串，由这里取出后传入
service="${EZ_AI_KEYCHAIN_SERVICE:-ez-ai}"
if [ -z "${EZ_AI_VAULT_KEY:-}" ]; then
  EZ_AI_VAULT_KEY="$(security find-generic-password -s "$service" -a vault-key -w 2>/dev/null || true)"
  if [ -z "$EZ_AI_VAULT_KEY" ]; then
    # Fernet 密钥：32 字节随机数的 URL 安全 base64
    EZ_AI_VAULT_KEY="$(openssl rand 32 | base64 | tr '+/' '-_')"
    security add-generic-password -s "$service" -a vault-key -w "$EZ_AI_VAULT_KEY" -U
    echo "已生成加密密钥并存入钥匙串"
  fi
fi
export EZ_AI_VAULT_KEY

# 本机直接运行（./setup.sh --local）的服务会占着端口，先停掉。只停 python / node / uv 进程：
# 容器运行时这些端口由 Docker Desktop 的端口转发进程监听，绝不能误杀（否则 Docker Desktop 会整个退出）
for port in 1020 1021 1022 1023; do
  for pid in $(lsof -ti "tcp:$port" -sTCP:LISTEN 2>/dev/null || true); do
    case "$(basename "$(ps -o comm= -p "$pid" 2>/dev/null)")" in
      python* | node | uv) kill "$pid" 2>/dev/null || true ;;
    esac
  done
done

docker compose up -d --build --force-recreate --remove-orphans

wait_http() {
  for _ in $(seq 120); do curl -fsS -o /dev/null "$1" 2>/dev/null && return 0; sleep 1; done
  return 1
}
if wait_http "http://127.0.0.1:1020/api/health"; then
  echo "后端已启动：http://127.0.0.1:1020（浏览器画面：http://127.0.0.1:1023/vnc.html）"
else
  echo "后端启动失败，见 logs/backend.log"; tail -20 logs/backend.log; exit 1
fi
if wait_http "http://127.0.0.1:1021/"; then
  echo "前端已启动：http://127.0.0.1:1021"
else
  echo "前端启动失败，见 logs/frontend.log"; tail -20 logs/frontend.log; exit 1
fi
