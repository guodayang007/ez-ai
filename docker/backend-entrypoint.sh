#!/usr/bin/env bash
# 后端容器入口：
#   serve    同步依赖 → 启动虚拟显示器与 noVNC → 运行 API（默认）
#   prepare  只同步依赖并下载 Camoufox（./setup.sh 调用）
#   其他     在已同步的环境里执行任意命令，例如 `uv run pytest`
set -euo pipefail
cd /app/backend

sync_deps() {
  uv sync --frozen --extra browser
}

fetch_browser() {
  if ! python -c "from app.browser.camoufox import CamoufoxProvider as P; raise SystemExit(not P().available()[0])" 2>/dev/null; then
    echo "下载 Camoufox 浏览器到 $EZ_AI_CAMOUFOX_DIR"
    python -m app.browser.cli fetch
  fi
}

start_display() {
  # 每次启动清掉上次遗留的锁文件，否则 Xvfb 会以为 :99 已被占用
  rm -f /tmp/.X99-lock /tmp/.X11-unix/X99
  Xvfb :99 -screen 0 "${EZ_AI_SCREEN:-1920x1080x24}" -nolisten tcp >/tmp/xvfb.log 2>&1 &
  for _ in $(seq 50); do [ -e /tmp/.X11-unix/X99 ] && break; sleep 0.1; done
  openbox >/tmp/openbox.log 2>&1 &
  # VNC 只在容器内监听，外部经 noVNC（websockify）访问；端口只映射到宿主 127.0.0.1
  x11vnc -display :99 -forever -shared -nopw -localhost -rfbport 5900 -quiet >/tmp/x11vnc.log 2>&1 &
  websockify --web /usr/share/novnc "${EZ_AI_NOVNC_PORT:-1023}" localhost:5900 >/tmp/novnc.log 2>&1 &
}

case "${1:-serve}" in
  serve)
    mkdir -p /logs
    exec > >(tee /logs/backend.log) 2>&1
    sync_deps
    start_display
    exec python -m app --no-reload
    ;;
  prepare)
    sync_deps
    fetch_browser
    ;;
  *)
    sync_deps >/dev/null
    [ -e /tmp/.X11-unix/X99 ] || start_display
    exec "$@"
    ;;
esac
