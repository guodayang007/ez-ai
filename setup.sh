#!/usr/bin/env bash
# 准备开发环境（可重复执行，已有的会跳过）：
#   ./setup.sh           构建 Docker 镜像 → 后端依赖 + Camoufox 浏览器 → 前端依赖（都在 Docker 卷里）
#   ./setup.sh --local   另外在本机 $EZ_AI_RUNTIME（默认 /Volumes/1T/env/ez-ai）装一套工具链，供 IDE 补全/本机调试用
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

docker info >/dev/null 2>&1 || { echo "Docker 未运行，请先启动 Docker Desktop"; exit 1; }
echo "构建镜像"
docker compose build
echo "后端依赖与 Camoufox 浏览器"
docker compose run --rm --no-deps -T backend prepare
echo "前端依赖"
docker compose run --rm --no-deps -T frontend prepare
echo "Docker 开发环境已就绪，运行 ./restart.sh 启动"

[ "${1:-}" = "--local" ] || exit 0

# ---- 本机工具链（可选）：uv、Python、Node、pnpm、缓存全部放在 $EZ_AI_RUNTIME ----
# shellcheck source=env.sh
source "$ROOT/env.sh"
UV_VERSION="${UV_VERSION:-0.14.0}"
NODE_VERSION="${NODE_VERSION:-22.24.0}"
PNPM_VERSION="${PNPM_VERSION:-12.30.1}"

case "$(uname -s)" in Darwin) os=darwin ;; Linux) os=linux ;; *) echo "不支持的系统 $(uname -s)"; exit 1 ;; esac
case "$(uname -m)" in arm64 | aarch64) arch=arm64; uv_arch=aarch64 ;; x86_64) arch=x64; uv_arch=x86_64 ;; *) echo "不支持的架构"; exit 1 ;; esac
uv_target="$uv_arch-$([ "$os" = darwin ] && echo apple-darwin || echo unknown-linux-gnu)"

mkdir -p "$EZ_AI_RUNTIME/bin"
if [ ! -x "$EZ_AI_RUNTIME/bin/uv" ]; then
  echo "安装 uv $UV_VERSION"
  curl -fsSL "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-$uv_target.tar.gz" |
    tar -xz -C "$EZ_AI_RUNTIME/bin" --strip-components 1
fi
if [ ! -x "$EZ_AI_RUNTIME/node/bin/node" ]; then
  echo "安装 Node $NODE_VERSION"
  mkdir -p "$EZ_AI_RUNTIME/node"
  curl -fsSL "https://nodejs.org/dist/v$NODE_VERSION/node-v$NODE_VERSION-$os-$arch.tar.xz" |
    tar -xJ -C "$EZ_AI_RUNTIME/node" --strip-components 1
fi
if [ ! -x "$EZ_AI_RUNTIME/node/bin/pnpm" ]; then
  echo "安装 pnpm $PNPM_VERSION"
  npm install -g --no-fund --no-audit "pnpm@$PNPM_VERSION"
fi

# 本机 .venv / node_modules 若引用了 $EZ_AI_RUNTIME 之外的解释器或包存储（例如旧的项目内 runtime/），删掉重建
venv_py="$ROOT/backend/.venv/bin/python"
if [ -e "$ROOT/backend/.venv" ] && { [ ! -e "$venv_py" ] || [[ "$(readlink -f "$venv_py")" != "$EZ_AI_RUNTIME"/* ]]; }; then
  echo "后端虚拟环境不在当前运行时目录下，重建"
  rm -rf "$ROOT/backend/.venv"
fi
modules="$ROOT/frontend/node_modules/.modules.yaml"
if [ -f "$modules" ] && ! grep -q "$EZ_AI_RUNTIME/cache/pnpm-store" "$modules"; then
  echo "前端依赖链接到其他 pnpm 存储，重装"
  rm -rf "$ROOT/frontend/node_modules"
fi

echo "本机后端依赖"
(cd "$ROOT/backend" && uv python install && uv sync --extra browser)
echo "本机前端依赖"
(cd "$ROOT/frontend" && pnpm install --frozen-lockfile)
echo "本机工具链已就绪：${EZ_AI_RUNTIME}（使用前 source ./env.sh）"
