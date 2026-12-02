"""支付资料：账号与银行卡。敏感字段加密保存，响应中永不返回明文。"""
import re
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..storage import crypto
from ..storage.db import now, session, transaction
from .deps import CurrentUser, current_user

router = APIRouter(prefix="/api", tags=["vault"])


class AccountBody(BaseModel):
    platform: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=3, max_length=200)
    password: str | None = Field(default=None, max_length=500)


class CardBody(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    holder: str = Field(min_length=1, max_length=120)
    number: str | None = None
    exp_month: int = Field(ge=1, le=12)
    exp_year: int = Field(ge=2000, le=2100)
    cvv: str | None = None
    postal_code: str | None = Field(default=None, max_length=20)
    country: str | None = Field(default=None, max_length=60)
    address_line1: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    enabled: bool = True


ACCOUNT_COLUMNS = "id, platform, label, email, password_enc IS NOT NULL AS has_password, created_at"
CARD_COLUMNS = "id, label, holder, last4, exp_month, exp_year, enabled, created_at"


def _account(row) -> dict:
    data = dict(row)
    data["has_password"] = bool(data["has_password"])
    return data


def _card(row) -> dict:
    data = dict(row)
    data["enabled"] = bool(data["enabled"])
    return data


def _luhn(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def _clean_number(number: str) -> str:
    digits = re.sub(r"[\s-]", "", number)
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or not _luhn(digits):
        raise HTTPException(422, "卡号无效")
    return digits


def _clean_cvv(cvv: str) -> str:
    if not re.fullmatch(r"\d{3,4}", cvv.strip()):
        raise HTTPException(422, "CVV 需为 3–4 位数字")
    return cvv.strip()


def _check_expiry(body: CardBody) -> None:
    today = date.today()
    if (body.exp_year, body.exp_month) < (today.year, today.month):
        raise HTTPException(422, "银行卡已过期")


# ---------- 账号 ----------
@router.get("/accounts")
def list_accounts(user: CurrentUser = Depends(current_user)):
    with session() as db:
        rows = db.execute(f"SELECT {ACCOUNT_COLUMNS} FROM accounts WHERE user_id=? ORDER BY created_at",
                          (user.id,)).fetchall()
    return [_account(r) for r in rows]


@router.post("/accounts")
def create_account(body: AccountBody, user: CurrentUser = Depends(current_user)):
    account_id = str(uuid.uuid4())
    password = crypto.encrypt(body.password) if body.password else None
    with transaction() as db:
        db.execute("""INSERT INTO accounts(id, user_id, platform, label, email, password_enc, created_at, updated_at)
                      VALUES(?,?,?,?,?,?,?,?)""",
                   (account_id, user.id, body.platform, body.label, body.email.strip(), password, now(), now()))
        return _account(db.execute(f"SELECT {ACCOUNT_COLUMNS} FROM accounts WHERE id=?", (account_id,)).fetchone())


@router.put("/accounts/{account_id}")
def update_account(account_id: str, body: AccountBody, user: CurrentUser = Depends(current_user)):
    with transaction() as db:
        result = db.execute("UPDATE accounts SET platform=?, label=?, email=?, updated_at=? WHERE id=? AND user_id=?",
                            (body.platform, body.label, body.email.strip(), now(), account_id, user.id))
        if not result.rowcount:
            raise HTTPException(404, "账号不存在")
        if body.password:
            db.execute("UPDATE accounts SET password_enc=? WHERE id=?", (crypto.encrypt(body.password), account_id))
        return _account(db.execute(f"SELECT {ACCOUNT_COLUMNS} FROM accounts WHERE id=?", (account_id,)).fetchone())


@router.delete("/accounts/{account_id}")
def delete_account(account_id: str, user: CurrentUser = Depends(current_user)):
    with transaction() as db:
        if not db.execute("DELETE FROM accounts WHERE id=? AND user_id=?", (account_id, user.id)).rowcount:
            raise HTTPException(404, "账号不存在")
    return {"ok": True}


# ---------- 银行卡 ----------
@router.get("/payment-methods")
def list_cards(user: CurrentUser = Depends(current_user)):
    with session() as db:
        rows = db.execute(f"SELECT {CARD_COLUMNS} FROM payment_methods WHERE user_id=? ORDER BY created_at",
                          (user.id,)).fetchall()
    return [_card(r) for r in rows]


@router.post("/payment-methods")
def create_card(body: CardBody, user: CurrentUser = Depends(current_user)):
    if not body.number or not body.cvv:
        raise HTTPException(422, "需要填写卡号和 CVV")
    _check_expiry(body)
    number, cvv = _clean_number(body.number), _clean_cvv(body.cvv)
    secret = {"number": number, "cvv": cvv, "postal_code": body.postal_code, "country": body.country,
              "address_line1": body.address_line1, "city": body.city}
    card_id = str(uuid.uuid4())
    with transaction() as db:
        db.execute(
            """INSERT INTO payment_methods(id, user_id, label, holder, last4, exp_month, exp_year, secret_enc, enabled,
               created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (card_id, user.id, body.label, body.holder, number[-4:], body.exp_month, body.exp_year,
             crypto.encrypt_json(secret), int(body.enabled), now(), now()))
        return _card(db.execute(f"SELECT {CARD_COLUMNS} FROM payment_methods WHERE id=?", (card_id,)).fetchone())


@router.put("/payment-methods/{card_id}")
def update_card(card_id: str, body: CardBody, user: CurrentUser = Depends(current_user)):
    with transaction() as db:
        row = db.execute("SELECT secret_enc, enabled FROM payment_methods WHERE id=? AND user_id=?",
                         (card_id, user.id)).fetchone()
        if not row:
            raise HTTPException(404, "银行卡不存在")
        _check_expiry(body)
        secret = crypto.decrypt_json(row["secret_enc"])
        if body.number:
            secret["number"] = _clean_number(body.number)
        if body.cvv:
            secret["cvv"] = _clean_cvv(body.cvv)
        # 只修改请求里显式传入的地址字段和启用状态，未传入的保持原值
        for field in ("postal_code", "country", "address_line1", "city"):
            if field in body.model_fields_set:
                secret[field] = getattr(body, field)
        enabled = int(body.enabled) if "enabled" in body.model_fields_set else row["enabled"]
        db.execute(
            """UPDATE payment_methods SET label=?, holder=?, last4=?, exp_month=?, exp_year=?, secret_enc=?, enabled=?,
               updated_at=? WHERE id=?""",
            (body.label, body.holder, secret["number"][-4:], body.exp_month, body.exp_year,
             crypto.encrypt_json(secret), enabled, now(), card_id))
        return _card(db.execute(f"SELECT {CARD_COLUMNS} FROM payment_methods WHERE id=?", (card_id,)).fetchone())


@router.delete("/payment-methods/{card_id}")
def delete_card(card_id: str, user: CurrentUser = Depends(current_user)):
    with transaction() as db:
        if not db.execute("DELETE FROM payment_methods WHERE id=? AND user_id=?", (card_id, user.id)).rowcount:
            raise HTTPException(404, "银行卡不存在")
    return {"ok": True}
