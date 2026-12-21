# 后端：浏览器支付编排 API

按 `docs/architecture/auto-pay-architecture.md` v1.3 实现，接口约定见 `docs/api.md`。

## 启动

后端在 Docker 容器里运行，见根目录 `README.md`：

```bash
./setup.sh && ./restart.sh                                       # 在项目根目录执行
docker compose exec backend uv run python -m app.browser.cli list   # camoufox 命令（fetch / list / remove / path）
```

容器（`docker/backend.Dockerfile`）里：Python 虚拟环境在 `/opt/venv`，Camoufox 在 `/opt/camoufox`，都是 Docker 卷；浏览器以有界面模式跑在虚拟显示器 `:99` 上，经 noVNC 在 http://127.0.0.1:1023/vnc.html 查看。指纹按容器系统（Linux）生成。

本机直接运行（`./setup.sh --local` 后 `source ./env.sh && cd backend && uv run python -m app`）时，`app/browser/__init__.py` 在导入 camoufox 库前把它的缓存目录从 `~/Library/Caches/camoufox` 重定向到 `$EZ_AI_RUNTIME/camoufox`；浏览器进程的用户目录（`HOME`、macOS 的 `CFFIXED_USER_HOME`）指向 `$EZ_AI_RUNTIME/browser-home`，Firefox 内核建的本地数据目录也不会落到本机用户目录。

首次启动会创建 `data/ez-ai.sqlite3`，预置用户 `admin`（管理员）与 `demo-user`（2480 积分），并导入 ChatGPT / Claude / Gemini 三个**草稿模板**。模板里的页面定位尚未在真实页面核实，发布前请用“模拟运行”逐步核对。

每个账号使用独立的浏览器配置目录（`data/profiles/<账号ID>/`），首次启动时按本机系统生成一套指纹并保存为 `ez-ai-fingerprint.json`，之后每次启动复用，避免同一登录状态反复更换设备指纹。时区跟随本机。

未安装 Camoufox 时服务照常运行，触发的执行会因“浏览器未启动”失败并自动退回积分。

## 调试编排

模拟运行时勾选**调试模式**（`POST /api/workflows/{id}/simulate` 加 `"debug": true`，可选 `"breakpoints": ["步骤id"]`、`"observe_ms": 1500`、`"hold_at_end": true`）。之后的行为：

- **证据**：每一步都会记录网址、标题、耗时，以及浏览器事件（控制台报错、4xx/5xx 和失败的请求）。失败、暂停、截图步骤还会额外记录完整现场：ARIA 页面结构（iframe 内容内联）、iframe 清单、条件和定位的逐项结果（匹配数量与可见数量）。所有证据写在 `data/artifacts/<执行ID>/debug/`，汇总成 `report.md`，并且已经脱敏：输入框的值、邮箱、长数字都被隐藏。正式执行也会记录这些证据，只是不会暂停。
- **失败时暂停**：步骤失败后不再结束执行、关闭浏览器，而是转为 `waiting_for_user`（调试暂停）。此时可以在 noVNC 里查看页面，也可以在页面上试定位、执行单个步骤，然后重试这一步、改写步骤，或者从任意一步继续。只有模拟运行、而且还没有发生任何付款动作时才会暂停。
- **观察模式**（`observe_ms`，0–10000）：每步执行前在浏览器里高亮要操作的元素并停顿这么多毫秒。
- **走完后保持浏览器打开**（`hold_at_end`）：流程走完后转为 `waiting_for_user`（消息以“流程走完”开头），浏览器不关；`continue` 带 `from_step` 就从那一步重跑，不带步骤则结束执行（成功）。
- **调试台页面**：`/executions/{id}/debug`，以上操作都能在网页里点击完成。
- **接口**（仅管理员）：`/api/executions/{id}/debug/` 下的 `report`、`evidence`、`files/{name}`、`state`、`definition`、`snapshot`、`probe`、`pick`（按 ARIA ref 推荐定位）、`exec`、`continue`、`save-draft`。
- **命令行**：在项目根目录运行 `./debug.sh help`。给 Claude Code 用的流程写在 `.claude/skills/debug-workflow/SKILL.md`。

