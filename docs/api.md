# 浏览器支付编排平台 — API 约定（v1）

依据 `docs/architecture/auto-pay-architecture.md` v1.3。所有接口前缀 `/api`，JSON 收发。
错误统一返回 FastAPI 格式：`{"detail": "中文说明"}` 或 `{"detail": {"message": "...", "errors": ["..."]}}`。

## 身份

首版没有登录：请求头 `X-User-Id` 指定当前用户（缺省 `demo-user`）。预置两个用户：

| id | 角色 | 说明 |
|---|---|---|
| `admin` | `admin` | 管理员，可管理编排、看所有执行、调整积分 |
| `demo-user` | `user` | 普通用户，初始 2480 积分 |

标注 **[admin]** 的接口非管理员调用返回 403。

## 通用

- `GET /health` → `{"status":"ok"}`
- `GET /me` → `{id, display_name, role, points}`
- `GET /users` **[admin]** → `[{id, display_name, role, points}]`
- `POST /users/{id}/points` **[admin]** `{delta:int(≠0), note:str}` → 用户对象（余额不能为负）
- `GET /points/ledger` → 当前用户流水 `[{id, delta, balance_after, reason, note, execution_id, workflow_name, created_at}]`
  - `reason`：`execution`（执行消费）/ `refund`（退回）/ `admin_adjust`（管理员调整）
- `GET /overview` **[admin]** →
  ```json
  {"published_count":0,"today":{"total":0,"succeeded":0,"active":0,"failed":0,"attention":0},
   "points_consumed_today":0,"user_count":0,
   "popular_workflows":[{"id":"","name":"","platform":"","status":"","latest_version":1,"execution_count":0,"last_executed_at":null}],
   "recent_executions":[ExecutionSummary]}
  ```
  `active` = queued+running+waiting_for_user；`attention` = waiting_for_user+payment_unknown。
- `GET /settings` → `{driver:"camoufox"|"unavailable", driver_detail:str, headless:bool, concurrency:1, default_step_timeout_ms:int, policies:{simulate_blocks_payment:true, stop_on_unknown:true, secret_refs:true}}`
- `GET /step-types` → 编辑器用的步骤类型元数据 `[{type, label, description, protected:bool}]`

时间字段为 UTC ISO 字符串（`2026-12-01T09:42:18Z`）。

## 编排管理 [admin]

工作流状态：`draft`（从未发布）/ `published` / `inactive`。草稿定义与价格保存在工作流上，发布时快照成不可变版本。

- `GET /workflows` → `[{id, name, description, platform, status, draft_price, latest_version, latest_version_id, latest_price, execution_count, has_unpublished_changes, updated_at}]`
- `POST /workflows` `{name, description?, platform?}` → 工作流详情
- `GET /workflows/{id}` → 列表字段 + `{definition, versions:[{id, version, price, created_at}]}`
- `PUT /workflows/{id}` `{name, description, platform, definition, price}` → 工作流详情（保存草稿）
- `POST /workflows/{id}/validate` `{definition}` → `{valid, errors:[str]}`（静态校验，不落库）
- `POST /workflows/{id}/simulate` `{inputs:{account_id?, payment_method_id?, session?}, debug?:bool, breakpoints?:[step_id|"*"], observe_ms?:0-10000, hold_at_end?:bool}` → ExecutionDetail
  - 使用当前保存的草稿；`mode="simulate"`；不扣积分；执行器遇到 `payment_submit` 拒绝并停止。
  - `debug=true`：步骤失败（且未发生付款动作）时转为 `waiting_for_user` 调试暂停，浏览器保持打开；`breakpoints` 中的步骤执行前也会暂停（`"*"` 表示每一步，即单步）。`observe_ms`：每步执行前高亮目标元素并停顿的毫秒数。`hold_at_end`（需 `debug`）：流程走完后保持浏览器打开并转为 `waiting_for_user`，`continue` 带 `from_step` 从该步重跑，不带则以成功结束。
