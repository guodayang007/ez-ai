# 开发约定

- 环境隔离：前后端都在 Docker 里运行（`compose.yaml`、`docker/`）。依赖、浏览器、缓存放在 Docker 卷里，不得写入本机 `~/.local`、`~/.cache`、`~/Library/Caches` 等目录，也不要在源码目录里留缓存。跑测试、装依赖等命令一律用 `docker compose exec backend …` / `docker compose exec frontend …`；首次或镜像缺失时运行 `./setup.sh`。新增系统依赖写进 `docker/*.Dockerfile`，新增服务写进 `compose.yaml`（端口只映射到 `127.0.0.1`，数据用命名卷）。
- 确实需要在本机跑的工具，一律放到 `/Volumes/1T/env/ez-ai`：`./setup.sh --local` 安装，使用前 `source ./env.sh`。

- 每次开发完成（改完代码、测试通过）后，必须执行根目录的 `./restart.sh` 重启前后端服务。
- 服务由 Docker 托管常驻（`restart: unless-stopped`，日志在 `logs/`）。一律用 `./restart.sh` 启动，它会从钥匙串取出加密密钥；不要直接 `docker compose up`，也不要在开发结束后把服务停掉。
- 有执行正在运行或暂停（调试暂停 / 人工检查点）时，`./restart.sh` 会拒绝重启，以免中断用户的调试现场。这时告诉用户，等执行结束后再重启；不要擅自加 `--force`。
- 重启后确认脚本输出“后端已启动 / 前端已启动”；失败时查看 `logs/backend.log`、`logs/frontend.log` 并修复。
