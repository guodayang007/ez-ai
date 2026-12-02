import logging
import time

from ..browser.page import ElementNotFound, check, describe_condition, describe_target, wait_until
from ..execution.context import ExecutionContext, Outcome, StepFailed
from .registry import register, timeout_of

log = logging.getLogger(__name__)
OPTIONAL_FILL_TIMEOUT_MS = 5000


@register("navigate")
async def navigate(ctx: ExecutionContext, step: dict) -> Outcome:
    try:
        await ctx.page.goto(step["url"], timeout_of(step))
    except Exception as exc:
        raise StepFailed(f"打开页面失败：{type(exc).__name__}") from exc
    return Outcome(f"已打开 {step['url']}")


@register("click")
async def click(ctx: ExecutionContext, step: dict) -> Outcome:
    try:
        await ctx.page.click(step["target"], timeout_of(step))
    except ElementNotFound as exc:
        raise StepFailed(f"未找到元素 {describe_target(step['target'])}") from exc
    return Outcome(f"已点击 {describe_target(step['target'])}")


@register("fill")
async def fill(ctx: ExecutionContext, step: dict) -> Outcome:
    """optional=true：输入框没出现或资料里没有该字段时跳过（结账表单的地址字段因地区而异）。"""
    optional = step.get("optional", False)
    if "value_from" in step:
        try:
            value = ctx.resolve_secret(step["value_from"])
        except StepFailed:
            if optional:
                return Outcome(f"资料中没有 {step['value_from']}，已跳过", status="skipped")
            raise
        ctx.sensitive_targets.append(step["target"])  # 先登记遮罩：填写中途失败的截图也不能露出
        shown = f"安全变量 {step['value_from']}"
    else:
        value = step["value"]
        shown = "固定值"
    timeout = step.get("timeout_ms", OPTIONAL_FILL_TIMEOUT_MS) if optional else timeout_of(step)
    try:
        await ctx.page.fill(step["target"], value, timeout)
    except ElementNotFound as exc:
        if optional:
            return Outcome(f"未出现输入框 {describe_target(step['target'])}，已跳过", status="skipped")
        raise StepFailed(f"未找到输入框 {describe_target(step['target'])}") from exc
    return Outcome(f"已填写（{shown}）")


@register("wait_for")
async def wait_for(ctx: ExecutionContext, step: dict) -> Outcome:
    if not await wait_until(ctx.page, step["condition"], timeout_of(step)):
        raise StepFailed("等待超时：" + describe_condition(step["condition"]))
    return Outcome("条件已满足：" + describe_condition(step["condition"]))


@register("assert")
async def assert_(ctx: ExecutionContext, step: dict) -> Outcome:
    # 页面可能仍在加载，在超时时间内条件成立即通过；默认等待较短
    ok = await wait_until(ctx.page, step["condition"], step.get("timeout_ms", 5000))
    if ok:
        return Outcome("检查通过：" + describe_condition(step["condition"]))
    on_false = step.get("on_false") or {"action": "fail"}
    message = step.get("message") or ("检查未通过：" + describe_condition(step["condition"]))
    if on_false["action"] == "finish":
        return Outcome(message + "，流程正常结束", finish=True)
    if on_false["action"] == "goto":
        return Outcome(message + f"，跳转到 {on_false['step']}", goto=on_false["step"])
    raise StepFailed(message)


@register("branch")
async def branch(ctx: ExecutionContext, step: dict) -> Outcome:
    result = await check(ctx.page, step["condition"])
    target = step.get("then") if result else step.get("else")
    label = "满足" if result else "不满足"
    return Outcome(f"条件{label}：{describe_condition(step['condition'])}" + (f" → {target}" if target else ""),
                   goto=target or None)


@register("screenshot")
async def screenshot(ctx: ExecutionContext, step: dict) -> Outcome:
    name = await take_screenshot(ctx, f"{int(time.time() * 1000)}-{step['id']}.png", step.get("mask") or [])
    return Outcome("已保存截图" if name else "截图失败（不影响流程）")


async def take_screenshot(ctx: ExecutionContext, name: str, extra_mask: list[dict] | None = None) -> str | None:
    """截图时自动遮罩所有填写过安全变量的输入框。失败不影响流程。"""
    try:
        ctx.artifact_dir.mkdir(parents=True, exist_ok=True)
        await ctx.page.screenshot(str(ctx.artifact_dir / name), [*ctx.sensitive_targets, *(extra_mask or [])])
        ctx.last_screenshot = name
        return name
    except Exception:
        log.warning("screenshot %s failed", name, exc_info=True)
        return None


@register("human_checkpoint")
async def human_checkpoint(ctx: ExecutionContext, step: dict) -> Outcome:
    # 实际的等待由执行器处理（需要更新执行状态），这里只返回说明
    return Outcome(step["message"], status="waiting")
