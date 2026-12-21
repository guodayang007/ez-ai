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
from . import debug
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
        self.contexts: dict[str, ExecutionContext] = {}  # 正在执行（含暂停中）的上下文，供调试接口使用
        # 调试运行启动时的选项：breakpoints（断点）、observe_ms（观察模式每步停留）、hold_at_end（走完后保持浏览器）
        self.debug_options: dict[str, dict] = {}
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
                self.contexts.pop(execution_id, None)
                debug.write_report(execution_id)

    # ---------- 用户操作 ----------
    def paused(self, execution_id: str) -> ExecutionContext:
        """返回暂停中（等待用户 / 调试暂停）的执行上下文；此时浏览器保持打开，可以在页面上探测。"""
        ctx = self.contexts.get(execution_id)
        with session() as db:
            row = db.execute("SELECT status FROM executions WHERE id=?", (execution_id,)).fetchone()
        if not ctx or not row or row["status"] != "waiting_for_user":
            raise ExecutionError(409, "执行不在暂停状态，浏览器没有保持打开")
        return ctx

    def debug_continue(self, execution_id: str, step: str | None, steps: list[dict] | None,
                       breakpoints: list[str] | None) -> None:
        ctx = self.paused(execution_id)
        if not ctx.debug:
            raise ExecutionError(409, "只有调试模式的模拟运行可以改写步骤或跳转")
        ids = [s["id"] for s in (steps or ctx.steps)]
        target = step or ctx.paused_step
        if target and target not in ids:
            raise ExecutionError(422, f"步骤 {target} 不存在")
        if breakpoints is not None:
            ctx.control.breakpoints = set(breakpoints)
        ctx.control.jump = {"step": target, "steps": steps}
        ctx.control.event.set()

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
            debug=bool(row["debug"]) and row["mode"] == "simulate",
            # 防重复付款的账号键：资料库账号优先，其次是 Session 识别出的平台账号
            account_key=inputs.get("account_id") or getattr(browser, "identity", None),
            backup_payment_method_ids=list(inputs.get("backup_payment_method_ids") or []),
        )
        options = self.debug_options.pop(execution_id, {})
        ctx.control.breakpoints = set(options.get("breakpoints") or [])
        ctx.observe_ms = int(options.get("observe_ms") or 0)
        ctx.hold_at_end = bool(options.get("hold_at_end"))
        self.contexts[execution_id] = ctx
        try:
            await self._run_steps(ctx, definition["steps"])
        finally:
            try:
                await browser.close()
            except Exception:
                log.warning("browser close failed", exc_info=True)

    async def _run_steps(self, ctx: ExecutionContext, steps: list[dict]) -> None:
        ctx.steps = steps
        i, seq, last = 0, 0, Outcome()
        resumed_at: str | None = None  # 刚从暂停恢复的步骤：不再次停在同一断点
        while True:
            while i < len(steps):
                step = steps[i]
                name = step.get("name") or step["id"]
                bps = ctx.control.breakpoints
                if ctx.debug and resumed_at != step["id"] and (step["id"] in bps or "*" in bps):
                    resolved = await self._debug_pause(ctx, step, f"断点：即将执行步骤“{name}”（{step['id']}）")
                    if isinstance(resolved, str):
                        _finish(ctx.execution_id, "cancelled", message=resolved)
                        return
                    steps, i = resolved
                    resumed_at = steps[i]["id"]
                    continue
                resumed_at = None
                seq += 1
                if seq > config.MAX_STEP_RUNS:
                    _finish(ctx.execution_id, "failed", error="步骤运行次数超过上限，可能存在分支循环")
                    return
                step_row = _start_step(ctx.execution_id, seq, step)
                started = time.time()
                ctx.last_screenshot = None
                ctx.progress = lambda status, message, _row=step_row: _update_step(_row, status, message)
                if ctx.debug and ctx.observe_ms:
                    await _observe(ctx, step)
                error: str | None = None
                try:
                    outcome = await registry.get(step["type"])(ctx, step)
                except PaymentUnknown as exc:
                    _update_step(step_row, "unknown", str(exc), ctx.last_screenshot)
                    await debug.capture(ctx, seq, step, "unknown", started=started, error=str(exc), full=True)
                    _finish(ctx.execution_id, "payment_unknown", error=str(exc))
                    return
                except StepFailed as exc:
                    shot = ctx.last_screenshot or await take_screenshot(ctx, f"{int(time.time() * 1000)}-{step['id']}-failed.png")
                    _update_step(step_row, exc.step_status, str(exc), shot)
                    error, status, detail = str(exc), exc.step_status, str(exc)
                except Exception as exc:
                    log.exception("step %s failed", step["id"])
                    if ctx.payment_status == "submitting":  # 防御：付款状态未落定时一律按结果不明处理
                        _update_step(step_row, "unknown", "付款提交过程中出现异常")
                        await debug.capture(ctx, seq, step, "unknown", started=started, full=True,
                                            error=f"{type(exc).__name__}: {exc}")
                        _finish(ctx.execution_id, "payment_unknown", error="付款提交过程中出现异常，请人工核实")
                        return
                    shot = await take_screenshot(ctx, f"{int(time.time() * 1000)}-{step['id']}-failed.png")
                    _update_step(step_row, "failed", f"步骤异常：{type(exc).__name__}", shot)
                    error, status, detail = f"步骤“{name}”异常", "failed", f"{type(exc).__name__}: {exc}"

                if error is not None:
                    await debug.capture(ctx, seq, step, status, started=started, error=detail, full=True)
                    # 只有模拟运行的调试模式、且没有任何付款动作时才暂停，保证重试不会产生付款
                    if not ctx.debug or ctx.payment_status != "none":
                        _finish(ctx.execution_id, "failed", error=error)
                        return
                    resolved = await self._debug_pause(ctx, step, f"调试暂停：步骤“{name}”失败：{error}")
                    if isinstance(resolved, str):
                        _finish(ctx.execution_id, "failed", error=error, message=resolved)
                        return
                    steps, i = resolved
                    resumed_at = steps[i]["id"]
                    continue

                await debug.capture(ctx, seq, step, outcome.status, started=started,
                                    full=outcome.status == "waiting" or step["type"] == "screenshot")
                if outcome.status == "waiting":
                    _update_step(step_row, "waiting", outcome.message)
                    _set_status(ctx.execution_id, "waiting_for_user", outcome.message)
                    ctx.paused_step = step["id"]
                    await ctx.control.event.wait()
                    ctx.control.event.clear()
                    ctx.paused_step = None
                    if ctx.control.cancelled:
                        _update_step(step_row, "failed", "用户取消执行")
                        _finish(ctx.execution_id, "cancelled", message="用户在人工检查点取消执行")
                        return
                    _set_status(ctx.execution_id, "running", None)
                    _update_step(step_row, "succeeded", "用户已处理，继续执行")
                    if ctx.control.jump:  # 调试：从人工检查点跳到指定步骤
                        steps, i = self._apply_jump(ctx, steps, step["id"])
                        resumed_at = steps[i]["id"]
                        continue
                else:
                    _update_step(step_row, outcome.status, outcome.message, ctx.last_screenshot)
                last = outcome
                if outcome.finish:
                    break
                target = outcome.goto or step.get("next")
                i = _index(steps, target) if target else i + 1

            # 调试：流程走完后保持浏览器打开，可以查看页面，或从任意一步重新执行
            if not (ctx.debug and ctx.hold_at_end) or ctx.payment_status != "none":
                break
            target = await self._hold_at_end(ctx, last)
            if target is None:
                break
            steps, i = self._apply_jump(ctx, ctx.steps, target)
            resumed_at = steps[i]["id"]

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

    async def _hold_at_end(self, ctx: ExecutionContext, last: Outcome) -> str | None:
        """流程走完后的调试暂停。返回要重新开始的步骤 id；结束调试时返回 None。"""
        ctx.paused_step = None
        ctx.control.jump = None
        done = f"{last.message}。" if last.finish and last.message else ""
        _set_status(ctx.execution_id, "waiting_for_user",
                    f"流程走完：{done}浏览器保持打开，可以查看页面，或选择一步重新执行")
        debug.write_report(ctx.execution_id)
        try:
            await asyncio.wait_for(ctx.control.event.wait(), config.DEBUG_PAUSE_TIMEOUT_S)
        except TimeoutError:
            return None
        ctx.control.event.clear()
        jump = ctx.control.jump or {}
        if ctx.control.cancelled or not jump.get("step"):
            ctx.control.jump = None
            return None
        _set_status(ctx.execution_id, "running", None)
        return jump["step"]

    async def _debug_pause(self, ctx: ExecutionContext, step: dict, message: str) -> tuple[list[dict], int] | str:
        """调试暂停：浏览器保持打开，等待“继续 / 从某步继续 / 结束”。返回新的步骤与位置，或结束原因。"""
        ctx.paused_step = step["id"]
        ctx.control.jump = None
        _set_status(ctx.execution_id, "waiting_for_user", message)
        debug.write_report(ctx.execution_id)
        try:
            await asyncio.wait_for(ctx.control.event.wait(), config.DEBUG_PAUSE_TIMEOUT_S)
        except TimeoutError:
            return f"调试暂停超过 {config.DEBUG_PAUSE_TIMEOUT_S // 60} 分钟，已结束"
        finally:
            ctx.paused_step = None
        ctx.control.event.clear()
        if ctx.control.cancelled:
            return "调试已结束"
        _set_status(ctx.execution_id, "running", None)
        return self._apply_jump(ctx, steps=ctx.steps, default=step["id"])

    def _apply_jump(self, ctx: ExecutionContext, steps: list[dict], default: str) -> tuple[list[dict], int]:
        jump, ctx.control.jump = ctx.control.jump or {}, None
        if jump.get("steps"):
            steps = ctx.steps = jump["steps"]
            with transaction() as db:
                row = db.execute("SELECT definition FROM executions WHERE id=?", (ctx.execution_id,)).fetchone()
                definition = {**json.loads(row["definition"]), "steps": steps}
                db.execute("UPDATE executions SET definition=? WHERE id=?",
                           (json.dumps(definition, ensure_ascii=False), ctx.execution_id))
        target = jump.get("step") or default
        return steps, _index(steps, target)


async def _observe(ctx: ExecutionContext, step: dict) -> None:
    """观察模式：执行前先高亮要操作的元素，并停留一会儿，方便在浏览器画面里跟上流程。"""
    target = step.get("target") or (step.get("condition") or {}).get("visible")
    highlight = getattr(ctx.page, "highlight", None)
    if target and highlight:
        await highlight(target)
    await asyncio.sleep(ctx.observe_ms / 1000)


def _index(steps: list[dict], step_id: str) -> int:
    for i, step in enumerate(steps):
        if step["id"] == step_id:
            return i
    raise StepFailed(f"跳转目标步骤不存在：{step_id}")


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