## 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `EZ_AI_PORT` | `1020` | 后端端口，只能在 1020–1025 之间，超出范围启动即报错 |
| `EZ_AI_HOST` | `0.0.0.0` | 后端监听地址。macOS 普通用户不能把 1024 以下端口绑定到 127.0.0.1 |
| `EZ_AI_LOCAL_ONLY` | `1` | 拒绝非本机（回环地址）请求并返回 403。Docker 里设为 `0`：容器看到的来源是 Docker 网关，本机限制由端口只映射到宿主 127.0.0.1 保证 |
| `EZ_AI_DATA_DIR` | `backend/data` | 数据库、截图（`artifacts/`）、浏览器配置（`profiles/`） |
| `EZ_AI_CAMOUFOX_DIR` | `$EZ_AI_RUNTIME/camoufox`（容器里 `/opt/camoufox`） | Camoufox 浏览器与 geoip 数据目录 |
| `EZ_AI_CAMOUFOX_PATH` | — | 直接指定浏览器程序（不设置时用上面目录里的当前版本） |
| `EZ_AI_BROWSER_HOME` | `$EZ_AI_RUNTIME/browser-home` | 浏览器进程的用户目录 |
| `EZ_AI_HEADLESS` | `0` | 默认有界面，便于人工检查点时在浏览器窗口里处理验证码 |
| `EZ_AI_STEP_TIMEOUT_MS` | `60000` | 默认步骤超时 |
| `EZ_AI_PAYMENT_TIMEOUT_MS` | `90000` | 提交付款后等待明确结果的时间，超时按“结果不明” |
| `EZ_AI_DEBUG_PAUSE_TIMEOUT_S` | `1800` | 调试暂停最长保持浏览器打开的秒数，超时按失败结束 |
| `EZ_AI_VAULT_KEY` | — | 不设置时密钥自动生成并保存在 macOS 钥匙串（服务名 `ez-ai`）；容器里由 `restart.sh` 从钥匙串取出后传入 |

## 代码结构

```text
app/
  api/          FastAPI 路由（编排、执行、支付资料、积分/总览/设置）
  workflows/    编排定义的结构与静态校验
  trigger/      用户触发：输入校验、积分扣减与执行创建（同一事务）、退款
  execution/    执行器（单进程顺序执行）、执行上下文、重启恢复
  steps/        步骤注册表与实现；payment.py 为受保护的付款/解绑步骤
  platforms/    各平台编排模板（只有定位与跳转，不含执行逻辑）
  browser/      BrowserPage 协议与 Camoufox 实现（每个账号独立浏览器配置）
  storage/      SQLite 与敏感资料加密（Fernet + 钥匙串）
```

## 付款安全要点

- 点击“提交付款”前先写入 `payment_attempts(submitting)` 并提交事务；进程重启时发现 `submitting` 一律置为 `payment_unknown`。
- 只有页面明确出现拒付证据，且编排配置了 `on_declined`、用户提供了备用卡时才换卡重试（最多 2 张）；超时/点击异常/识别失败一律 `payment_unknown`，不重试。
- 数据库唯一索引保证同一账号同一周期（默认按月，`period: "year"` 按年）最多一次成功/进行中/结果不明的付款。
- 模拟运行由执行器拒绝 `payment_submit`（与前端无关）。
- 发布版本由数据库触发器禁止修改；执行记录保存定义快照与积分价格。
- 卡号/CVV/密码仅在 `fill` 步骤执行时解密；截图自动遮罩填写过安全变量的输入框（iframe 内的输入框整块遮罩所在 iframe）；接口与执行记录不含明文。

## 测试

```bash
docker compose exec backend uv run pytest        # 使用假浏览器覆盖扣分幂等、付款成功/拒付换卡/结果不明、模拟拦截、人工检查点、重启恢复等
docker compose exec backend uv run ruff check app tests

# 真实 Camoufox 端到端（本地假结账页：iframe 卡号、拒付换卡、解绑、截图遮罩、模拟拦截），默认跳过
docker compose exec -e EZ_AI_REAL_BROWSER=1 backend uv run pytest tests/test_real_browser.py
```
