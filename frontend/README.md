# 前端：FlowPilot 浏览器编排平台

Vite + React 18 + TypeScript + react-router-dom，无 UI 组件库。视觉样式直接沿用 `design/prototype/index.html`（见 `src/styles.css`），接口约定见 `docs/api.md`。

## 启动

前端在 Docker 容器里运行（见根目录 `README.md`），`./restart.sh` 后打开 http://127.0.0.1:1021。容器启动时自动 `pnpm install`，`node_modules` 在 Docker 卷里，源码改动即时热更新。

开发服务器把 `/api` 代理到 `EZ_AI_API_URL`（容器里是 `http://backend:1020`，本机运行默认 `http://127.0.0.1:1020`）。后端未启动时页面会显示“无法连接服务器”的错误提示。

```bash
docker compose exec frontend pnpm build     # tsc 类型检查 + 生产构建，输出到 dist/
docker compose exec frontend pnpm preview   # http://127.0.0.1:1022，本地预览构建结果（不带 /api 代理）
```

端口只允许 1020–1025：开发 1021（`EZ_AI_FRONTEND_PORT`）、预览 1022（`EZ_AI_PREVIEW_PORT`）、代理目标后端 1020（`EZ_AI_PORT`）。超出范围或端口被占用时直接报错，不会自动换端口。开发/预览服务器监听 `0.0.0.0`（低端口在 macOS 上只能这样绑定），本机运行时只放行本机请求；容器里由 `EZ_AI_LOCAL_ONLY=0` 关闭这项检查，改由端口只映射到宿主 127.0.0.1 保证。

## 身份切换

首版没有登录。右上角“管理员视图 / 用户视图”下拉切换当前用户（`admin` / `demo-user`），保存在 localStorage（`flowpilot.userId`），每个请求自动带 `X-User-Id` 头。用户视图下隐藏“总览”“编排管理”。

## 目录

```text
src/
  api/          类型定义（types.ts）、fetch 封装（client.ts：X-User-Id、错误解析）、接口函数（index.ts）
  components/   布局与侧边栏、Modal、Toast、状态 tag、加载/空状态、时间格式化、useAsync
  admin/        总览、设置
  workflows/    编排列表、编排编辑器（步骤列表、步骤配置表单、JSON 编辑、检查/模拟/发布）
  executions/   执行记录列表、执行详情（步骤时间线、截图、轮询、继续/取消）
  user/         当前用户上下文、编排市场、积分流水、支付资料、执行输入选择
```

## 页面

| 路由 | 页面 | 角色 |
|---|---|---|
| `/overview` | 总览 | 管理员 |
| `/workflows` | 编排管理 | 管理员 |
| `/workflows/:id` | 编排编辑 | 管理员 |
| `/executions`、`/executions/:id` | 执行记录 / 详情 | 全部（普通用户只看自己的） |
| `/catalog` | 编排市场 | 全部 |
| `/points` | 积分流水（管理员可调整积分） | 全部 |
| `/payment-profile` | 支付资料（账号 / 银行卡） | 全部 |
| `/settings` | 设置（只读） | 全部 |
