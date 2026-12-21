#!/usr/bin/env bash
# 在项目 runtime/ 内准备全部开发依赖（与本机环境隔离），可重复执行，已有的会跳过：
#   uv → Python 3.13 → 后端依赖 → Node + pnpm → 前端依赖 → Camoufox 浏览器
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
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

# 旧环境若引用项目外的解释器或包存储，删掉重建
venv_py="$ROOT/backend/.venv/bin/python"
if [ -L "$venv_py" ] && [[ "$(readlink -f "$venv_py")" != "$EZ_AI_RUNTIME"/* ]]; then
  echo "后端虚拟环境使用了项目外的 Python，重建"
  rm -rf "$ROOT/backend/.venv"
fi
modules="$ROOT/frontend/node_modules/.modules.yaml"
if [ -f "$modules" ] && ! grep -q "$EZ_AI_RUNTIME/cache/pnpm-store" "$modules"; then
  echo "前端依赖链接到项目外的 pnpm 存储，重装"
  rm -rf "$ROOT/frontend/node_modules"
fi

echo "后端依赖"
(cd "$ROOT/backend" && uv python install && uv sync --extra browser)

echo "前端依赖"
(cd "$ROOT/frontend" && pnpm install --frozen-lockfile)

if (cd "$ROOT/backend" && uv run python -c "from app.browser.camoufox import CamoufoxProvider as P; raise SystemExit(not P().available()[0])"); then
  echo "Camoufox 已就绪：$EZ_AI_CAMOUFOX_DIR"
else
  echo "下载 Camoufox 浏览器到 $EZ_AI_CAMOUFOX_DIR"
  (cd "$ROOT/backend" && uv run python -m app.browser.cli fetch)
fi
echo "完成。交互使用前先执行：source ./env.sh"
