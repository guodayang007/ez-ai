#!/usr/bin/env bash
# 前端容器入口：serve（默认）安装依赖后运行 Vite 开发服务器；prepare 只安装依赖；其他参数直接执行。
set -euo pipefail
cd /app/frontend

case "${1:-serve}" in
  serve)
    mkdir -p /logs
    exec > >(tee /logs/frontend.log) 2>&1
    pnpm install --frozen-lockfile
    exec pnpm dev
    ;;
  prepare)
    pnpm install --frozen-lockfile
    ;;
  *)
    exec "$@"
    ;;
esac
