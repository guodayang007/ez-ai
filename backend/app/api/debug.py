"""执行调试接口（仅管理员）。

- 报告与证据：任何执行结束后都可读取 `report.md` 与各步骤证据。
- 现场操作：执行暂停（调试暂停 / 人工检查点）时浏览器保持打开，可以抓取页面结构、试定位与条件、
  在当前页面执行单个步骤；调试模式的模拟运行还可以改写步骤后从任意一步继续。
"""
import json
import re
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from ..browser.page import explain
from ..execution import debug
from ..execution.context import StepFailed
from ..execution.runner import ExecutionError
from ..steps import registry
from ..steps.basic import take_screenshot
from ..storage.db import now, session, transaction
from ..workflows.definition import _check_condition, _check_target, validate_definition
from .deps import CurrentUser, executor, require_admin
from .executions import execution_detail

router = APIRouter(prefix="/api/executions/{execution_id}/debug", tags=["debug"])
# 单步试运行不允许付款类与人工检查点步骤
EXEC_TYPES = {"navigate", "click", "fill", "wait_for", "assert", "branch", "screenshot"}


class ProbeBody(BaseModel):
    target: dict | None = None
    condition: dict | None = None


class PickBody(BaseModel):
    ref: str = Field(pattern=r"^(f\d+)?e\d+$")
    role: str | None = None
    name: str | None = None


class ExecBody(BaseModel):
    step: dict


class ContinueBody(BaseModel):
    from_step: str | None = None  # 为空：重试暂停所在的步骤
    definition: dict | None = None  # 新的编排定义（只替换步骤）
    breakpoints: list[str] | None = None


def _paused(runner, execution_id: str):
    try:
        return runner.paused(execution_id)
    except ExecutionError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@router.get("/report", response_class=PlainTextResponse)
def report(execution_id: str, _: CurrentUser = Depends(require_admin)):
    execution_detail(execution_id)
    debug.write_report(execution_id)
    return debug.build_report(execution_id)


@router.get("/evidence")
def evidence(execution_id: str, _: CurrentUser = Depends(require_admin)):
    execution_detail(execution_id)
    return debug.load_evidence(execution_id)


@router.get("/state")
def state(execution_id: str, _: CurrentUser = Depends(require_admin), runner=Depends(executor)):
    """浏览器是否仍保持打开（可以做现场操作）、暂停所在步骤与断点。"""
    detail = execution_detail(execution_id)
    ctx = runner.contexts.get(execution_id)
    live = bool(ctx) and detail["status"] == "waiting_for_user"
    return {"live": live, "debug": bool(ctx and ctx.debug) or detail["debug"],
            "paused_step": ctx.paused_step if live else None,
            "breakpoints": sorted(ctx.control.breakpoints) if ctx else [],
            "steps": [s["id"] for s in ctx.steps] if ctx else [],
            "report_path": debug.shown_path(debug.debug_dir(execution_id) / "report.md")}


@router.post("/snapshot")
async def snapshot(execution_id: str, _: CurrentUser = Depends(require_admin), runner=Depends(executor)):
    ctx = _paused(runner, execution_id)
    async with ctx.lock:
        data = await debug.snapshot_now(ctx)
    debug.write_report(execution_id)
    return data


@router.post("/probe")
async def probe(execution_id: str, body: ProbeBody, _: CurrentUser = Depends(require_admin),
                runner=Depends(executor)):
    errors: list[str] = []
    if (body.target is None) == (body.condition is None):
        raise HTTPException(422, "target 与 condition 需要且只能填一个")
    if body.target is not None:
        _check_target(body.target, "target", errors)
    else:
        _check_condition(body.condition, "condition", errors)
    if errors:
        raise HTTPException(422, detail={"message": "参数不合法", "errors": errors})
    ctx = _paused(runner, execution_id)
    cond = body.condition or {"visible": body.target}
    async with ctx.lock:
        return debug.redact_result(await explain(ctx.page, cond))


@router.post("/pick")
async def pick(execution_id: str, body: PickBody, _: CurrentUser = Depends(require_admin),
               runner=Depends(executor)):
    """点选 ARIA 快照里的元素（ref），返回推荐定位及其匹配情况。"""
    ctx = _paused(runner, execution_id)
    suggest = getattr(ctx.page, "suggest", None)
    if not suggest:
        raise HTTPException(409, "当前浏览器不支持点选元素")
    async with ctx.lock:
        try:
            return debug.redact_result(await suggest(body.ref, body.role, body.name))
        except Exception as exc:
            raise HTTPException(409, f"找不到该元素，页面可能已变化，请重新抓取当前页面（{type(exc).__name__}）") from exc


