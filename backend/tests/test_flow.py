import json
import sqlite3

from app import config
from app.execution.runner import recover

from .conftest import ADMIN, USER, key, make_vault, publish, trigger, wait_done

CARD = {"label": "Card number"}
SUBMIT = {"role": "button", "name": "Subscribe"}
REMOVE = {"role": "button", "name": "Remove"}
RETRY = {"role": "button", "name": "Retry"}


def pay_definition(**submit_extra):
    return {
        "inputs": ["account_id", "payment_method_id"],
        "steps": [
            {"id": "open", "type": "navigate", "name": "打开", "url": "https://pay.example.test/"},
            {"id": "retry", "type": "click", "name": "重新进入结账", "target": RETRY},
            {"id": "email", "type": "fill", "name": "邮箱", "target": {"label": "Email"}, "value_from": "account.email"},
            {"id": "card", "type": "fill", "name": "卡号", "target": CARD, "value_from": "payment_method.number"},
            {"id": "submit", "type": "payment_submit", "name": "提交付款", "target": SUBMIT,
             "success": {"text": "Payment successful"}, "declined": {"text": "card was declined"},
             "result_timeout_ms": 600, **submit_extra},
            {"id": "unbind", "type": "payment_method_remove", "name": "解绑", "target": REMOVE,
             "verify_removed": {"text": "Card removed"}, "timeout_ms": 500},
        ],
    }


def checkout_page(provider, on_submit):
    page = provider.page
    page.visible |= {key(RETRY), key({"label": "Email"}), key(CARD), key(SUBMIT), key(REMOVE)}
    page.on_click[key(SUBMIT)] = on_submit
    page.on_click[key(REMOVE)] = lambda p: p.texts.add("Card removed")
    return page


def balance(client):
    return client.get("/api/me", headers=USER).json()["points"]


def test_successful_payment_charges_once_and_unbinds(client, provider):
    account_id, (card_id,) = make_vault(client)
    page = checkout_page(provider, lambda p: p.texts.add("Payment successful"))
    _, version_id = publish(client, pay_definition(), price=120)

    first = trigger(client, version_id, {"account_id": account_id, "payment_method_id": card_id}, idem="k1")
    again = trigger(client, version_id, {"account_id": account_id, "payment_method_id": card_id}, idem="k1")
    assert first.status_code == 200 and again.json()["id"] == first.json()["id"]
    assert balance(client) == 2480 - 120

    done = wait_done(client, first.json()["id"])
    assert done["status"] == "succeeded", done
    assert done["payment_status"] == "paid" and done["unbind_status"] == "removed"
    assert page.filled[key(CARD)] == "4242424242424242"
    assert page.clicks.count(SUBMIT) == 1
    # 截图遮罩了填写过安全变量的输入框
    assert all(CARD in m for m in page.masks if m)
    # 执行记录里没有明文
    raw = sqlite3.connect(config.DB_PATH).execute("SELECT group_concat(message) FROM execution_steps").fetchone()[0]
    assert "4242424242424242" not in raw and "me@example.com" not in raw
    ledger = client.get("/api/points/ledger", headers=USER).json()
    assert [entry["delta"] for entry in ledger] == [-120]

    # 同一账号同一周期再次付款被阻止，不会再次点击提交
    third = wait_done(client, trigger(client, version_id, {"account_id": account_id,
                                                           "payment_method_id": card_id}).json()["id"])
    assert third["status"] == "failed" and "阻止重复付款" in third["error"]
    assert page.clicks.count(SUBMIT) == 1


def test_unknown_result_stops_without_retry(client, provider):
    account_id, (card_id,) = make_vault(client)
    page = checkout_page(provider, lambda p: None)  # 点击后没有任何结果页
    _, version_id = publish(client, pay_definition(on_declined="retry"))
    done = wait_done(client, trigger(client, version_id, {"account_id": account_id, "payment_method_id": card_id}
                                     ).json()["id"])
    assert done["status"] == "payment_unknown" and done["payment_status"] == "unknown"
    assert page.clicks.count(SUBMIT) == 1
    assert done["steps"][-1]["status"] == "unknown"
    assert not done["refunded"]


def test_explicit_decline_switches_to_backup_card(client, provider):
    account_id, cards = make_vault(client, cards=2)

    def submit(p):
        if p.filled[key(CARD)] == "4242424242424242":
            p.texts.add("Your card was declined")
        else:
            p.texts.discard("Your card was declined")
            p.texts.add("Payment successful")

    page = checkout_page(provider, submit)
    _, version_id = publish(client, pay_definition(on_declined="retry"))
    done = wait_done(client, trigger(client, version_id, {
        "account_id": account_id, "payment_method_id": cards[0], "backup_payment_method_ids": [cards[1]]}
    ).json()["id"])
    assert done["status"] == "succeeded", done
    assert page.clicks.count(SUBMIT) == 2
    assert [s["status"] for s in done["steps"] if s["type"] == "payment_submit"] == ["declined", "succeeded"]


