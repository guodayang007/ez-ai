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
# 后端 http://127.0.0.1:8000（详见 backend/README.md）
cd backend && uv sync && uv run uvicorn app.main:app --reload --port 8000

# 前端 http://localhost:5173（详见 frontend/README.md）
cd frontend && pnpm install && pnpm dev
```
