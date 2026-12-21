import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..storage.db import now, session, transaction
from ..trigger.service import create_simulation
from ..workflows.definition import step_types, validate_definition
from .deps import CurrentUser, executor, require_admin
from .executions import execution_detail

router = APIRouter(prefix="/api", tags=["workflows"])
PLATFORMS = ("chatgpt", "claude", "gemini", "other")
EMPTY_DEFINITION = {"inputs": ["account_id", "payment_method_id"], "steps": []}


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    platform: str = "other"


class WorkflowUpdate(WorkflowCreate):
    definition: dict
    price: int = Field(ge=0, le=1_000_000)


class DefinitionBody(BaseModel):
    definition: dict


class SimulateBody(BaseModel):
    inputs: dict = Field(default_factory=dict)
    debug: bool = False  # 失败时暂停并保持浏览器打开，可探测页面、改步骤后从失败处继续
    breakpoints: list[str] = Field(default_factory=list)  # 调试模式下在这些步骤执行前暂停；"*" 表示每一步
    observe_ms: int = Field(default=0, ge=0, le=10000)  # 观察模式：每步执行前高亮元素并停留
    hold_at_end: bool = False  # 流程走完后保持浏览器打开


LIST_SQL = """
SELECT w.*, v.version AS latest_version, v.id AS latest_version_id, v.price AS latest_price,
       v.definition AS latest_definition,
       (SELECT COUNT(*) FROM executions e WHERE e.workflow_id=w.id AND e.mode='live') AS execution_count,
       (SELECT MAX(created_at) FROM executions e WHERE e.workflow_id=w.id AND e.mode='live') AS last_executed_at
FROM workflows w
LEFT JOIN workflow_versions v ON v.workflow_id=w.id
     AND v.version=(SELECT MAX(version) FROM workflow_versions WHERE workflow_id=w.id)
"""


def _summary(row) -> dict:
    data = dict(row)
    definition = data.pop("draft_definition")
    latest = data.pop("latest_definition")
    data["has_unpublished_changes"] = latest is None or (
        json.loads(latest) != json.loads(definition) or data["latest_price"] != data["draft_price"])
    return data


def _detail(workflow_id: str) -> dict:
    with session() as db:
        row = db.execute(LIST_SQL + " WHERE w.id=?", (workflow_id,)).fetchone()
        if not row:
            raise HTTPException(404, "编排不存在")
        versions = db.execute("SELECT id, version, price, created_at FROM workflow_versions "
                              "WHERE workflow_id=? ORDER BY version DESC", (workflow_id,)).fetchall()
    data = _summary(row)
    data["definition"] = json.loads(row["draft_definition"])
    data["versions"] = [dict(v) for v in versions]
    return data


def _check_platform(platform: str) -> None:
    if platform not in PLATFORMS:
        raise HTTPException(422, "平台只能是 chatgpt / claude / gemini / other")


@router.get("/step-types")
def list_step_types():
    return step_types()


@router.get("/workflows")
def list_workflows(_: CurrentUser = Depends(require_admin)):
    with session() as db:
        rows = db.execute(LIST_SQL + " ORDER BY w.updated_at DESC").fetchall()
    return [_summary(r) for r in rows]


@router.post("/workflows")
def create_workflow(body: WorkflowCreate, _: CurrentUser = Depends(require_admin)):
    _check_platform(body.platform)
    workflow_id = str(uuid.uuid4())
    with transaction() as db:
        db.execute(
            """INSERT INTO workflows(id, name, description, platform, draft_definition, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?)""",
            (workflow_id, body.name, body.description, body.platform, json.dumps(EMPTY_DEFINITION), now(), now()))
    return _detail(workflow_id)


@router.get("/workflows/{workflow_id}")
def get_workflow(workflow_id: str, _: CurrentUser = Depends(require_admin)):
    return _detail(workflow_id)


