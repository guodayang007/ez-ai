"""受保护的付款步骤。

安全规则（架构文档第 6 节）：
- 真正点击提交前，先把付款尝试与 `submitting` 状态写入数据库；进程重启后看到该状态按结果不明处理。
- 只有页面明确显示拒付，才允许走换卡分支；超时、识别失败、点击异常一律按结果不明停止。
- 模拟运行时拒绝提交。
- 同一账号同一续费周期最多一次成功付款（数据库唯一索引保证）。
"""
import asyncio
import sqlite3
import time
from datetime import UTC, datetime

from .. import config
from ..browser.page import check, describe_target, wait_until
from ..execution.context import ExecutionContext, Outcome, PaymentUnknown, StepFailed
from ..storage.db import now, transaction
from .basic import take_screenshot
from .registry import register, timeout_of


def billing_period(step: dict) -> str:
    today = datetime.now(UTC)
    return today.strftime("%Y") if step.get("period") == "year" else today.strftime("%Y-%m")


def _set_payment(ctx: ExecutionContext, attempt_id: int, status: str) -> None:
    with transaction() as db:
        db.execute("UPDATE payment_attempts SET status=?, updated_at=? WHERE id=?", (status, now(), attempt_id))
        db.execute("UPDATE executions SET payment_status=? WHERE id=?", (status, ctx.execution_id))
    ctx.payment_status = status


def _reserve(ctx: ExecutionContext, period: str) -> int:
    try:
        with transaction() as db:
            cursor = db.execute(
                """INSERT INTO payment_attempts(execution_id, account_id, period, payment_method_id, status,
                   created_at, updated_at) VALUES(?,?,?,?, 'submitting', ?, ?)""",
                (ctx.execution_id, ctx.account_key, period, ctx.payment_method_id, now(), now()),
            )
            db.execute("UPDATE executions SET payment_status='submitting' WHERE id=?", (ctx.execution_id,))
            ctx.payment_status = "submitting"
            return cursor.lastrowid
    except sqlite3.IntegrityError as exc:
        raise StepFailed(f"该账号在 {period} 周期已有成功、进行中或结果不明的付款，已阻止重复付款") from exc


@register("payment_submit")
async def payment_submit(ctx: ExecutionContext, step: dict) -> Outcome:
    if ctx.simulate:
        return Outcome("模拟运行：执行器拒绝提交付款，流程在付款提交前停止", status="blocked", finish=True)

    target = step["target"]
    # 1. 提交前确认按钮存在；此时尚未提交，失败可以安全结束
    if not await wait_until(ctx.page, {"visible": target}, timeout_of(step)):
        raise StepFailed(f"未找到付款提交按钮 {describe_target(target)}（未提交付款）")

    if not ctx.account_key:
        raise StepFailed("无法确定付款的平台账号，无法防止重复付款，已阻止提交（未提交付款）")

    # 2. 先持久化 submitting，再点击
    attempt_id = _reserve(ctx, billing_period(step))
    ctx.progress("submitting", "付款提交中，结果确认前不会重试")

    # 3. 点击之后的任何异常都无法判断是否已经扣款
    try:
        await ctx.page.click(target, timeout_of(step))
    except Exception as exc:
        _set_payment(ctx, attempt_id, "unknown")
        await take_screenshot(ctx, f"{int(time.time() * 1000)}-{step['id']}-unknown.png")
        raise PaymentUnknown(f"点击提交时出现异常（{type(exc).__name__}），无法确认是否已扣款") from exc

    # 4. 等待页面给出明确结果
    deadline = time.monotonic() + step.get("result_timeout_ms", config.PAYMENT_RESULT_TIMEOUT_MS) / 1000
    result = None
    while result is None and time.monotonic() < deadline:
        try:
            if await check(ctx.page, step["success"]):
                result = "paid"
            elif await check(ctx.page, step["declined"]):
                result = "declined"
        except Exception:
            pass  # 页面跳转中，继续等待
        if result is None:
            await asyncio.sleep(0.5)

    shot = f"{int(time.time() * 1000)}-{step['id']}-{result or 'unknown'}.png"
    if result is None:
        _set_payment(ctx, attempt_id, "unknown")
        await take_screenshot(ctx, shot)
        raise PaymentUnknown("在超时时间内没有识别到明确的付款成功或拒付页面，已停止，请人工核实扣款状态")

    _set_payment(ctx, attempt_id, result)
    await take_screenshot(ctx, shot)
    if result == "paid":
        return Outcome("付款成功")

    if step.get("on_declined") and ctx.switch_card():
        return Outcome(f"付款被明确拒绝，换用第 {ctx.card_switches} 张备用卡重试", status="declined",
                       goto=step["on_declined"])
    raise StepFailed("付款被明确拒绝", step_status="declined")


@register("payment_method_remove")
async def payment_method_remove(ctx: ExecutionContext, step: dict) -> Outcome:
    if ctx.payment_status != "paid":
        return Outcome("未确认付款成功，跳过解绑", status="skipped")
    try:
        await ctx.page.click(step["target"], timeout_of(step))
        if step.get("confirm_target"):
            await ctx.page.click(step["confirm_target"], timeout_of(step))
        removed = await wait_until(ctx.page, step["verify_removed"], timeout_of(step))
    except Exception:
        removed = False
    status = "removed" if removed else "failed"
    with transaction() as db:
        db.execute("UPDATE executions SET unbind_status=? WHERE id=?", (status, ctx.execution_id))
    await take_screenshot(ctx, f"{int(time.time() * 1000)}-{step['id']}.png")
    if removed:
        return Outcome("已解绑并核验支付方式")
    # 解绑失败：记录为已付款、未解绑，不回到付款步骤，流程继续
    return Outcome("已付款，但解绑失败，请手动删除平台保存的银行卡", status="failed")
