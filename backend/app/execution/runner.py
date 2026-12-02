"""浏览器编排执行器：单进程内按顺序执行（并发 1），保护账号和付款状态。"""
import asyncio
import json
import logging
import time
from pathlib import Path

from .. import config
from ..browser.page import BrowserProvider
from ..browser.sessions import SessionError, SessionInvalid, SessionSpec, parse_session
from ..steps import registry
from ..steps.basic import take_screenshot
from ..storage import crypto
from ..storage.db import now, session, transaction
from ..trigger.service import refund
from .context import Control, ExecutionContext, Outcome, PaymentUnknown, StepFailed

log = logging.getLogger("ez_ai.executor")
ACTIVE = ("queued", "running", "waiting_for_user")


class ExecutionError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class Executor:
    def __init__(self, provider: BrowserProvider):
        self.provider = provider
        self.queue: asyncio.Queue[str] = asyncio.Queue()
        self.controls: dict[str, Control] = {}
        self._task: asyncio.Task | None = None
        self.current: str | None = None

    # ---------- 生命周期 ----------
    async def start(self) -> None:
        for execution_id in recover():
            self.queue.put_nowait(execution_id)
        self._task = asyncio.create_task(self._loop(), name="executor")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    def submit(self, execution_id: str) -> None:
        self.queue.put_nowait(execution_id)

    async def _loop(self) -> None:
        while True:
            execution_id = await self.queue.get()
            self.current = execution_id
            try:
                await self.run(execution_id)
            except Exception:  # 防御：执行器循环不能因单次执行崩溃
                log.exception("execution %s crashed", execution_id)
                _finish(execution_id, "failed", error="执行器内部错误")
            finally:
                self.current = None
                self.controls.pop(execution_id, None)

    # ---------- 用户操作 ----------
    def resume(self, execution_id: str) -> None:
        control = self.controls.get(execution_id)
        with session() as db:
            row = db.execute("SELECT status FROM executions WHERE id=?", (execution_id,)).fetchone()
        if not row or row["status"] != "waiting_for_user" or not control:
            raise ExecutionError(409, "当前执行不在等待用户处理的状态")
        control.event.set()

    def cancel(self, execution_id: str) -> None:
        with transaction() as db:
            row = db.execute("SELECT status FROM executions WHERE id=?", (execution_id,)).fetchone()
            if not row:
                raise ExecutionError(404, "执行不存在")
            if row["status"] == "queued":
                db.execute(
                    """UPDATE executions SET status='cancelled', message='用户在执行开始前取消，积分已退回',
                       finished_at=?, session_enc=NULL WHERE id=? AND status='queued'""", (now(), execution_id))
                refund(db, execution_id, "执行开始前取消")
                return
            if row["status"] != "waiting_for_user":
                raise ExecutionError(409, "只能取消排队中或等待用户处理的执行")
        control = self.controls.get(execution_id)
        if control:
            control.cancelled = True
            control.event.set()
        else:
            _finish(execution_id, "cancelled", message="用户取消")

    # ---------- 执行 ----------
    async def run(self, execution_id: str) -> None:
        with transaction() as db:
            row = db.execute("SELECT * FROM executions WHERE id=?", (execution_id,)).fetchone()
            if not row or row["status"] != "queued":
                return
            db.execute("UPDATE executions SET status='running', started_at=? WHERE id=?", (now(), execution_id))
        definition = json.loads(row["definition"])
        inputs = json.loads(row["inputs"])

        ok, detail = self.provider.available()
        browser = None
        spec: SessionSpec | None = None
        if ok and "session" in definition.get("inputs", []):
            try:
                if not row["session_enc"]:
                    raise SessionError("Session 已清除")
                spec = parse_session(definition.get("session_type", ""), crypto.decrypt(row["session_enc"]))
            except Exception as exc:
                ok, detail = False, f"Session 无法使用：{exc if isinstance(exc, SessionError) else type(exc).__name__}"
        if ok:
            try:
                browser = await self.provider.open(_profile_key(row, inputs, spec), spec)
            except SessionInvalid as exc:
                detail = str(exc)
            except Exception as exc:
                log.exception("browser launch failed")
                detail = f"浏览器启动失败：{type(exc).__name__}"
        if browser is None:
            # 尚未执行任何编排步骤（不可能付款），退回积分
            with transaction() as db:
                refunded = refund(db, execution_id, detail)
            _finish(execution_id, "failed", error=detail + ("，积分已退回" if refunded else ""))
            return

        with transaction() as db:
            db.execute("UPDATE executions SET browser_started=1 WHERE id=?", (execution_id,))
        control = self.controls.setdefault(execution_id, Control())
        ctx = ExecutionContext(
            execution_id=execution_id, user_id=row["user_id"], mode=row["mode"], inputs=inputs,
            page=browser.page, artifact_dir=Path(config.ARTIFACT_DIR) / execution_id, control=control,
            payment_method_id=inputs.get("payment_method_id"),
            # 防重复付款的账号键：资料库账号优先，其次是 Session 识别出的平台账号
            account_key=inputs.get("account_id") or getattr(browser, "identity", None),
            backup_payment_method_ids=list(inputs.get("backup_payment_method_ids") or []),
        )
        try:
            await self._run_steps(ctx, definition["steps"])
        finally:
            try:
                await browser.close()
            except Exception:
                log.warning("browser close failed", exc_info=True)

    async def _run_steps(self, ctx: ExecutionContext, steps: list[dict]) -> None:
        index_of = {step["id"]: i for i, step in enumerate(steps)}
        i, seq, last = 0, 0, Outcome()
        while i < len(steps):
            step = steps[i]
            seq += 1
            if seq > config.MAX_STEP_RUNS:
                _finish(ctx.execution_id, "failed", error="步骤运行次数超过上限，可能存在分支循环")
                return
            step_row = _start_step(ctx.execution_id, seq, step)
            ctx.last_screenshot = None
            ctx.progress = lambda status, message, _row=step_row: _update_step(_row, status, message)
            try:
                outcome = await registry.get(step["type"])(ctx, step)
            except PaymentUnknown as exc:
                _update_step(step_row, "unknown", str(exc), ctx.last_screenshot)
                _finish(ctx.execution_id, "payment_unknown", error=str(exc))
                return
            except StepFailed as exc:
                shot = ctx.last_screenshot or await take_screenshot(ctx, f"{int(time.time() * 1000)}-{step['id']}-failed.png")
                _update_step(step_row, exc.step_status, str(exc), shot)
                _finish(ctx.execution_id, "failed", error=str(exc))
                return
            except Exception as exc:
                log.exception("step %s failed", step["id"])
                if ctx.payment_status == "submitting":  # 防御：付款状态未落定时一律按结果不明处理
                    _update_step(step_row, "unknown", "付款提交过程中出现异常")
                    _finish(ctx.execution_id, "payment_unknown", error="付款提交过程中出现异常，请人工核实")
                    return
                shot = await take_screenshot(ctx, f"{int(time.time() * 1000)}-{step['id']}-failed.png")
                _update_step(step_row, "failed", f"步骤异常：{type(exc).__name__}", shot)
                _finish(ctx.execution_id, "failed", error=f"步骤“{step.get('name') or step['id']}”异常")
                return

            if outcome.status == "waiting":
                _update_step(step_row, "waiting", outcome.message)
                _set_status(ctx.execution_id, "waiting_for_user", outcome.message)
                await ctx.control.event.wait()
                ctx.control.event.clear()
                if ctx.control.cancelled:
                    _update_step(step_row, "failed", "用户取消执行")
                    _finish(ctx.execution_id, "cancelled", message="用户在人工检查点取消执行")
                    return
                _set_status(ctx.execution_id, "running", None)
                _update_step(step_row, "succeeded", "用户已处理，继续执行")
            else:
                _update_step(step_row, outcome.status, outcome.message, ctx.last_screenshot)
            last = outcome
            if outcome.finish:
                break
            target = outcome.goto or step.get("next")
            i = index_of[target] if target else i + 1

        with session() as db:
            unbind = db.execute("SELECT unbind_status FROM executions WHERE id=?",
                                (ctx.execution_id,)).fetchone()["unbind_status"]
        if unbind == "failed":
            message = "已付款，未解绑：请手动删除平台保存的银行卡"
        elif ctx.payment_status == "paid":
            message = "付款成功" + ("，支付方式已解绑" if unbind == "removed" else "")
        else:
            message = last.message if last.finish else "流程完成"
        _finish(ctx.execution_id, "succeeded", message=message)