- `POST /workflows/{id}/publish` → `{id, workflow_id, version, price, status:"published"}`；校验失败 422
- `POST /workflows/{id}/deactivate` / `POST /workflows/{id}/activate`（仅已有版本可重新启用）

`platform` 取值：`chatgpt` / `claude` / `gemini` / `other`。

## 编排定义（definition）

```json
{
  "inputs": ["account_id", "payment_method_id"],
  "session_type": "chatgpt",
  "steps": [Step, ...]
}
```

`inputs` 可选值：`account_id`、`payment_method_id`、`session`。声明 `session` 时必须设置 `session_type`，反之亦然：

| session_type | 触发时 `inputs.session` 可传 |
|---|---|
| `chatgpt` | `https://chatgpt.com/api/auth/session` 返回的 JSON；`__Secure-next-auth.session-token` 的值；`accessToken`；导出的 cookie 数组或 `Cookie` 头 |
| `cookies` | 浏览器导出的 cookie 数组（JSON），每项带 `domain` |

执行器启动浏览器前写入登录状态并确认有效；无效时执行失败并退回积分。Session 原文加密保存在执行上，执行结束即清除，不出现在任何响应、日志或截图中。

所有步骤公共字段：`id`（唯一）、`type`、`name`（显示名）、`timeout_ms?`、`next?`（跳转到的步骤 id，默认顺序下一步）。

**Target（元素定位）**，任选其一，可加 `frame`（iframe 的 CSS 选择器，Stripe 卡号输入在 iframe 中）：
`{"role":"button","name":"Renew"}` · `{"label":"Card number"}` · `{"placeholder":"..."}` · `{"text":"..."}` · `{"css":"..."}`

**Condition（条件）**：`{"visible": Target}` · `{"text":"页面包含的文字"}` · `{"url_contains":"..."}` · `{"not": Condition} · `{"any": [Condition, ...]}`（任一满足，1–6 个；嵌套最多 3 层）

| type | 字段 |
|---|---|
| `navigate` | `url` |
| `click` | `target` |
| `fill` | `target`，`value` 或 `value_from`（二选一） |
| `wait_for` | `condition` |
| `assert` | `condition`，`on_false: {"action":"fail"|"finish"|"goto","step"?}`，`message?` |
| `branch` | `condition`，`then?`（步骤 id，空=顺序下一步），`else?` |
| `screenshot` | `mask?: [Target]`（截图时遮罩的元素） |
| `human_checkpoint` | `message` |
| `payment_submit` | `target`（提交按钮），`success: Condition`，`declined: Condition`，`on_declined?`（换卡分支的步骤 id） |
| `payment_method_remove` | `target`（删除按钮），`confirm_target?`，`verify_removed: Condition` |

`value_from` 可选：`account.email`、`account.password`、`payment_method.number`、`payment_method.exp_month`、`payment_method.exp_year`、`payment_method.exp`（MM/YY）、`payment_method.cvv`、`payment_method.holder`、`payment_method.postal_code`、`payment_method.country`、`payment_method.address_line1`、`payment_method.city`。引用 `account.*` 需要声明 `account_id` 输入，引用 `payment_method.*` 需要 `payment_method_id`。

`assert.on_false.action=finish` 表示正常结束（例如订阅已有效，无需付款）。

## 用户：市场与执行

- `GET /catalog` → `[{workflow_id, name, description, platform, version_id, version, price, inputs:[str], session_type:str|null}]`（仅已发布）
- `POST /executions` 头 `Idempotency-Key: <uuid>`，体 `{workflow_version_id, inputs:{account_id?, payment_method_id?, backup_payment_method_ids?:[id], session?:str}}` → ExecutionDetail
  - `backup_payment_method_ids`：可选备用卡（最多 2 张）。仅在页面**明确拒付**且编排配置了 `on_declined` 换卡分支时按顺序换卡重试；超时/识别失败不会换卡。
  - `session`：编排声明了 `session` 输入时必填，格式不对返回 422。
  - 余额不足 409；同一 Idempotency-Key 重复提交返回已有执行，不重复扣分。
- `GET /executions?status=&q=` → `[ExecutionSummary]`（admin 看全部，用户看自己的；最多 200 条）
- `GET /executions/{id}` → ExecutionDetail
- `POST /executions/{id}/resume` → 处于 `waiting_for_user` 时继续
- `POST /executions/{id}/cancel` → 取消 `queued`/`waiting_for_user`；未启动浏览器的取消会退回积分
- `GET /executions/{id}/screenshots/{name}` → PNG

**ExecutionSummary**
```json
{"id":"uuid","code":"EX-20261201-0942","user_id":"demo-user","user_name":"演示用户",
 "workflow_id":"...","workflow_name":"...","version":3,"mode":"live|simulate",
 "status":"queued|running|waiting_for_user|succeeded|failed|payment_unknown|cancelled",
 "payment_status":"none|submitting|paid|declined|unknown","unbind_status":"none|removed|failed",
 "current_step":"步骤名称或 null","points_charged":120,"refunded":false,"error":null,
 "created_at":"...","started_at":null,"finished_at":null}
