import base64
import json
import sqlite3
import time

import pytest

from app import config
from app.browser.sessions import CHATGPT_SESSION_COOKIE, SessionError, parse_session

from .conftest import ADMIN, USER, key, publish, trigger, wait_done

JWE = "eyJhbGciOiJkaXIiLCJlbmMiOiJBMjU2R0NNIn0..iv-part.cipher-part.tag-part"


def jwt(claims: dict) -> str:
    def enc(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.signature"


ACCESS = jwt({"exp": int(time.time()) + 3600,
              "https://api.openai.com/auth": {"user_id": "user-abc"},
              "https://api.openai.com/profile": {"email": "Me@Example.com"}})


# ---------- 解析 ----------
def test_parse_auth_session_json_with_session_token():
    spec = parse_session("chatgpt", json.dumps({"user": {"id": "user-1", "email": "a@b.c"},
                                                "accessToken": ACCESS, "sessionToken": JWE}))
    assert spec.identity == "chatgpt:user-1"
    assert [c["name"] for c in spec.cookies] == [CHATGPT_SESSION_COOKIE]
    assert spec.cookies[0]["domain"] == ".chatgpt.com" and spec.cookies[0]["value"] == JWE
    assert spec.route_url is None and spec.verify_path == "/api/auth/session"


def test_parse_long_session_token_is_chunked_like_next_auth():
    token = "eyJ." + "x" * 5000 + ".a.b.c"
    spec = parse_session("chatgpt", token)
    assert [c["name"] for c in spec.cookies] == [f"{CHATGPT_SESSION_COOKIE}.0", f"{CHATGPT_SESSION_COOKIE}.1"]
    assert "".join(c["value"] for c in spec.cookies) == token


def test_parse_access_token_only_routes_auth_session():
    spec = parse_session("chatgpt", ACCESS)
    assert spec.identity == "chatgpt:user-abc"
    assert spec.cookies == []
    assert spec.route_url == "https://chatgpt.com/api/auth/session"
    assert spec.route_json["accessToken"] == ACCESS and spec.route_json["user"]["email"] == "Me@Example.com"
    # 同样可以直接传整段 JSON（没有 sessionToken）
    spec2 = parse_session("chatgpt", {"user": {"id": "user-abc"}, "accessToken": ACCESS, "expires": "x"})
    assert spec2.route_json["expires"] == "x" and spec2.identity == "chatgpt:user-abc"


def test_parse_cookie_header_and_exported_array():
    spec = parse_session("chatgpt", f"oai-did=1; {CHATGPT_SESSION_COOKIE}={JWE}")
    assert {c["name"] for c in spec.cookies} == {"oai-did", CHATGPT_SESSION_COOKIE}
    exported = [{"name": CHATGPT_SESSION_COOKIE, "value": JWE, "domain": ".chatgpt.com", "httpOnly": True,
                 "sameSite": "no_restriction", "expirationDate": 1900000000.5},
                {"name": "other", "value": "1", "domain": ".example.com"}]
    spec = parse_session("chatgpt", json.dumps(exported))
    assert [c["name"] for c in spec.cookies] == [CHATGPT_SESSION_COOKIE]
    assert spec.cookies[0]["sameSite"] == "None" and spec.cookies[0]["expires"] == 1900000000.5


@pytest.mark.parametrize("raw", ["", "not a token", "{bad json", {"user": {}}, [{"name": "x", "value": "1"}],
                                 jwt({"exp": 1})])
def test_parse_rejects_bad_sessions(raw):
    with pytest.raises(SessionError):
        parse_session("chatgpt", raw)


def test_verify_identity_requires_logged_in_response():
    spec = parse_session("chatgpt", JWE)
    assert spec.identity is None
    assert spec.identity_from_verify({}) is None
    assert spec.identity_from_verify({"accessToken": "t", "user": {"id": "u9"}}) == "chatgpt:u9"


# ---------- 执行 ----------
SUBMIT = {"role": "button", "name": "Subscribe"}


def session_definition():
    return {
        "inputs": ["session", "payment_method_id"],
        "session_type": "chatgpt",
        "steps": [
            {"id": "open", "type": "navigate", "name": "打开", "url": "https://chatgpt.com/"},
            {"id": "logged-in", "type": "assert", "name": "已登录",
             "condition": {"not": {"visible": {"role": "button", "name": "Log in"}}}},
            {"id": "addr", "type": "fill", "name": "地址（可选）", "target": {"label": "Address line 1"},
             "value_from": "payment_method.address_line1", "optional": True, "timeout_ms": 200},
            {"id": "card", "type": "fill", "name": "卡号", "target": {"label": "Card number"},
             "value_from": "payment_method.number"},
            {"id": "submit", "type": "payment_submit", "name": "提交付款", "target": SUBMIT,
             "success": {"any": [{"text": "Welcome to Plus"}, {"url_contains": "checkout_success"}]},
             "declined": {"text": "card was declined"}, "result_timeout_ms": 600},
        ],
    }


def add_card(client, headers=USER):
    card = client.post("/api/payment-methods", headers=headers, json={
        "label": "卡", "holder": "LIN", "number": "4242424242424242", "exp_month": 12, "exp_year": 2030,
        "cvv": "123", "postal_code": "10001"})
    return card.json()["id"]


def checkout(provider):
    page = provider.page
    page.visible |= {key({"label": "Card number"}), key(SUBMIT)}
    page.on_click[key(SUBMIT)] = lambda p: setattr(p, "url", "https://chatgpt.com/?checkout_success=true")
    return page


def test_definition_requires_session_type(client):
    wf = client.post("/api/workflows", headers=ADMIN, json={"name": "x", "platform": "chatgpt"}).json()
    definition = session_definition()
    del definition["session_type"]
    resp = client.post(f"/api/workflows/{wf['id']}/validate", headers=ADMIN, json={"definition": definition})
    assert resp.status_code == 200 and any("session_type" in e for e in resp.json()["errors"])


def test_session_is_injected_encrypted_and_cleared(client, provider):
    card_id = add_card(client)
    checkout(provider)
    _, version_id = publish(client, session_definition(), price=100)

    bad = trigger(client, version_id, {"session": "garbage", "payment_method_id": card_id})
    assert bad.status_code == 422 and "Session" in bad.json()["detail"]
    assert client.get("/api/me", headers=USER).json()["points"] == 2480

    raw = json.dumps({"user": {"id": "user-1"}, "accessToken": ACCESS, "sessionToken": JWE})
    started = trigger(client, version_id, {"session": raw, "payment_method_id": card_id})
    assert started.status_code == 200, started.text
    assert JWE not in started.text
    done = wait_done(client, started.json()["id"])
    assert done["status"] == "succeeded", done
    assert done["payment_status"] == "paid" and done["inputs"]["session"] is True
    assert [s["status"] for s in done["steps"] if s["step_id"] == "addr"] == ["skipped"]

    spec = provider.sessions[-1]
    assert spec.cookies[0]["value"] == JWE
    assert provider.opened[-1] == "session-chatgpt:user-1"
    db = sqlite3.connect(config.DB_PATH)
    assert db.execute("SELECT session_enc FROM executions WHERE id=?", (done["id"],)).fetchone()[0] is None
    assert db.execute("SELECT account_id FROM payment_attempts").fetchone()[0] == "chatgpt:user-1"

    # 换一个 Session 字符串（只有 accessToken），但平台识别出同一个账号：同周期再次付款被阻止
    provider.verified_identity = "chatgpt:user-1"
    again = wait_done(client, trigger(client, version_id, {"session": ACCESS, "payment_method_id": card_id}
                                      ).json()["id"])
    assert again["status"] == "failed" and "阻止重复付款" in again["error"]


def test_invalid_session_at_launch_refunds(client, provider):
    card_id = add_card(client)
    _, version_id = publish(client, session_definition(), price=100)
    provider.session_valid = False
    done = wait_done(client, trigger(client, version_id, {"session": JWE, "payment_method_id": card_id}
                                     ).json()["id"])
    assert done["status"] == "failed" and "Session 无效" in done["error"] and done["refunded"]
    assert client.get("/api/me", headers=USER).json()["points"] == 2480
    assert provider.page.clicks == []


def test_session_simulation(client, provider):
    card_id = add_card(client, headers=ADMIN)
    page = checkout(provider)
    wf = client.post("/api/workflows", headers=ADMIN, json={"name": "模拟", "platform": "chatgpt"}).json()
    client.put(f"/api/workflows/{wf['id']}", headers=ADMIN, json={
        "name": "模拟", "description": "", "platform": "chatgpt", "definition": session_definition(), "price": 1})
    missing = client.post(f"/api/workflows/{wf['id']}/simulate", headers=ADMIN,
                          json={"inputs": {"payment_method_id": card_id}})
    assert missing.status_code == 422
    sim = client.post(f"/api/workflows/{wf['id']}/simulate", headers=ADMIN,
                      json={"inputs": {"session": JWE, "payment_method_id": card_id}})
    done = wait_done(client, sim.json()["id"])
    assert done["status"] == "succeeded" and done["steps"][-1]["status"] == "blocked"
    assert SUBMIT not in page.clicks