def test_decline_without_backup_fails(client, provider):
    account_id, (card_id,) = make_vault(client)
    checkout_page(provider, lambda p: p.texts.add("card was declined"))
    _, version_id = publish(client, pay_definition(on_declined="retry"))
    done = wait_done(client, trigger(client, version_id, {"account_id": account_id, "payment_method_id": card_id}
                                     ).json()["id"])
    assert done["status"] == "failed" and done["payment_status"] == "declined"
    assert done["unbind_status"] == "none"


def test_simulation_refuses_payment_submit(client, provider):
    account_id, (card_id,) = make_vault(client, headers=ADMIN)
    page = checkout_page(provider, lambda p: p.texts.add("Payment successful"))
    wf = client.post("/api/workflows", headers=ADMIN, json={"name": "模拟", "platform": "other"}).json()
    client.put(f"/api/workflows/{wf['id']}", headers=ADMIN, json={
        "name": "模拟", "description": "", "platform": "other", "definition": pay_definition(), "price": 50})
    sim = client.post(f"/api/workflows/{wf['id']}/simulate", headers=ADMIN,
                      json={"inputs": {"account_id": account_id, "payment_method_id": card_id}})
    assert sim.status_code == 200, sim.text
    done = wait_done(client, sim.json()["id"])
    assert done["status"] == "succeeded" and done["mode"] == "simulate"
    assert done["steps"][-1]["type"] == "payment_submit" and done["steps"][-1]["status"] == "blocked"
    assert SUBMIT not in page.clicks


def test_human_checkpoint_resume_and_cancel(client, provider):
    definition = {"inputs": [], "steps": [
        {"id": "human", "type": "human_checkpoint", "name": "验证", "message": "请完成验证码"},
        {"id": "open", "type": "navigate", "name": "打开", "url": "https://example.test/"},
    ]}
    _, version_id = publish(client, definition, price=10)
    first = trigger(client, version_id, {}).json()
    waiting = wait_done(client, first["id"], {"waiting_for_user"})
    assert waiting["steps"][0]["status"] == "waiting"
    assert client.post(f"/api/executions/{first['id']}/resume", headers=USER).status_code == 200
    assert wait_done(client, first["id"])["status"] == "succeeded"

    second = trigger(client, version_id, {}).json()
    wait_done(client, second["id"], {"waiting_for_user"})
    assert client.post(f"/api/executions/{second['id']}/cancel", headers=USER).status_code == 200
    cancelled = wait_done(client, second["id"])
    assert cancelled["status"] == "cancelled" and not cancelled["refunded"]  # 浏览器已启动，不退积分


def test_browser_unavailable_refunds(client, provider):
    provider.ok = False
    _, version_id = publish(client, {"inputs": [], "steps": [
        {"id": "open", "type": "navigate", "url": "https://example.test/"}]}, price=30)
    done = wait_done(client, trigger(client, version_id, {}).json()["id"])
    assert done["status"] == "failed" and done["refunded"]
    assert balance(client) == 2480


def test_insufficient_points_and_ownership(client, provider):
    _, version_id = publish(client, {"inputs": [], "steps": [
        {"id": "open", "type": "navigate", "url": "https://example.test/"}]}, price=999999)
    assert trigger(client, version_id, {}).status_code == 409
    _, pay_version = publish(client, pay_definition(), name="付款")
    admin_account, (admin_card,) = make_vault(client, headers=ADMIN)
    resp = trigger(client, pay_version, {"account_id": admin_account, "payment_method_id": admin_card})
    assert resp.status_code == 422  # 不能使用别人的资料
    assert balance(client) == 2480


def test_publish_validation_and_permissions(client):
    wf = client.post("/api/workflows", headers=ADMIN, json={"name": "坏流程", "platform": "other"}).json()
    bad = {"inputs": ["payment_method_id"], "steps": [
        {"id": "a", "type": "payment_method_remove", "target": REMOVE, "verify_removed": {"text": "x"}},
        {"id": "a", "type": "fill", "target": CARD, "value_from": "account.password"},
    ]}
    client.put(f"/api/workflows/{wf['id']}", headers=ADMIN, json={
        "name": "坏流程", "description": "", "platform": "other", "definition": bad, "price": 1})
    resp = client.post(f"/api/workflows/{wf['id']}/publish", headers=ADMIN)
    assert resp.status_code == 422
    errors = resp.json()["detail"]["errors"]
    assert any("重复" in e for e in errors) and any("account_id" in e for e in errors)
    assert any("付款提交" in e for e in errors)
    assert client.get("/api/workflows", headers=USER).status_code == 403
    # 预置的三个平台模板以草稿形式存在
    assert len(client.get("/api/workflows", headers=ADMIN).json()) >= 3


