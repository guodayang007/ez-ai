# 本机隔离环境（可选）。日常开发在 Docker 里进行（见 compose.yaml），只有需要在本机直接跑 uv / pnpm
# （IDE 补全、本机调试）时才用到：source 本文件后，工具链（uv、Python、Node、pnpm）、依赖缓存、Camoufox 浏览器、
# 临时文件全部落在 $EZ_AI_RUNTIME（默认 /Volumes/1T/env/ez-ai），不读写本机的 ~/.local、~/.cache、~/Library/Caches。
#   ./setup.sh --local         # 安装本机工具链
#   source ./env.sh            # 交互使用
# 换位置：先 export EZ_AI_ENV_DIR=/其他/目录 再 source
_ez_src="${BASH_SOURCE[0]:-}"
if [ -z "$_ez_src" ] && [ -n "${ZSH_VERSION:-}" ]; then eval '_ez_src="${(%):-%x}"'; fi
EZ_AI_ROOT="$(cd "$(dirname "${_ez_src:-$0}")" && pwd)"
unset _ez_src
EZ_AI_RUNTIME="${EZ_AI_ENV_DIR:-/Volumes/1T/env}/ez-ai"
export EZ_AI_ROOT EZ_AI_RUNTIME

# 工具链：只用项目内的 uv / node / pnpm
case ":$PATH:" in
  *":$EZ_AI_RUNTIME/bin:"*) ;;
  *) PATH="$EZ_AI_RUNTIME/bin:$EZ_AI_RUNTIME/node/bin:$EZ_AI_RUNTIME/python/bin:$PATH" ;;
esac
export PATH

# 通用缓存/配置/数据目录（遵循 XDG 的工具都会落到项目内）
export XDG_CACHE_HOME="$EZ_AI_RUNTIME/cache"
export XDG_CONFIG_HOME="$EZ_AI_RUNTIME/config"
export XDG_DATA_HOME="$EZ_AI_RUNTIME/share"
export XDG_STATE_HOME="$EZ_AI_RUNTIME/state"
export TMPDIR="$EZ_AI_RUNTIME/tmp"

# Python（uv 管理的解释器、包缓存、工具）
export UV_CACHE_DIR="$EZ_AI_RUNTIME/cache/uv"
export UV_PYTHON_INSTALL_DIR="$EZ_AI_RUNTIME/python"
export UV_PYTHON_BIN_DIR="$EZ_AI_RUNTIME/python/bin"
export UV_PYTHON_PREFERENCE=only-managed
export UV_TOOL_DIR="$EZ_AI_RUNTIME/uv-tools"
export UV_TOOL_BIN_DIR="$EZ_AI_RUNTIME/uv-tools/bin"

# 不在源码目录里留缓存：字节码、pytest 缓存、ruff 缓存
export PYTHONPYCACHEPREFIX="$EZ_AI_RUNTIME/cache/pycache"
export PYTEST_ADDOPTS="-p no:cacheprovider"
export RUFF_CACHE_DIR="$EZ_AI_RUNTIME/cache/ruff"

# Node / pnpm（包存储、元数据缓存、全局目录）
for _ez_k in npm_config pnpm_config; do
  export "${_ez_k}_store_dir=$EZ_AI_RUNTIME/cache/pnpm-store"
  export "${_ez_k}_cache_dir=$EZ_AI_RUNTIME/cache/pnpm"
  export "${_ez_k}_state_dir=$EZ_AI_RUNTIME/state/pnpm"
done
unset _ez_k
export npm_config_cache="$EZ_AI_RUNTIME/cache/npm"
export npm_config_prefix="$EZ_AI_RUNTIME/node"
export PNPM_HOME="$EZ_AI_RUNTIME/pnpm-home"
export COREPACK_HOME="$EZ_AI_RUNTIME/cache/corepack"

# 浏览器：Camoufox 程序与 geoip 数据（后端据此重定向 camoufox 库的缓存目录）、浏览器进程的用户目录
export EZ_AI_CAMOUFOX_DIR="$EZ_AI_RUNTIME/camoufox"
export EZ_AI_BROWSER_HOME="$EZ_AI_RUNTIME/browser-home"
export PLAYWRIGHT_BROWSERS_PATH="$EZ_AI_RUNTIME/ms-playwright"

mkdir -p "$TMPDIR"
