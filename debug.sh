#!/usr/bin/env bash
# 调试暂停中的执行：在后端容器里运行 app.debug_cli（用法：./debug.sh help）。
# 文件参数（--definition / --inputs / draft-save 的文件）在宿主机上读取，经标准输入传给容器。
set -euo pipefail
cd "$(dirname "$0")"

args=() file=""
expect_file=0
for arg in "$@"; do
  if [ "$expect_file" = 1 ] && [ "$arg" != "-" ]; then
    [ -f "$arg" ] || { echo "找不到文件：$arg" >&2; exit 1; }
    file="$arg"; arg="-"
  fi
  expect_file=0
  case "$arg" in --definition|--inputs) expect_file=1 ;; esac
  args+=("$arg")
done
# draft-save WORKFLOW_ID 文件
if [ "${args[0]:-}" = "draft-save" ] && [ "${#args[@]}" -eq 3 ] && [ "${args[2]}" != "-" ]; then
  file="${args[2]}"; args[2]="-"
fi

if [ -n "$file" ]; then
  exec docker compose exec -T backend uv run --no-sync python -m app.debug_cli ${args[@]+"${args[@]}"} < "$file"
fi
exec docker compose exec -T backend uv run --no-sync python -m app.debug_cli ${args[@]+"${args[@]}"}
