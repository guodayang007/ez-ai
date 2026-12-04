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
└── frontend/           # 前端代码
```

## 开发

浏览器支付编排平台：管理员编排并发布浏览器支付流程，用户消耗积分触发执行。依据 `docs/architecture/auto-pay-architecture.md` v1.3，接口约定见 `docs/api.md`。

```bash
# 后端 http://127.0.0.1:1020（详见 backend/README.md）
cd backend && uv sync && uv run python -m app

# 前端 http://127.0.0.1:1021（详见 frontend/README.md）
cd frontend && pnpm install && pnpm dev
```

**端口约定**：本项目所有服务只使用 1020–1025 端口——后端 1020、前端开发 1021、前端预览 1022，1023–1025 预留。可用 `EZ_AI_PORT` / `EZ_AI_FRONTEND_PORT` / `EZ_AI_PREVIEW_PORT` 在范围内调整，超出范围会直接报错；端口被占用时也直接报错，不会自动换到别的端口。

1020–1025 低于 1024，macOS 普通用户只能在 `0.0.0.0` 上监听，因此服务对局域网可见；后端与前端开发/预览服务器都会拒绝非本机（127.x / ::1）请求，返回 403“只允许本机访问”。请用 `http://127.0.0.1:1021` 打开。