# ---------- 持久化辅助 ----------
def _start_step(execution_id: str, seq: int, step: dict) -> int:
    name = step.get("name") or step["id"]
    with transaction() as db:
        cursor = db.execute(
            """INSERT INTO execution_steps(execution_id, seq, step_id, type, name, status, started_at)
               VALUES(?,?,?,?,?, 'running', ?)""", (execution_id, seq, step["id"], step["type"], name, now()))
        db.execute("UPDATE executions SET current_step=? WHERE id=?", (name, execution_id))
        return cursor.lastrowid


def _update_step(step_row: int, status: str, message: str | None, screenshot: str | None = None) -> None:
    done = None if status in ("running", "waiting", "submitting") else now()
    with transaction() as db:
        db.execute(
            """UPDATE execution_steps SET status=?, message=?, screenshot=COALESCE(?, screenshot), finished_at=?
               WHERE id=?""", (status, message, screenshot, done, step_row))


def _set_status(execution_id: str, status: str, message: str | None) -> None:
    with transaction() as db:
        db.execute("UPDATE executions SET status=?, message=? WHERE id=?", (status, message, execution_id))


def _profile_key(row, inputs: dict, spec: SessionSpec | None) -> str:
    """浏览器配置目录：同一平台账号固定使用同一个配置（以及同一套指纹）。"""
    if inputs.get("account_id"):
        return inputs["account_id"]
    if spec and spec.identity:
        return "session-" + spec.identity
    if spec:
        return f"user-{row['user_id']}-{spec.session_type}"
    return f"user-{row['user_id']}"


