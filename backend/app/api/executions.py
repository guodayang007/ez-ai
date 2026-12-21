import json
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import config
from ..execution.runner import ExecutionError
from ..storage.db import session
from ..trigger.service import trigger_execution
from .deps import CurrentUser, current_user, executor

router = APIRouter(prefix="/api", tags=["executions"])

SUMMARY_COLUMNS = """e.id, e.code, e.user_id, u.display_name AS user_name, e.workflow_id, e.workflow_name, e.version,
    e.mode, e.debug, e.status, e.payment_status, e.unbind_status, e.current_step, e.points_charged, e.error, e.message,
    e.created_at, e.started_at, e.finished_at,
    EXISTS(SELECT 1 FROM points_ledger l WHERE l.execution_id=e.id AND l.reason='refund') AS refunded"""


class TriggerBody(BaseModel):
    workflow_version_id: str
    inputs: dict = Field(default_factory=dict)


def _summary(row) -> dict:
    data = dict(row)
    data["refunded"] = bool(data["refunded"])
    data["debug"] = bool(data["debug"])
    return data


def execution_detail(execution_id: str, user: CurrentUser | None = None) -> dict:
    with session() as db:
        row = db.execute(f"SELECT {SUMMARY_COLUMNS}, e.inputs FROM executions e JOIN users u ON u.id=e.user_id "
                         "WHERE e.id=?", (execution_id,)).fetchone()
        if not row or (user and not user.is_admin and row["user_id"] != user.id):
            raise HTTPException(404, "执行不存在")
        steps = db.execute("SELECT seq, step_id, type, name, status, message, screenshot, started_at, finished_at "
                           "FROM execution_steps WHERE execution_id=? ORDER BY seq", (execution_id,)).fetchall()
    data = _summary(row)
    data["inputs"] = json.loads(data["inputs"])
    data["steps"] = [dict(s) for s in steps]
    return data


@router.get("/catalog")
def catalog(_: CurrentUser = Depends(current_user)):
    with session() as db:
        rows = db.execute(
            """SELECT w.id AS workflow_id, w.name, w.description, w.platform, v.id AS version_id, v.version,
                      v.price, v.definition
               FROM workflows w JOIN workflow_versions v ON v.workflow_id=w.id
               WHERE w.status='published'
                 AND v.version=(SELECT MAX(version) FROM workflow_versions WHERE workflow_id=w.id)
               ORDER BY w.name""").fetchall()
    result = []
    for row in rows:
        data = dict(row)
        definition = json.loads(data.pop("definition"))
        data["inputs"] = definition.get("inputs", [])
        data["session_type"] = definition.get("session_type")
        result.append(data)
    return result


@router.post("/executions")
def trigger(body: TriggerBody, idempotency_key: str = Header(alias="Idempotency-Key"),
            user: CurrentUser = Depends(current_user), runner=Depends(executor)):
    key = idempotency_key.strip()
    if not key or len(key) > 128:
        raise HTTPException(400, "需要有效的 Idempotency-Key")
    execution_id = trigger_execution(user.id, body.workflow_version_id, body.inputs, key)
    detail = execution_detail(execution_id)
    if detail["status"] == "queued":
        runner.submit(execution_id)  # 重复提交时，排队中的执行只会运行一次（run 内部按状态判断）
    return detail


@router.get("/executions")
def list_executions(status: str | None = None, q: str | None = None, user: CurrentUser = Depends(current_user)):
    sql = f"SELECT {SUMMARY_COLUMNS} FROM executions e JOIN users u ON u.id=e.user_id WHERE 1=1"
    params: list = []
    if not user.is_admin:
        sql += " AND e.user_id=?"
        params.append(user.id)
    if status:
        sql += " AND e.status=?"
        params.append(status)
    if q:
        sql += " AND (e.code LIKE ? OR e.workflow_name LIKE ? OR u.display_name LIKE ? OR e.id=?)"
        params += [f"%{q}%"] * 3 + [q]
    sql += " ORDER BY e.created_at DESC LIMIT 200"
    with session() as db:
        return [_summary(r) for r in db.execute(sql, params).fetchall()]


@router.get("/executions/{execution_id}")
def get_execution(execution_id: str, user: CurrentUser = Depends(current_user)):
    return execution_detail(execution_id, user)


@router.post("/executions/{execution_id}/resume")
def resume(execution_id: str, user: CurrentUser = Depends(current_user), runner=Depends(executor)):
    execution_detail(execution_id, user)
    try:
        runner.resume(execution_id)
    except ExecutionError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return execution_detail(execution_id)


@router.post("/executions/{execution_id}/cancel")
def cancel(execution_id: str, user: CurrentUser = Depends(current_user), runner=Depends(executor)):
    execution_detail(execution_id, user)
    try:
        runner.cancel(execution_id)
    except ExecutionError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return execution_detail(execution_id)


@router.get("/executions/{execution_id}/screenshots/{name}")
def screenshot(execution_id: str, name: str, user: CurrentUser = Depends(current_user)):
    execution_detail(execution_id, user)
    if "/" in name or "\\" in name or not name.endswith(".png"):
        raise HTTPException(404, "截图不存在")
    path = Path(config.ARTIFACT_DIR) / execution_id / name
    if not path.is_file():
        raise HTTPException(404, "截图不存在")
    return FileResponse(path, media_type="image/png")
