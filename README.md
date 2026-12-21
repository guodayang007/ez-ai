# ez-ai
## 目录结构

```
ez-ai/
├── docs/
│   ├── requirements/   # 需求文档
│   └── prd/            # PRD 文档
├── design/
│   ├── ui/             # UI 设计稿
│   └── prototype/      # 原型设计
├── backend/            # 后端代码
├── frontend/           # 前端代码
├── docker/             # 前后端开发镜像（Dockerfile 与容器入口脚本）
├── compose.yaml        # Docker 开发环境：backend（含 Camoufox + noVNC）、frontend
├── setup.sh            # 构建镜像、安装依赖、下载浏览器（--local 另装本机工具链）
├── restart.sh          # 启动/重启容器
└── env.sh              # 本机工具链的隔离环境变量（可选）
```

## 开发

浏览器支付编排平台：管理员编排并发布浏览器支付流程，用户消耗积分触发执行。依据 `docs/architecture/auto-pay-architecture.md` v1.3，接口约定见 `docs/api.md`。

前后端都在 Docker 容器里运行（需要 Docker Desktop），本机只放源码与数据：

```bash
./setup.sh          # 首次：构建镜像，在 Docker 卷里安装前后端依赖、下载 Linux 版 Camoufox
./restart.sh        # 启动/重启：后端 http://127.0.0.1:1020，前端 http://127.0.0.1:1021
```

- **浏览器画面**：Camoufox 默认有界面，跑在容器的虚拟显示器上，打开 http://127.0.0.1:1023/vnc.html 查看和操作（人工检查点处理验证码就在这里）。执行详情页和调试台也直接内嵌了这块“浏览器实时画面”，勾选“允许操作”即可在页面里点击。
- **常驻**：容器由 Docker 托管（`restart: unless-stopped`），关掉终端不影响，Docker Desktop 重启后自动拉起。日志在 `logs/backend.log`、`logs/frontend.log`，也可 `docker compose logs -f`。
- **加密密钥**：仍保存在 macOS 钥匙串（服务 `ez-ai` / 账户 `vault-key`）。容器里没有钥匙串，由 `restart.sh` 取出后通过 `EZ_AI_VAULT_KEY` 传给后端，所以请用 `./restart.sh` 启动，不要直接 `docker compose up`。
- **依赖更新**：`uv.lock`、`pnpm-lock.yaml` 的变化在容器启动时自动同步；改了 `docker/` 下的镜像定义，`./restart.sh` 会自动重新构建。

**调试编排**：模拟运行时勾选“调试模式”，步骤失败后会暂停并保持浏览器打开。还可以开“观察模式”（每步执行前高亮要操作的元素并停顿一会儿，方便在实时画面里看清流程）和“走完后保持浏览器打开”（流程结束不关浏览器，可从任意一步重跑）。在执行详情页点“打开调试台”（`/executions/<ID>/debug`）就能做下面这些事：查看每一步的页面现场（页面结构、iframe、条件逐项结果、浏览器报错）；在页面结构里点选元素，自动得到推荐的定位；在当前页面上试定位、点击、填写；修改步骤、设置断点，然后重试或从任意一步继续；把修好的步骤保存到编排草稿；一键复制给 AI 的提示。`./debug.sh` 是给 AI 用的同一套命令行。详见 `backend/README.md` 的“调试编排”一节。

在容器里执行命令：

```bash
docker compose exec backend uv run pytest                      # 后端测试
docker compose exec -e EZ_AI_REAL_BROWSER=1 backend uv run pytest tests/test_real_browser.py
docker compose exec backend uv run ruff check app tests
docker compose exec frontend pnpm build                        # 前端类型检查与构建
docker compose exec backend bash                               # 进入容器
```

**环境隔离**：

| 位置 | 内容 |
|---|---|
| Docker 卷 `ez-ai_*` | Python 虚拟环境、Camoufox 浏览器、uv/ruff 缓存、node_modules、pnpm 存储。卷在 Docker 磁盘镜像里（Docker Desktop 已设为 `/Volumes/1T/docker-data`） |
| 项目内 | 源码；`backend/data/`（数据库、截图、账号浏览器配置）；`logs/` |
| `/Volumes/1T/env/ez-ai` | 可选的本机工具链（见下） |

容器不在源码目录里写缓存（`__pycache__`、`.pytest_cache` 已关闭，ruff 缓存在卷里）。删除整个容器环境：`docker compose down -v --rmi local`。

**本机工具链（可选）**：IDE 补全或想在本机直接跑命令时，`./setup.sh --local` 把 uv、Python 3.13、Node、pnpm、依赖缓存、本机版 Camoufox 装到 `/Volumes/1T/env/ez-ai`（`EZ_AI_ENV_DIR` 可改位置），`backend/.venv`、`frontend/node_modules` 链接到那里。使用前 `source ./env.sh`，不写入 `~/.local`、`~/.cache`、`~/Library/Caches`。本机运行与容器共用 1020–1023 端口，不能同时开。

**端口约定**：本项目所有服务只使用 1020–1025 端口——后端 1020、前端开发 1021、前端预览 1022、浏览器画面（noVNC）1023，1024–1025 预留。可用 `EZ_AI_PORT` / `EZ_AI_FRONTEND_PORT` / `EZ_AI_PREVIEW_PORT` 在范围内调整，超出范围会直接报错；端口被占用时也直接报错，不会自动换到别的端口。

Docker 里的端口只映射到宿主 `127.0.0.1`，局域网访问不到。本机直接运行时（`--local`），1020–1025 低于 1024，macOS 普通用户只能在 `0.0.0.0` 上监听，后端与前端开发/预览服务器会拒绝非本机（127.x / ::1）请求，返回 403“只允许本机访问”；容器里这项检查由 `EZ_AI_LOCAL_ONLY=0` 关闭。请用 `http://127.0.0.1:1021` 打开。