def _finish(execution_id: str, status: str, message: str | None = None, error: str | None = None) -> None:
    with transaction() as db:
        db.execute("UPDATE executions SET status=?, message=?, error=?, finished_at=?, session_enc=NULL WHERE id=?",
                   (status, message, error, now(), execution_id))


def recover() -> list[str]:
    """进程启动时处理上次未完成的执行；返回需要重新排队的执行。"""
    with transaction() as db:
        for row in db.execute("SELECT * FROM executions WHERE status IN ('running','waiting_for_user')").fetchall():
            if row["payment_status"] == "submitting":
                db.execute("UPDATE payment_attempts SET status='unknown', updated_at=? "
                           "WHERE execution_id=? AND status='submitting'", (now(), row["id"]))
                db.execute(
                    """UPDATE executions SET status='payment_unknown', payment_status='unknown', finished_at=?, session_enc=NULL,
                       error='执行进程重启时付款仍在提交中，结果不明，请人工核实' WHERE id=?""", (now(), row["id"]))
                db.execute("UPDATE execution_steps SET status='unknown', finished_at=? "
                           "WHERE execution_id=? AND status IN ('running','submitting')", (now(), row["id"]))
                continue
            error = "执行进程重启，执行中断"
            if not row["browser_started"] and refund(db, row["id"], "执行进程重启，浏览器未启动"):
                error += "，积分已退回"
            db.execute("UPDATE executions SET status='failed', error=?, finished_at=?, session_enc=NULL WHERE id=?",
                       (error, now(), row["id"]))
            db.execute("UPDATE execution_steps SET status='failed', message='执行进程重启', finished_at=? "
                       "WHERE execution_id=? AND status IN ('running','waiting')", (now(), row["id"]))
        return [r["id"] for r in db.execute("SELECT id FROM executions WHERE status='queued' ORDER BY created_at")]
