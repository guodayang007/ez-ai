"""真实 Camoufox 端到端测试：本地假结账页 + 完整付款编排。

默认跳过（需要已下载的 Camoufox，且会真的启动浏览器）。运行：

    EZ_AI_REAL_BROWSER=1 uv run pytest tests/test_real_browser.py -s
"""
import asyncio
import json
import os
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.browser.camoufox import FINGERPRINT_FILE, CamoufoxProvider
from app.main import create_app

from .conftest import ADMIN, USER, make_vault, publish, trigger, wait_done

pytestmark = pytest.mark.skipif(os.getenv("EZ_AI_REAL_BROWSER") != "1", reason="设置 EZ_AI_REAL_BROWSER=1 启用")

CARD_FRAME = """<!doctype html><html><body>
<label>Card number <input id="number" autocomplete="off"></label>
<label>CVC <input id="cvc" autocomplete="off"></label>
</body></html>"""

CHECKOUT = """<!doctype html><html><head><title>Checkout</title></head><body>
<h1>Upgrade your plan</h1>
<form id="pay" onsubmit="return false">
  <label>Email <input id="email" type="email"></label>
  <iframe id="card" src="/card" title="Secure card payment input frame" style="height:120px"></iframe>
  <button type="button" id="subscribe">Subscribe</button>
</form>
<p id="result" role="status"></p>
<div id="manage" hidden>
  <p>Visa ending 5556</p>
  <button type="button" id="remove">Remove card</button>
</div>
<script>
  console.error('checkout widget warning');
  const result = document.getElementById('result');
  document.getElementById('subscribe').onclick = () => {
    const number = document.getElementById('card').contentDocument.getElementById('number').value;
    result.textContent = 'Processing…';
    setTimeout(() => {
      if (number.startsWith('4242')) {
        result.textContent = 'Your card was declined.';
      } else {
        result.textContent = 'Payment successful';
        document.getElementById('pay').hidden = true;
        document.getElementById('manage').hidden = false;
      }
    }, 400);
  };
  document.getElementById('remove').onclick = () => {
    document.getElementById('manage').innerHTML = '<p>Card removed</p>';
  };
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = (CARD_FRAME if self.path.startswith("/card") else CHECKOUT).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


@pytest.fixture
def real_client(tmp_path, monkeypatch):
    provider = CamoufoxProvider()
    ok, detail = provider.available()
    if not ok:
        pytest.skip(detail)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(config, "ARTIFACT_DIR", tmp_path / "artifacts")
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path / "profiles")
    monkeypatch.setattr(config, "HEADLESS", os.getenv("EZ_AI_HEADLESS", "1") == "1")
    with TestClient(create_app(provider), client=("127.0.0.1", 50000)) as c:
        yield c


def definition(url: str) -> dict:
    frame = "iframe#card"
    return {
        "inputs": ["account_id", "payment_method_id"],
        "steps": [
            {"id": "open", "type": "navigate", "name": "打开结账页", "url": url},
            {"id": "ready", "type": "wait_for", "name": "等待表单", "condition": {"text": "Upgrade your plan"}},
            {"id": "email", "type": "fill", "name": "邮箱", "target": {"label": "Email"},
             "value_from": "account.email"},
            {"id": "card", "type": "fill", "name": "卡号", "target": {"label": "Card number", "frame": frame},
             "value_from": "payment_method.number"},
            {"id": "cvc", "type": "fill", "name": "CVC", "target": {"label": "CVC", "frame": frame},
             "value_from": "payment_method.cvv"},
            {"id": "submit", "type": "payment_submit", "name": "提交付款",
             "target": {"role": "button", "name": "Subscribe"},
             "success": {"text": "Payment successful"}, "declined": {"text": "card was declined"},
             "result_timeout_ms": 10000, "on_declined": "card"},
            {"id": "unbind", "type": "payment_method_remove", "name": "解绑",
             "target": {"role": "button", "name": "Remove card"}, "verify_removed": {"text": "Card removed"},
             "timeout_ms": 10000},
        ],
    }


def test_real_browser_decline_then_backup_card(real_client, site):
    client = real_client
    account_id, cards = make_vault(client, cards=2)
    _, version_id = publish(client, definition(site), price=100)
    started = trigger(client, version_id, {"account_id": account_id, "payment_method_id": cards[0],
                                           "backup_payment_method_ids": [cards[1]]}, idem=str(uuid.uuid4()))
    assert started.status_code == 200, started.text
    done = wait_done(client, started.json()["id"], timeout=120)

    assert done["status"] == "succeeded", json.dumps(done, ensure_ascii=False, indent=1)
    assert done["payment_status"] == "paid" and done["unbind_status"] == "removed"
    assert [s["status"] for s in done["steps"] if s["type"] == "payment_submit"] == ["declined", "succeeded"]

    shots = list((Path(config.ARTIFACT_DIR) / done["id"]).glob("*.png"))
    assert shots and all(p.read_bytes().startswith(b"\x89PNG") and p.stat().st_size > 1000 for p in shots)
    # 同一账号的浏览器配置固定一套指纹
    assert (Path(config.PROFILE_DIR) / account_id / FINGERPRINT_FILE).is_file()


def test_real_browser_simulation_stops_before_submit(real_client, site):
    client = real_client
    account_id, (card_id,) = make_vault(client, headers=ADMIN)
    wf = client.post("/api/workflows", headers=ADMIN, json={"name": "模拟", "platform": "other"}).json()
    client.put(f"/api/workflows/{wf['id']}", headers=ADMIN, json={
        "name": "模拟", "description": "", "platform": "other", "definition": definition(site), "price": 10})
    sim = client.post(f"/api/workflows/{wf['id']}/simulate", headers=ADMIN,
                      json={"inputs": {"account_id": account_id, "payment_method_id": card_id}})
    done = wait_done(client, sim.json()["id"], timeout=120)
    assert done["status"] == "succeeded", json.dumps(done, ensure_ascii=False, indent=1)
    assert done["steps"][-1]["type"] == "payment_submit" and done["steps"][-1]["status"] == "blocked"
    assert client.get("/api/me", headers=USER).status_code == 200


def test_real_browser_debug_pause_probe_and_fix(real_client, site):
    """调试模式：iframe 选择器写错 → 暂停并保留现场 → 证据能看出正确的 iframe → 试定位 → 改定义继续。"""
    client = real_client
    account_id, (card_id,) = make_vault(client, headers=ADMIN)
    broken = definition(site)
    broken["steps"][3]["target"] = {"label": "Card number", "frame": "iframe[title='Secure payment input frame']"}
    broken["steps"][3]["timeout_ms"] = 1500
    wf = client.post("/api/workflows", headers=ADMIN, json={"name": "调试", "platform": "other"}).json()
    client.put(f"/api/workflows/{wf['id']}", headers=ADMIN, json={
        "name": "调试", "description": "", "platform": "other", "definition": broken, "price": 10})
    sim = client.post(f"/api/workflows/{wf['id']}/simulate", headers=ADMIN, json={
        "inputs": {"account_id": account_id, "payment_method_id": card_id}, "debug": True})
    execution_id = sim.json()["id"]
    paused = wait_done(client, execution_id, {"waiting_for_user", "failed", "succeeded"}, timeout=120)
    assert paused["status"] == "waiting_for_user", json.dumps(paused, ensure_ascii=False, indent=1)

    base = f"/api/executions/{execution_id}/debug"
    failed = [e for e in client.get(f"{base}/evidence", headers=ADMIN).json() if e["status"] == "failed"][-1]
    assert failed["checks"]["target"]["probe"]["frames_matched"] == 0
    assert any(f.get("title") == "Secure card payment input frame" for f in failed["frames"])
    assert any("checkout widget warning" in e["text"] for e in failed["events"])
    aria = (Path(config.ARTIFACT_DIR) / execution_id / "debug" / failed["aria_file"]).read_text()
    assert 'textbox "Card number"' in aria and "me@example.com" not in aria and "«已填写" in aria
    report = client.get(f"{base}/report", headers=ADMIN).text
    assert "frames_matched" not in report and "匹配 iframe 0 个" in report

    # 点选 ARIA 快照里的卡号输入框 → 推荐的定位里第一个就是唯一可见的，且带上了正确的 frame
    ref = next(line.split("[ref=")[1].split("]")[0] for line in aria.splitlines() if 'textbox "Card number"' in line)
    picked = client.post(f"{base}/pick", headers=ADMIN, json={"ref": ref, "role": "textbox", "name": "Card number"}).json()
    best = picked["candidates"][0]
    assert best["probe"]["count"] == 1 and best["probe"]["visible"] == 1
    assert best["target"]["frame"] == 'iframe[title="Secure card payment input frame"]'

    fixed_target = {"label": "Card number", "frame": "iframe[title*='card payment' i]"}
    probe = client.post(f"{base}/probe", headers=ADMIN, json={"target": fixed_target}).json()
    assert probe["result"] is True and probe["probe"]["count"] == 1
    snap = client.post(f"{base}/snapshot", headers=ADMIN).json()
    assert "Upgrade your plan" in snap["aria"]

    fixed = definition(site)
    fixed["steps"][3]["target"] = fixed_target
    r = client.post(f"{base}/continue", headers=ADMIN, json={"definition": fixed})
    assert r.status_code == 200, r.text
    done = wait_done(client, execution_id, timeout=120)
    assert done["status"] == "succeeded", json.dumps(done, ensure_ascii=False, indent=1)
    assert done["steps"][-1]["status"] == "blocked"


# ---------- Session 注入（用路由模拟 chatgpt.com，不访问真实网站） ----------
FAKE_JWE = "eyJhbGciOiJkaXIiLCJlbmMiOiJBMjU2R0NNIn0..iv.cipher.tag"


async def _fake_chatgpt(route):
    from app.browser.sessions import CHATGPT_SESSION_COOKIE

    headers = await route.request.all_headers()
    logged_in = f"{CHATGPT_SESSION_COOKIE}={FAKE_JWE}" in headers.get("cookie", "")
    if route.request.url.endswith("/api/auth/session"):
        body = {"accessToken": "a.b.c", "user": {"id": "user-real"}} if logged_in else {}
        await route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
        return
    # 与真实站点一样由前端根据 /api/auth/session 渲染登录状态（accessToken 模式没有 cookie）
    html = "<!doctype html><title>ChatGPT</title><body><div id='auth'></div><p id='me'></p><script>" \
           "fetch('/api/auth/session').then(r=>r.json()).then(d=>{" \
           "document.getElementById('auth').innerHTML=d.accessToken?'<p>Welcome back</p>':'<button>Log in</button>';" \
           "document.getElementById('me').textContent=d.user ? 'user:' + d.user.id : 'anonymous'})</script></body>"
    await route.fulfill(status=200, content_type="text/html", body=html)


@pytest.mark.parametrize("raw, identity", [
    (FAKE_JWE, "chatgpt:user-real"),
    ('{"user": {"id": "user-tok"}, "accessToken": "eyJhbGciOiJub25lIn0.eyJleHAiOjk5OTk5OTk5OTl9.x"}',
     "chatgpt:user-tok"),
    ("eyJbad..iv.cipher.tag", None),
])
def test_real_browser_session_injection(tmp_path, monkeypatch, raw, identity):
    asyncio.run(_session_injection(tmp_path, monkeypatch, raw, identity))


async def _session_injection(tmp_path, monkeypatch, raw, identity):
    from app.browser import camoufox
    from app.browser.sessions import SessionInvalid, parse_session

    provider = CamoufoxProvider()
    ok, detail = provider.available()
    if not ok:
        pytest.skip(detail)
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path / "profiles")
    monkeypatch.setattr(config, "HEADLESS", os.getenv("EZ_AI_HEADLESS", "1") == "1")
    original = camoufox.CamoufoxSession._apply_session

    async def with_fake_site(self, raw_page, session):
        await self._context.route("https://chatgpt.com/**", _fake_chatgpt)
        await original(self, raw_page, session)

    monkeypatch.setattr(camoufox.CamoufoxSession, "_apply_session", with_fake_site)
    spec = parse_session("chatgpt", raw)
    if identity is None:
        with pytest.raises(SessionInvalid):
            await provider.open("s", spec)
        return
    browser = await provider.open("s", spec)
    try:
        assert browser.identity == identity
        await browser.page.goto("https://chatgpt.com/", 30000)
        from app.browser.page import wait_until
        assert await wait_until(browser.page, {"text": "Welcome back"}, 10000)
        assert not await browser.page.is_visible({"role": "button", "name": "Log in"})
        expected = identity.replace("chatgpt:", "user:")
        assert await wait_until(browser.page, {"text": expected}, 10000)
    finally:
        await browser.close()