class SaveDraftBody(BaseModel):
    definition: dict | None = None  # 为空：保存本次执行当前使用的定义


@router.post("/save-draft")
def save_draft(execution_id: str, body: SaveDraftBody | None = None, _: CurrentUser = Depends(require_admin)):
    """把定义保存为编排草稿（默认是本次执行当前使用的定义，含调试中改写的步骤）。"""
    detail = execution_detail(execution_id)
    with transaction() as db:
        definition = body.definition if body and body.definition is not None else json.loads(
            db.execute("SELECT definition FROM executions WHERE id=?", (execution_id,)).fetchone()["definition"])
        errors = validate_definition(definition)
        if errors:
            raise HTTPException(422, detail={"message": "编排定义校验未通过", "errors": errors})
        updated = db.execute("UPDATE workflows SET draft_definition=?, updated_at=? WHERE id=?",
                             (json.dumps(definition, ensure_ascii=False), now(), detail["workflow_id"]))
        if not updated.rowcount:
            raise HTTPException(404, "编排不存在")
    return {"workflow_id": detail["workflow_id"], "steps": len(definition["steps"])}


@router.get("/files/{name}", response_class=PlainTextResponse)
def file(execution_id: str, name: str, _: CurrentUser = Depends(require_admin)):
    """读取证据文件（ARIA 快照等，已脱敏）。"""
    execution_detail(execution_id)
    if not re.fullmatch(r"[\w.-]+\.(aria\.yaml|json|md)", name) or ".." in name:
        raise HTTPException(404, "文件不存在")
    path = debug.debug_dir(execution_id) / name
    if not path.is_file():
        raise HTTPException(404, "文件不存在")
    return path.read_text()


@router.post("/exec")
async def exec_step(execution_id: str, body: ExecBody, _: CurrentUser = Depends(require_admin),
                    runner=Depends(executor)):
    """在当前页面执行单个步骤（不写入步骤时间线），返回结果与执行后的页面现场。"""
    step = {"id": "debug-exec", "name": "调试单步", **body.step}
    if step.get("type") not in EXEC_TYPES:
        raise HTTPException(422, "单步试运行只支持：" + " / ".join(sorted(EXEC_TYPES)))
    errors = [e for e in validate_definition({"inputs": ["account_id", "payment_method_id"], "steps": [step]})
              if "跳转目标" not in e]
    if errors:
        raise HTTPException(422, detail={"message": "步骤不合法", "errors": errors})
    ctx = _paused(runner, execution_id)
    async with ctx.lock:
        try:
            outcome = await registry.get(step["type"])(ctx, step)
            result = {"ok": True, "status": outcome.status, "message": outcome.message, "goto": outcome.goto}
        except StepFailed as exc:
            result = {"ok": False, "message": str(exc)}
        except Exception as exc:
            result = {"ok": False, "message": f"{type(exc).__name__}: {exc}"[:500]}
        shot = await take_screenshot(ctx, f"{int(time.time() * 1000)}-debug-exec.png")
        evidence = await debug.snapshot_now(ctx, debug.step_checks(step))
    debug.write_report(execution_id)
    evidence.pop("aria", None)
    return debug.redact_result({**result, "screenshot": shot, "evidence": evidence})


@router.post("/continue")
def continue_(execution_id: str, body: ContinueBody, _: CurrentUser = Depends(require_admin),
              runner=Depends(executor)):
    steps = None
    if body.definition is not None:
        errors = validate_definition(body.definition)
        if errors:
            raise HTTPException(422, detail={"message": "编排定义校验未通过", "errors": errors})
        steps = body.definition["steps"]
    try:
        runner.debug_continue(execution_id, body.from_step, steps, body.breakpoints)
    except ExecutionError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return execution_detail(execution_id)


@router.get("/definition")
def definition(execution_id: str, _: CurrentUser = Depends(require_admin)):
    """当前执行使用的编排定义（调试中被改写过的步骤也在这里）。"""
    execution_detail(execution_id)
    with session() as db:
        row = db.execute("SELECT definition FROM executions WHERE id=?", (execution_id,)).fetchone()
    return json.loads(row["definition"])