@router.put("/workflows/{workflow_id}")
def save_draft(workflow_id: str, body: WorkflowUpdate, _: CurrentUser = Depends(require_admin)):
    _check_platform(body.platform)
    if not isinstance(body.definition.get("steps", []), list):
        raise HTTPException(422, "steps 必须是数组")
    with transaction() as db:
        result = db.execute(
            """UPDATE workflows SET name=?, description=?, platform=?, draft_definition=?, draft_price=?,
               updated_at=? WHERE id=?""",
            (body.name, body.description, body.platform, json.dumps(body.definition, ensure_ascii=False),
             body.price, now(), workflow_id))
        if not result.rowcount:
            raise HTTPException(404, "编排不存在")
    return _detail(workflow_id)


@router.post("/workflows/{workflow_id}/validate")
def validate(workflow_id: str, body: DefinitionBody, _: CurrentUser = Depends(require_admin)):
    _detail(workflow_id)
    errors = validate_definition(body.definition)
    return {"valid": not errors, "errors": errors}


@router.post("/workflows/{workflow_id}/simulate")
def simulate(workflow_id: str, body: SimulateBody, user: CurrentUser = Depends(require_admin),
             runner=Depends(executor)):
    with session() as db:
        row = db.execute("SELECT draft_definition FROM workflows WHERE id=?", (workflow_id,)).fetchone()
    if not row:
        raise HTTPException(404, "编排不存在")
    errors = validate_definition(json.loads(row["draft_definition"]))
    if errors:
        raise HTTPException(422, detail={"message": "流程校验未通过，无法模拟运行", "errors": errors})
    execution_id = create_simulation(user.id, workflow_id, body.inputs, debug=body.debug)
    if body.debug:
        runner.debug_options[execution_id] = {
            "breakpoints": body.breakpoints, "observe_ms": body.observe_ms, "hold_at_end": body.hold_at_end}
    runner.submit(execution_id)
    return execution_detail(execution_id)


@router.post("/workflows/{workflow_id}/publish")
def publish(workflow_id: str, user: CurrentUser = Depends(require_admin)):
    with transaction() as db:
        workflow = db.execute("SELECT * FROM workflows WHERE id=?", (workflow_id,)).fetchone()
        if not workflow:
            raise HTTPException(404, "编排不存在")
        definition = json.loads(workflow["draft_definition"])
        errors = validate_definition(definition)
        if errors:
            raise HTTPException(422, detail={"message": "流程校验失败", "errors": errors})
        version = db.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM workflow_versions WHERE workflow_id=?",
                             (workflow_id,)).fetchone()[0]
        version_id = str(uuid.uuid4())
        db.execute(
            """INSERT INTO workflow_versions(id, workflow_id, version, price, definition, created_by, created_at)
               VALUES(?,?,?,?,?,?,?)""",
            (version_id, workflow_id, version, workflow["draft_price"], workflow["draft_definition"], user.id, now()))
        db.execute("UPDATE workflows SET status='published', updated_at=? WHERE id=?", (now(), workflow_id))
    return {"id": version_id, "workflow_id": workflow_id, "version": version, "price": workflow["draft_price"],
            "status": "published"}


@router.post("/workflows/{workflow_id}/deactivate")
def deactivate(workflow_id: str, _: CurrentUser = Depends(require_admin)):
    with transaction() as db:
        if not db.execute("UPDATE workflows SET status='inactive', updated_at=? WHERE id=? AND status='published'",
                          (now(), workflow_id)).rowcount:
            raise HTTPException(409, "只能停用已发布的编排")
    return _detail(workflow_id)


@router.post("/workflows/{workflow_id}/activate")
def activate(workflow_id: str, _: CurrentUser = Depends(require_admin)):
    with transaction() as db:
        has_version = db.execute("SELECT 1 FROM workflow_versions WHERE workflow_id=?", (workflow_id,)).fetchone()
        if not has_version or not db.execute(
                "UPDATE workflows SET status='published', updated_at=? WHERE id=? AND status='inactive'",
                (now(), workflow_id)).rowcount:
            raise HTTPException(409, "只能重新启用已停用且发布过的编排")
    return _detail(workflow_id)
