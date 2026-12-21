import json
import os
import time
import uuid
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

# 测试不依赖运行环境：Docker 里 EZ_AI_VAULT_KEY 可能是空字符串、EZ_AI_LOCAL_ONLY 被关闭
if not os.environ.get("EZ_AI_VAULT_KEY"):
    os.environ["EZ_AI_VAULT_KEY"] = Fernet.generate_key().decode()
os.environ["EZ_AI_LOCAL_ONLY"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.browser.page import ElementNotFound  # noqa: E402
from app.browser.sessions import SessionInvalid  # noqa: E402
from app.main import create_app  # noqa: E402

TERMINAL = {"succeeded", "failed", "payment_unknown", "cancelled"}


def key(target: dict) -> str:
    return json.dumps(target, sort_keys=True)


class FakePage:
    """可编排的假页面：visible 中的元素可见，texts 中的文字出现；on_click 定义点击后的页面变化。"""

    def __init__(self):
        self.url = "about:blank"
        self.visible: set[str] = set()
        self.texts: set[str] = set()
        self.on_click: dict[str, callable] = {}
        self.filled: dict[str, str] = {}
        self.clicks: list[dict] = []
        self.masks: list[list[dict]] = []

    async def goto(self, url, timeout_ms):
        self.url = url

    async def click(self, target, timeout_ms):
        if key(target) not in self.visible:
            raise ElementNotFound()
        self.clicks.append(target)
        action = self.on_click.get(key(target))
        if action:
            action(self)

    async def fill(self, target, value, timeout_ms):
        if key(target) not in self.visible:
            raise ElementNotFound()
        self.filled[key(target)] = value

    async def is_visible(self, target):
        return key(target) in self.visible

    async def has_text(self, text):
        return any(text.lower() in t.lower() for t in self.texts)

    async def screenshot(self, path, mask):
        self.masks.append(mask)
        Path(path).write_bytes(b"\x89PNG\r\n\x1a\n")  # noqa: ASYNC240


class FakeSession:
    def __init__(self, page, identity=None):
        self.page = page
        self.identity = identity
        self.closed = False

    async def close(self):
        self.closed = True


class FakeProvider:
    def __init__(self):
        self.page = FakePage()
        self.ok = True
        self.opened: list[str] = []
        self.sessions: list = []
        self.session_valid = True
        self.verified_identity: str | None = None  # 模拟平台校验接口返回的账号

    def available(self):
        return (self.ok, "测试浏览器" if self.ok else "未安装 camoufox")

    async def open(self, profile_key, session=None):
        self.opened.append(profile_key)
        self.sessions.append(session)
        if session is None:
            return FakeSession(self.page)
        if not self.session_valid:
            raise SessionInvalid("Session 无效或已过期，平台未识别为已登录")
        return FakeSession(self.page, self.verified_identity or session.identity)


@pytest.fixture
def provider():
    return FakeProvider()


@pytest.fixture
def client(tmp_path, monkeypatch, provider):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(config, "ARTIFACT_DIR", tmp_path / "artifacts")
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path / "profiles")
    with TestClient(create_app(provider), client=("127.0.0.1", 50000)) as c:
        yield c


ADMIN = {"X-User-Id": "admin"}
USER = {"X-User-Id": "demo-user"}


def wait_done(client, execution_id, statuses=TERMINAL, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/executions/{execution_id}", headers=ADMIN).json()
        if data["status"] in statuses:
            return data
        time.sleep(0.05)
    raise AssertionError(f"execution stuck in {data['status']}: {data}")


def make_vault(client, headers=USER, cards=1):
    account = client.post("/api/accounts", headers=headers, json={
        "platform": "chatgpt", "label": "主账号", "email": "me@example.com", "password": "s3cret-pw"}).json()
    numbers = ["4242424242424242", "4000056655665556", "5555555555554444"]
    card_ids = []
    for i in range(cards):
        card = client.post("/api/payment-methods", headers=headers, json={
            "label": f"卡{i}", "holder": "LIN", "number": numbers[i], "exp_month": 12, "exp_year": 2030,
            "cvv": "123", "postal_code": "10001"})
        assert card.status_code == 200, card.text
        card_ids.append(card.json()["id"])
    return account["id"], card_ids


def publish(client, definition, price=100, name="测试编排"):
    wf = client.post("/api/workflows", headers=ADMIN, json={"name": name, "platform": "other"}).json()
    saved = client.put(f"/api/workflows/{wf['id']}", headers=ADMIN, json={
        "name": name, "description": "", "platform": "other", "definition": definition, "price": price})
    assert saved.status_code == 200, saved.text
    version = client.post(f"/api/workflows/{wf['id']}/publish", headers=ADMIN)
    assert version.status_code == 200, version.text
    return wf["id"], version.json()["id"]


def trigger(client, version_id, inputs, headers=USER, idem=None):
    return client.post("/api/executions", headers={**headers, "Idempotency-Key": idem or str(uuid.uuid4())},
                       json={"workflow_version_id": version_id, "inputs": inputs})
