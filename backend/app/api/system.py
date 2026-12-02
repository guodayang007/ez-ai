import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import config
from ..storage.db import now, session, transaction
from .deps import CurrentUser, current_user, require_admin
from .executions import SUMMARY_COLUMNS, _summary

router = APIRouter(prefix="/api", tags=["system"])


class AdjustBody(BaseModel):
    delta: int = Field(ge=-1_000_000, le=1_000_000)
    note: str = Field(default="", max_length=200)


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/me")
def me(user: CurrentUser = Depends(current_user)):
    with session() as db:
        return dict(db.execute("SELECT id, display_name, role, points FROM users WHERE id=?", (user.id,)).fetchone())


@router.get("/users")
def users(_: CurrentUser = Depends(require_admin)):
    with session() as db:
        return [dict(r) for r in db.execute("SELECT id, display_name, role, points FROM users ORDER BY id")]


@router.post("/users/{user_id}/points")
def adjust_points(user_id: str, body: AdjustBody, _: CurrentUser = Depends(require_admin)):
    if body.delta == 0:
        raise HTTPException(422, "调整数量不能为 0")
    with transaction() as db:
        row = db.execute("SELECT points FROM users WHERE id=?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(404, "用户不存在")
        balance = row["points"] + body.delta
        if balance < 0:
            raise HTTPException(409, "调整后余额不能为负数")
        db.execute("UPDATE users SET points=? WHERE id=?", (balance, user_id))
        db.execute(
            """INSERT INTO points_ledger(id, user_id, delta, balance_after, reason, note, created_at)
               VALUES(?,?,?,?, 'admin_adjust', ?, ?)""",
            (str(uuid.uuid4()), user_id, body.delta, balance, body.note, now()))
        return dict(db.execute("SELECT id, display_name, role, points FROM users WHERE id=?", (user_id,)).fetchone())


@router.get("/points/ledger")
def ledger(user: CurrentUser = Depends(current_user)):
    with session() as db:
        rows = db.execute(
            """SELECT l.id, l.delta, l.balance_after, l.reason, l.note, l.execution_id, e.workflow_name, l.created_at
               FROM points_ledger l LEFT JOIN executions e ON e.id=l.execution_id
               WHERE l.user_id=? ORDER BY l.created_at DESC, l.rowid DESC LIMIT 200""", (user.id,)).fetchall()
    return [dict(r) for r in rows]


@router.get("/overview")
def overview(_: CurrentUser = Depends(require_admin)):
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    with session() as db:
        counts = {r["status"]: r["n"] for r in db.execute(
            "SELECT status, COUNT(*) AS n FROM executions WHERE mode='live' AND created_at >= ? GROUP BY status",
            (today,))}
        consumed = db.execute(
            "SELECT COALESCE(-SUM(delta), 0) FROM points_ledger WHERE reason IN ('execution','refund') "
            "AND created_at >= ?", (today,)).fetchone()[0]
        attention = db.execute("SELECT COUNT(*) FROM executions WHERE status IN ('waiting_for_user','payment_unknown')"
                               ).fetchone()[0]
        popular = db.execute(
            """SELECT w.id, w.name, w.platform, w.status,
                      (SELECT MAX(version) FROM workflow_versions v WHERE v.workflow_id=w.id) AS latest_version,
                      COUNT(e.id) AS execution_count, MAX(e.created_at) AS last_executed_at
               FROM workflows w LEFT JOIN executions e ON e.workflow_id=w.id AND e.mode='live'
               GROUP BY w.id ORDER BY execution_count DESC, w.updated_at DESC LIMIT 5""").fetchall()
        recent = db.execute(f"SELECT {SUMMARY_COLUMNS} FROM executions e JOIN users u ON u.id=e.user_id "
                            "ORDER BY e.created_at DESC LIMIT 8").fetchall()
        published = db.execute("SELECT COUNT(*) FROM workflows WHERE status='published'").fetchone()[0]
        user_count = db.execute("SELECT COUNT(*) FROM users WHERE role='user'").fetchone()[0]
    return {
        "published_count": published,
        "today": {
            "total": sum(counts.values()),
            "succeeded": counts.get("succeeded", 0),
            "active": sum(counts.get(s, 0) for s in ("queued", "running", "waiting_for_user")),
            "failed": counts.get("failed", 0) + counts.get("payment_unknown", 0),
            "attention": attention,
        },
        "points_consumed_today": consumed,
        "user_count": user_count,
        "popular_workflows": [dict(r) for r in popular],
        "recent_executions": [_summary(r) for r in recent],
    }


@router.get("/settings")
def settings(request: Request, _: CurrentUser = Depends(current_user)):
    ok, detail = request.app.state.executor.provider.available()
    return {
        "driver": "camoufox" if ok else "unavailable",
        "driver_detail": detail,
        "headless": config.HEADLESS,
        "concurrency": 1,
        "default_step_timeout_ms": config.DEFAULT_STEP_TIMEOUT_MS,
        "policies": {"simulate_blocks_payment": True, "stop_on_unknown": True, "secret_refs": True},
    }