def test_versions_are_immutable_and_pinned(client, provider):
    definition = {"inputs": [], "steps": [{"id": "open", "type": "navigate", "url": "https://v1.test/"}]}
    workflow_id, v1 = publish(client, definition, price=5)
    definition["steps"][0]["url"] = "https://v2.test/"
    client.put(f"/api/workflows/{workflow_id}", headers=ADMIN, json={
        "name": "测试编排", "description": "", "platform": "other", "definition": definition, "price": 7})
    detail = client.get(f"/api/workflows/{workflow_id}", headers=ADMIN).json()
    assert detail["has_unpublished_changes"] and detail["latest_price"] == 5
    catalog = client.get("/api/catalog", headers=USER).json()
    assert [c["version"] for c in catalog if c["workflow_id"] == workflow_id] == [1]
    done = wait_done(client, trigger(client, v1, {}).json()["id"])
    assert done["status"] == "succeeded" and provider.page.url == "https://v1.test/"


def test_cancel_queued_refunds(client):
    _, version_id = publish(client, {"inputs": [], "steps": [
        {"id": "open", "type": "navigate", "url": "https://example.test/"}]}, price=40)
    # 直接写入一条排队中的执行（不提交给执行器），模拟排队状态
    from app.trigger.service import trigger_execution
    execution_id = trigger_execution("demo-user", version_id, {}, "queued-only")
    assert balance(client) == 2440
    resp = client.post(f"/api/executions/{execution_id}/cancel", headers=USER)
    assert resp.status_code == 200 and resp.json()["status"] == "cancelled" and resp.json()["refunded"]
    assert balance(client) == 2480


def test_recover_marks_submitting_as_unknown(client):
    _, version_id = publish(client, {"inputs": [], "steps": [
        {"id": "open", "type": "navigate", "url": "https://example.test/"}]}, price=0)
    from app.trigger.service import trigger_execution
    execution_id = trigger_execution("demo-user", version_id, {}, "crash")
    db = sqlite3.connect(config.DB_PATH)
    db.execute("UPDATE executions SET status='running', payment_status='submitting', browser_started=1 WHERE id=?",
               (execution_id,))
    db.execute("INSERT INTO payment_attempts(execution_id, account_id, period, status, created_at, updated_at) "
               "VALUES(?, 'acc', '2026-12', 'submitting', 'x', 'x')", (execution_id,))
    db.commit()
    recover()
    row = db.execute("SELECT status, payment_status FROM executions WHERE id=?", (execution_id,)).fetchone()
    assert row == ("payment_unknown", "unknown")
    assert db.execute("SELECT status FROM payment_attempts").fetchone()[0] == "unknown"


def test_vault_never_returns_secrets(client):
    make_vault(client)
    body = json.dumps(client.get("/api/payment-methods", headers=USER).json()) + \
        json.dumps(client.get("/api/accounts", headers=USER).json())
    assert "4242424242424242" not in body and "s3cret-pw" not in body and "4242" in body
    bad = client.post("/api/payment-methods", headers=USER, json={
        "label": "x", "holder": "x", "number": "4242424242424241", "exp_month": 1, "exp_year": 2030, "cvv": "1"})
    assert bad.status_code == 422


def test_card_update_keeps_unsent_fields(client):
    _, (card_id,) = make_vault(client)
    client.put(f"/api/payment-methods/{card_id}", headers=USER, json={
        "label": "改名", "holder": "LIN", "exp_month": 11, "exp_year": 2031, "enabled": False})
    resp = client.put(f"/api/payment-methods/{card_id}", headers=USER, json={
        "label": "再改", "holder": "LIN", "exp_month": 11, "exp_year": 2031})
    card = resp.json()
    assert card["last4"] == "4242" and card["enabled"] is False
    from app.storage import crypto
    enc = sqlite3.connect(config.DB_PATH).execute("SELECT secret_enc FROM payment_methods").fetchone()[0]
    assert crypto.decrypt_json(enc)["postal_code"] == "10001"


def test_only_local_requests_are_served(tmp_path, monkeypatch, provider):
    from fastapi.testclient import TestClient

    from app import config
    from app.main import create_app

    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(config, "ARTIFACT_DIR", tmp_path / "artifacts")
    monkeypatch.setattr(config, "PROFILE_DIR", tmp_path / "profiles")
    app = create_app(provider)
    for host in ("192.168.1.20", "10.0.0.5", "testclient"):
        with TestClient(app, client=(host, 50000)) as remote:
            response = remote.get("/api/health")
            assert response.status_code == 403
            assert response.json()["detail"] == "只允许本机访问"
    for host in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
        with TestClient(app, client=(host, 50000)) as local:
            assert local.get("/api/health").status_code == 200