```
**ExecutionDetail** = Summary + `{inputs:{...ids, session?:true}, message:str|null, steps:[{seq, step_id, type, name, status, message, screenshot, started_at, finished_at}]}`

步骤状态：`running` / `succeeded` / `failed` / `skipped` / `waiting` / `submitting` / `declined` / `unknown` / `blocked`（模拟模式拒绝付款）。
`screenshot` 为文件名，经 `/executions/{id}/screenshots/{name}` 获取。

## 执行调试 [admin]

前缀 `/executions/{id}/debug`。证据保存在 `data/artifacts/{id}/debug/`，已脱敏（输入框值、邮箱、长数字）。

- `GET /report` → `text/markdown` 调试报告（时间线、失败现场、ARIA 页面结构、iframe 清单、条件逐项结果、调试命令）
- `GET /evidence` → 每步证据数组；`GET /files/{name}` → 证据文件（ARIA 快照等）；`GET /definition` → 本次执行当前使用的定义
- `POST /save-draft` `{definition?}` → 把定义（默认本次执行当前使用的）保存为编排草稿
- `GET /state` → `{live, debug, paused_step, breakpoints, steps, report_path}`；`live=true` 表示暂停中、浏览器保持打开
- 以下仅在 `live=true` 时可用，否则 409：
  - `POST /snapshot` → 当前页面现场（含 `aria`、`frames`、`events`）
  - `POST /probe` `{target}` 或 `{condition}` → 条件逐项结果；可见性条件附 `probe:{count, visible, frames_matched?, samples}`
  - `POST /exec` `{step}` → 在当前页面执行单个步骤（navigate/click/fill/wait_for/assert/branch/screenshot），返回 `{ok, message, screenshot, evidence}`，不写入时间线
  - `POST /pick` `{ref, role?, name?}` → 按 ARIA 快照里的 ref 推荐定位：`{element, frame, candidates:[{target, probe}]}`（唯一且可见的排在前面）
  - `POST /continue` `{from_step?, definition?, breakpoints?}` → 继续执行：默认重试暂停的步骤；`definition` 替换步骤（需通过校验），仅调试模式可用

## 支付资料（当前用户自己的，敏感字段加密保存）

- `GET /accounts` → `[{id, platform, label, email, has_password, created_at}]`
- `POST /accounts` `{platform, label, email, password?}`；`PUT /accounts/{id}`（password 为空表示不修改）；`DELETE /accounts/{id}`
- `GET /payment-methods` → `[{id, label, holder, last4, exp_month, exp_year, enabled, created_at}]`
- `POST /payment-methods` `{label, holder, number, exp_month, exp_year, cvv, postal_code?, country?, address_line1?, city?}`
- `PUT /payment-methods/{id}`（number/cvv 为空表示不修改）；`DELETE /payment-methods/{id}`

明文卡号、CVV、密码永不出现在任何响应中。
