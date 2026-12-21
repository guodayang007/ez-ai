# 项目隔离环境：source 本文件后，工具链（uv、Python、Node、pnpm）、依赖缓存、Camoufox 浏览器、临时文件
# 全部落在项目根目录的 runtime/ 下，不读写本机的 ~/.local、~/.cache、~/Library/Caches 等目录。
#   source ./env.sh            # 交互使用
#   ./setup.sh / ./restart.sh  # 脚本内部已自动 source
_ez_src="${BASH_SOURCE[0]:-}"
if [ -z "$_ez_src" ] && [ -n "${ZSH_VERSION:-}" ]; then eval '_ez_src="${(%):-%x}"'; fi
EZ_AI_ROOT="$(cd "$(dirname "${_ez_src:-$0}")" && pwd)"
unset _ez_src
EZ_AI_RUNTIME="$EZ_AI_ROOT/runtime"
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

# 浏览器：Camoufox 程序与 geoip 数据（后端据此重定向 camoufox 库的缓存目录）
export EZ_AI_CAMOUFOX_DIR="$EZ_AI_RUNTIME/camoufox"
export PLAYWRIGHT_BROWSERS_PATH="$EZ_AI_RUNTIME/ms-playwright"

mkdir -p "$TMPDIR"
