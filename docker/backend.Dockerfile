# 后端开发镜像：Python 3.13 + uv + Camoufox 运行依赖 + 虚拟显示器（Xvfb）+ noVNC
# 源码、Python 依赖、Camoufox 浏览器都不打进镜像：源码挂载自宿主，依赖和浏览器放在 Docker 卷里，
# 由 entrypoint 在启动时按 uv.lock 同步（已是最新时只需一两秒）。
FROM python:3.13-slim-trixie

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /usr/local/bin/

# Camoufox（Firefox 内核）运行库、字体、Xvfb + x11vnc + noVNC（在浏览器里查看/操作有界面的 Camoufox）
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    rm -f /etc/apt/apt.conf.d/docker-clean \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      libgtk-3-0t64 libdbus-glib-1-2 libx11-xcb1 libxtst6 libasound2t64 libpci3 libegl1 libgl1 \
      fonts-liberation fonts-noto-cjk fonts-noto-color-emoji \
      xvfb x11vnc novnc python3-websockify openbox \
      ca-certificates curl procps lsof

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_CACHE_DIR=/cache/uv \
    UV_PYTHON=/usr/local/bin/python3.13 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    RUFF_CACHE_DIR=/cache/ruff \
    PYTEST_ADDOPTS="-p no:cacheprovider" \
    PATH=/opt/venv/bin:$PATH \
    EZ_AI_CAMOUFOX_DIR=/opt/camoufox \
    EZ_AI_BROWSER_HOME=/var/lib/ez-ai/browser-home \
    DISPLAY=:99

COPY backend-entrypoint.sh /usr/local/bin/ez-ai-backend
WORKDIR /app/backend
ENTRYPOINT ["/usr/local/bin/ez-ai-backend"]
CMD ["serve"]
