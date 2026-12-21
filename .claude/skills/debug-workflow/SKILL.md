---
name: debug-workflow
description: 排查和修复浏览器支付编排（ChatGPT / Claude / Gemini 等模板）的执行失败。用户说某个编排/模拟运行卡住、某一步超时、定位不到元素、要优化编排流程，或给出执行 ID / 执行编号（EX-…）时使用。
---

# 调试编排执行

执行失败时不要只看截图。每次执行都会在 `backend/data/artifacts/<执行ID>/debug/` 下留下证据：

- `report.md`：总报告，从这里开始读。包括步骤时间线（每步的网址和耗时）、**失败现场**（条件逐项结果和每个定位的匹配数量、iframe 清单、浏览器控制台报错和失败请求、ARIA 页面结构）、失败步骤前后的定义，以及可用的调试命令。
- `<序号>-<步骤id>.json`、`.aria.yaml`：每一步的证据。ARIA 快照把 iframe 内容也内联进来了（ref 以 `f1e…` 开头的节点在 iframe 里）。
- `definition.json`：本次执行实际用的编排定义（调试中改写过的也会反映在这里）。

证据已经脱敏：输入框的值、邮箱、卡号一类的长数字都被隐藏了。不要想办法把它们还原出来。

## 流程

1. 找到执行：`./debug.sh list`（在项目根目录运行）。读 `backend/data/artifacts/<ID>/debug/report.md`，或者 `./debug.sh report <ID>`。
2. 对照“条件 / 定位逐项结果”判断失败原因：
   - **匹配 iframe 0 个**：`frame` 选择器写错了，到 iframe 清单里找正确的 title/name。
   - **匹配元素 0 个**：定位方式不对，到 ARIA 结构里找元素真实的 role、name 或 label。
   - **匹配到了但可见 0 个**：元素被弹窗挡住、还没展开，或者页面上有多个同名元素。
   - 有浏览器事件里的 4xx/5xx 或控制台报错：可能是平台风控或接口出错，不是定位的问题。
3. 如果执行处于**调试暂停**（状态是 `waiting_for_user`，`./debug.sh state <ID>` 里 `live: true`），浏览器还开着，就在活页面上验证，不用重跑：
   ```bash
   ./debug.sh snapshot <ID>                                  # 当前页面结构 + iframe 清单
   ./debug.sh probe <ID> '{"placeholder": "1234 1234 1234 1234", "frame": "iframe[title*=\"payment\" i]"}'
   ./debug.sh check <ID> '{"any": [{"visible": {...}}, {"text": "..."}]}'
   ./debug.sh exec <ID> '{"type": "click", "target": {"role": "button", "name": "Change"}}'   # 在当前页面执行单个步骤
   ```
   `exec` 会真的操作页面（不允许付款类步骤）。操作后页面变了，从哪一步继续要按变化后的页面来选。
4. 修改定义：从 `./debug.sh definition <ID> > <草稿目录>/def.json` 拿到当前定义，改好后：
   ```bash
   ./debug.sh continue <ID> --definition <草稿目录>/def.json [--from <步骤id>] [--break <步骤id,…>]
   ```
   不带 `--from` 时重试暂停的那一步。之后用 `./debug.sh report <ID>` 看结果，再失败会再次暂停。
5. 流程跑通以后：
   - 用 `./debug.sh draft-save <编排ID> <文件>` 保存为编排草稿（编排 ID 在报告开头）。
   - 同步修改 `backend/app/platforms/templates.py` 里对应的模板。这里是新数据库的种子，已有数据库不会被覆盖。
   - 跑 `docker compose exec backend uv run pytest`，再跑 `./restart.sh`。
6. 如果执行已经结束、浏览器已关闭：根据报告改定义并保存草稿，然后请用户在前端用“模拟运行 → 调试模式”重新跑（需要 Session 的编排要由用户提供 Session）。也可以由用户提供输入文件，用 `./debug.sh simulate <编排ID> --inputs <文件> [--break …]` 来跑。

## 规则

- 只在 `mode=simulate` 的执行上调试。模拟运行的执行器会拒绝提交付款；调试暂停也只在模拟运行、且没有发生付款动作时才会出现。
- 不要在报告、提交记录或对话里写 Session、卡号、密码。
- 调试暂停最多保持 30 分钟（`EZ_AI_DEBUG_PAUSE_TIMEOUT_S`）。暂停期间执行队列被占住，用完要么 `continue`，要么 `./debug.sh stop <ID>`。
- 定位器的写法见 `backend/app/workflows/definition.py`：`role`+`name`、`label`、`placeholder`、`text`、`css` 只能选一种，iframe 里的元素加上 `frame`（iframe 的 CSS 选择器）。条件可以是 `visible`、`text`、`url_contains`、`not`、`any`。
