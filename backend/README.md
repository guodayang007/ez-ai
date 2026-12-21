# 后端：浏览器支付编排 API

按 `docs/architecture/auto-pay-architecture.md` v1.3 实现，接口约定见 `docs/api.md`。

## 启动

```bash
./setup.sh                                # 在项目根目录执行：uv、Python、依赖、Camoufox 浏览器都装到 runtime/
source ./env.sh && cd backend             # 手动执行命令前先进入隔离环境
uv run python -m app                      # http://127.0.0.1:1020（自动重载；加 --no-reload 关闭）
uv run python -m app.browser.cli list     # 项目内的 camoufox 命令（fetch / list / remove / path）
```

Camoufox 浏览器在项目根目录的 `runtime/camoufox/`：`app/browser/__init__.py` 在导入 camoufox 库前把它的缓存目录从 `~/Library/Caches/camoufox` 重定向到这里；浏览器进程的用户目录（`HOME`、macOS 的 `CFFIXED_USER_HOME`）指向 `runtime/browser-home/`，Firefox 内核建的本地数据目录也不会落到本机用户目录。

首次启动会创建 `data/ez-ai.sqlite3`，预置用户 `admin`（管理员）与 `demo-user`（2480 积分），并导入 ChatGPT / Claude / Gemini 三个**草稿模板**。模板里的页面定位尚未在真实页面核实，发布前请用“模拟运行”逐步核对。

每个账号使用独立的浏览器配置目录（`data/profiles/<账号ID>/`），首次启动时按本机系统生成一套指纹并保存为 `ez-ai-fingerprint.json`，之后每次启动复用，避免同一登录状态反复更换设备指纹。时区跟随本机。

未安装 Camoufox 时服务照常运行，触发的执行会因“浏览器未启动”失败并自动退回积分。

## 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `EZ_AI_PORT` | `1020` | 后端端口，只能在 1020–1025 之间，超出范围启动即报错 |
| `EZ_AI_HOST` | `0.0.0.0` | 后端监听地址。macOS 普通用户不能把 1024 以下端口绑定到 127.0.0.1；非本机请求一律返回 403 |
| `EZ_AI_DATA_DIR` | `backend/data` | 数据库、截图（`artifacts/`）、浏览器配置（`profiles/`） |
| `EZ_AI_CAMOUFOX_DIR` | `runtime/camoufox` | Camoufox 浏览器与 geoip 数据目录 |
| `EZ_AI_CAMOUFOX_PATH` | — | 直接指定浏览器程序（不设置时用上面目录里的当前版本） |
| `EZ_AI_BROWSER_HOME` | `runtime/browser-home` | 浏览器进程的用户目录 |
| `EZ_AI_HEADLESS` | `0` | 默认有界面，便于人工检查点时在浏览器窗口里处理验证码 |
| `EZ_AI_STEP_TIMEOUT_MS` | `60000` | 默认步骤超时 |
| `EZ_AI_PAYMENT_TIMEOUT_MS` | `90000` | 提交付款后等待明确结果的时间，超时按“结果不明” |
| `EZ_AI_VAULT_KEY` | — | 不设置时密钥自动生成并保存在 macOS 钥匙串（服务名 `ez-ai`） |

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
source ../env.sh
uv run pytest        # 使用假浏览器覆盖扣分幂等、付款成功/拒付换卡/结果不明、模拟拦截、人工检查点、重启恢复等
uv run ruff check app tests

# 真实 Camoufox 端到端（本地假结账页：iframe 卡号、拒付换卡、解绑、截图遮罩、模拟拦截），默认跳过
EZ_AI_REAL_BROWSER=1 uv run pytest tests/test_real_browser.py
```
