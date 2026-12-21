import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..browser.page import BrowserPage
from ..storage import crypto
from ..storage.db import session


class StepFailed(Exception):
    """步骤失败：执行以 failed 结束。"""

    def __init__(self, message: str, step_status: str = "failed"):
        super().__init__(message)
        self.step_status = step_status


class PaymentUnknown(Exception):
    """付款结果不明：执行以 payment_unknown 结束，绝不自动重试。"""


class ExecutionCancelled(Exception):
    pass


@dataclass
class Outcome:
    message: str | None = None
    status: str = "succeeded"      # 步骤状态
    goto: str | None = None        # 跳转到的步骤 id
    finish: bool = False           # 正常结束整个执行


@dataclass
class Control:
    """执行等待用户时的控制信号（继续 / 取消），以及调试时的跳转与断点。"""
    event: asyncio.Event = field(default_factory=asyncio.Event)
    cancelled: bool = False
    # 调试继续：{"step": 步骤 id 或 None（重试当前步）, "steps": 替换后的步骤列表或 None}
    jump: dict | None = None
    breakpoints: set[str] = field(default_factory=set)  # 在这些步骤执行前暂停；"*" 表示每一步


@dataclass
class ExecutionContext:
    execution_id: str
    user_id: str
    mode: str
    inputs: dict[str, Any]
    page: BrowserPage
    artifact_dir: Path
    control: Control
    payment_method_id: str | None = None
    account_key: str | None = None
    backup_payment_method_ids: list[str] = field(default_factory=list)
    card_switches: int = 0
    sensitive_targets: list[dict] = field(default_factory=list)
    payment_status: str = "none"
    last_screenshot: str | None = None
    debug: bool = False
    observe_ms: int = 0  # 观察模式：每步执行前停留的毫秒数
    hold_at_end: bool = False  # 流程走完后保持浏览器打开
    steps: list[dict] = field(default_factory=list)  # 当前执行的步骤（调试时可被替换）
    paused_step: str | None = None  # 调试暂停所在的步骤 id
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)  # 调试接口操作页面时互斥
    progress: Callable[[str, str | None], None] = lambda status, message: None
    _cache: dict[str, dict] = field(default_factory=dict)

    @property
    def simulate(self) -> bool:
        return self.mode == "simulate"

    def resolve_secret(self, ref: str) -> str:
        """按需解密 value_from 引用。返回值只用于填写页面，绝不写入日志。"""
        kind, _, attr = ref.partition(".")
        if kind == "account":
            data = self._account()
            if attr == "email":
                return data["email"]
            if not data.get("password_enc"):
                raise StepFailed("账号未保存登录密码")
            return crypto.decrypt(data["password_enc"])
        if kind == "payment_method":
            card = self._card()
            if attr == "exp":
                return f"{int(card['exp_month']):02d}/{int(card['exp_year']) % 100:02d}"
            if attr == "exp_month":
                return f"{int(card['exp_month']):02d}"
            if attr == "exp_year":
                return str(card["exp_year"])
            value = card.get(attr)
            if value in (None, ""):
                raise StepFailed(f"银行卡缺少字段 {attr}")
            return str(value)
        raise StepFailed(f"未知的安全变量引用 {ref}")

    def _account(self) -> dict:
        account_id = self.inputs.get("account_id")
        if "account" not in self._cache:
            with session() as db:
                row = db.execute("SELECT * FROM accounts WHERE id=? AND user_id=?",
                                 (account_id, self.user_id)).fetchone()
            if not row:
                raise StepFailed("执行所需的账号资料不存在")
            self._cache["account"] = dict(row)
        return self._cache["account"]

    def _card(self) -> dict:
        key = f"card:{self.payment_method_id}"
        if key not in self._cache:
            with session() as db:
                row = db.execute("SELECT * FROM payment_methods WHERE id=? AND user_id=? AND enabled=1",
                                 (self.payment_method_id, self.user_id)).fetchone()
            if not row:
                raise StepFailed("执行所需的银行卡不存在或已停用")
            card = dict(row)
            card.update(crypto.decrypt_json(card.pop("secret_enc")))
            card["holder"] = row["holder"]
            self._cache[key] = card
        return self._cache[key]

    def switch_card(self) -> bool:
        from .. import config

        if not self.backup_payment_method_ids or self.card_switches >= config.MAX_CARD_SWITCHES:
            return False
        self.payment_method_id = self.backup_payment_method_ids.pop(0)
        self.card_switches += 1
        return True
