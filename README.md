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
├── runtime/            # 项目隔离的工具链与运行时文件（./setup.sh 生成，不提交）
├── env.sh              # 隔离环境变量，交互使用前 source
├── setup.sh            # 准备全部开发依赖
└── restart.sh          # 后台重启前后端
```

## 开发

浏览器支付编排平台：管理员编排并发布浏览器支付流程，用户消耗积分触发执行。依据 `docs/architecture/auto-pay-architecture.md` v1.3，接口约定见 `docs/api.md`。

```bash
./setup.sh          # 首次：在 runtime/ 内安装 uv、Python、Node、pnpm、前后端依赖、Camoufox 浏览器
./restart.sh        # 后台启动/重启：后端 http://127.0.0.1:1020，前端 http://127.0.0.1:1021

source ./env.sh     # 手动执行 uv / pnpm 等命令前，先进入隔离环境
```

**环境隔离**：开发涉及的所有文件都在项目目录内，不使用本机的 `~/.local`、`~/.cache`、`~/Library/Caches` 等目录。`runtime/` 下依次是：

| 目录 | 内容 |
|---|---|
| `bin/`、`node/`、`python/` | uv、Node + pnpm、uv 管理的 Python 3.13 |
| `cache/` | uv 包缓存、pnpm 存储与元数据、npm 缓存 |
| `camoufox/` | Camoufox 浏览器程序与 geoip 数据（camoufox 库的缓存目录被重定向到这里） |
| `browser-home/` | 浏览器进程的用户目录（Firefox 内核在用户目录下建的本地数据） |
| `tmp/` | 临时文件（`TMPDIR`，包括 pytest 临时目录） |

账号浏览器配置、数据库、截图仍在 `backend/data/`。

**端口约定**：本项目所有服务只使用 1020–1025 端口——后端 1020、前端开发 1021、前端预览 1022，1023–1025 预留。可用 `EZ_AI_PORT` / `EZ_AI_FRONTEND_PORT` / `EZ_AI_PREVIEW_PORT` 在范围内调整，超出范围会直接报错；端口被占用时也直接报错，不会自动换到别的端口。

1020–1025 低于 1024，macOS 普通用户只能在 `0.0.0.0` 上监听，因此服务对局域网可见；后端与前端开发/预览服务器都会拒绝非本机（127.x / ::1）请求，返回 403“只允许本机访问”。请用 `http://127.0.0.1:1021` 打开。
