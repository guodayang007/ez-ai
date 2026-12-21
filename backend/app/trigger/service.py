"""用户触发：校验输入、检查并扣除积分、创建执行记录（同一事务）。"""
import json
import secrets
import sqlite3
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException

from .. import config
from ..browser.sessions import SessionError, parse_session
from ..storage import crypto
from ..storage.db import now, transaction


def _code() -> str:
    return "EX-" + datetime.now(UTC).strftime("%Y%m%d-%H%M") + "-" + secrets.token_hex(2).upper()


def encrypt_session(definition: dict, inputs: dict) -> str | None:
    """校验并加密传入的 Session；Session 原文不进入 inputs，也不会出现在接口返回里。"""
    if "session" not in definition.get("inputs", []):
        return None
    raw = inputs.get("session")
    try:
        parse_session(definition.get("session_type", ""), raw)
    except SessionError as exc:
        raise HTTPException(422, f"Session 无效：{exc}") from exc
    return crypto.encrypt(raw if isinstance(raw, str) else json.dumps(raw))


def check_inputs(db: sqlite3.Connection, user_id: str, required: list[str], inputs: dict) -> dict:
    """只保留资料 ID，并确认资料属于当前用户。"""
    clean: dict = {}
    if "session" in required:
        clean["session"] = True  # 只记录“提供了 Session”，原文加密存放在 executions.session_enc
    if "account_id" in required:
        account_id = inputs.get("account_id")
        if not account_id or not db.execute("SELECT 1 FROM accounts WHERE id=? AND user_id=?",
                                            (account_id, user_id)).fetchone():
            raise HTTPException(422, "请选择有效的账号")
        clean["account_id"] = account_id
    if "payment_method_id" in required:
        ids = [inputs.get("payment_method_id")] + list(inputs.get("backup_payment_method_ids") or [])
        if len(ids) - 1 > config.MAX_CARD_SWITCHES:
            raise HTTPException(422, f"备用卡最多 {config.MAX_CARD_SWITCHES} 张")
        if not ids[0] or len(set(ids)) != len(ids):
            raise HTTPException(422, "请选择有效的银行卡，备用卡不能重复")
        for card_id in ids:
            if not db.execute("SELECT 1 FROM payment_methods WHERE id=? AND user_id=? AND enabled=1",
                              (card_id, user_id)).fetchone():
                raise HTTPException(422, "银行卡不存在或已停用")
        clean["payment_method_id"] = ids[0]
        clean["backup_payment_method_ids"] = ids[1:]
    return clean


def trigger_execution(user_id: str, version_id: str, inputs: dict, request_key: str) -> str:
    """返回执行 ID。同一请求键重复调用返回已有执行，不重复扣分。"""
    with transaction() as db:
        existing = db.execute("SELECT id FROM executions WHERE user_id=? AND request_key=?",
                              (user_id, request_key)).fetchone()
        if existing:
            return existing["id"]
        version = db.execute(
            """SELECT v.*, w.name, w.status AS workflow_status FROM workflow_versions v
               JOIN workflows w ON w.id=v.workflow_id WHERE v.id=?""", (version_id,)).fetchone()
        if not version or version["workflow_status"] != "published":
            raise HTTPException(404, "已发布编排不存在或已停用")
        latest = db.execute("SELECT MAX(version) FROM workflow_versions WHERE workflow_id=?",
                            (version["workflow_id"],)).fetchone()[0]
        if version["version"] != latest:
            raise HTTPException(409, "该编排已发布新版本，请刷新后重试")
        definition = json.loads(version["definition"])
        clean = check_inputs(db, user_id, definition.get("inputs", []), inputs)
        session_enc = encrypt_session(definition, inputs)
        user = db.execute("SELECT points FROM users WHERE id=?", (user_id,)).fetchone()
        if user["points"] < version["price"]:
            raise HTTPException(409, f"积分余额不足（需要 {version['price']}，当前 {user['points']}）")

        execution_id = str(uuid.uuid4())
        db.execute(
            """INSERT INTO executions(id, code, user_id, workflow_id, workflow_version_id, workflow_name, version,
               mode, request_key, definition, inputs, session_enc, status, points_charged, created_at)
               VALUES(?,?,?,?,?,?,?, 'live', ?,?,?,?, 'queued', ?, ?)""",
            (execution_id, _code(), user_id, version["workflow_id"], version["id"], version["name"],
             version["version"], request_key, version["definition"], json.dumps(clean), session_enc,
             version["price"], now()),
        )
        if version["price"]:
            balance = user["points"] - version["price"]
            db.execute("UPDATE users SET points=? WHERE id=?", (balance, user_id))
            db.execute(
                """INSERT INTO points_ledger(id, user_id, execution_id, delta, balance_after, reason, created_at)
                   VALUES(?,?,?,?,?, 'execution', ?)""",
                (str(uuid.uuid4()), user_id, execution_id, -version["price"], balance, now()),
            )
        return execution_id


def create_simulation(user_id: str, workflow_id: str, inputs: dict, debug: bool = False) -> str:
    with transaction() as db:
        workflow = db.execute("SELECT * FROM workflows WHERE id=?", (workflow_id,)).fetchone()
        if not workflow:
            raise HTTPException(404, "编排不存在")
        definition = json.loads(workflow["draft_definition"])
        clean = check_inputs(db, user_id, definition.get("inputs", []), inputs)
        session_enc = encrypt_session(definition, inputs)
        execution_id = str(uuid.uuid4())
        db.execute(
            """INSERT INTO executions(id, code, user_id, workflow_id, workflow_name, mode, definition, inputs,
               session_enc, debug, status, created_at) VALUES(?,?,?,?,?, 'simulate', ?,?,?,?, 'queued', ?)""",
            (execution_id, _code(), user_id, workflow_id, workflow["name"], workflow["draft_definition"],
             json.dumps(clean), session_enc, int(debug), now()),
        )
        return execution_id


def refund(db: sqlite3.Connection, execution_id: str, note: str) -> bool:
    """退回积分（调用方负责事务，且已确认浏览器尚未启动）。每次执行最多退一次。"""
    row = db.execute("SELECT user_id, points_charged, mode FROM executions WHERE id=?", (execution_id,)).fetchone()
    if not row or row["mode"] != "live" or not row["points_charged"]:
        return False
    if db.execute("SELECT 1 FROM points_ledger WHERE execution_id=? AND reason='refund'", (execution_id,)).fetchone():
        return False
    db.execute("UPDATE users SET points=points+? WHERE id=?", (row["points_charged"], row["user_id"]))
    balance = db.execute("SELECT points FROM users WHERE id=?", (row["user_id"],)).fetchone()["points"]
    db.execute(
        """INSERT INTO points_ledger(id, user_id, execution_id, delta, balance_after, reason, note, created_at)
           VALUES(?,?,?,?,?, 'refund', ?, ?)""",
        (str(uuid.uuid4()), row["user_id"], execution_id, row["points_charged"], balance, note, now()),
    )
    return True
