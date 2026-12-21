import time

from app.execution import debug

from .conftest import ADMIN, key, wait_done

OPEN = {"id": "open", "type": "navigate", "name": "打开", "url": "https://shop.example.test/"}
BUY = {"role": "button", "name": "Buy"}
BUY_NEW = {"role": "button", "name": "Buy now"}
DONE = {"text": "Thanks"}


def definition(target=BUY):
    return {"inputs": [], "steps": [
        OPEN,
        {"id": "buy", "type": "click", "name": "购买", "target": target},
        {"id": "done", "type": "wait_for", "name": "等待完成", "condition": DONE, "timeout_ms": 500},
    ]}


def simulate(client, definition, **body):
    wf = client.post("/api/workflows", headers=ADMIN, json={"name": "调试", "platform": "other"}).json()
    saved = client.put(f"/api/workflows/{wf['id']}", headers=ADMIN, json={
        "name": "调试", "description": "", "platform": "other", "definition": definition, "price": 0})
    assert saved.status_code == 200, saved.text
    sim = client.post(f"/api/workflows/{wf['id']}/simulate", headers=ADMIN, json={"inputs": {}, **body})
    assert sim.status_code == 200, sim.text
    return sim.json()["id"]


def url(execution_id, action):
    return f"/api/executions/{execution_id}/debug/{action}"


def test_debug_pauses_on_failure_and_retries_after_page_changes(client, provider):
    page = provider.page
    page.on_click[key(BUY)] = lambda p: p.texts.add("Thanks")
    execution_id = simulate(client, definition(), debug=True)
    paused = wait_done(client, execution_id, {"waiting_for_user"})
    assert "调试暂停" in paused["message"] and paused["debug"] is True

    state = client.get(url(execution_id, "state"), headers=ADMIN).json()
    assert state["live"] and state["paused_step"] == "buy"

    probe = client.post(url(execution_id, "probe"), headers=ADMIN, json={"target": BUY}).json()
    assert probe["result"] is False
    report = client.get(url(execution_id, "report"), headers=ADMIN).text
    assert "| 2 | buy | click | failed |" in report and "./debug.sh" in report

    page.visible.add(key(BUY))  # 例如在浏览器画面里手动处理了弹窗
    assert client.post(url(execution_id, "probe"), headers=ADMIN, json={"target": BUY}).json()["result"] is True
    assert client.post(url(execution_id, "continue"), headers=ADMIN, json={}).status_code == 200
    done = wait_done(client, execution_id)
    assert done["status"] == "succeeded", done
    assert [s["status"] for s in done["steps"] if s["step_id"] == "buy"] == ["failed", "succeeded"]
    assert (debug.debug_dir(execution_id) / "report.md").is_file()


def test_continue_with_fixed_definition_and_exec_single_step(client, provider):
    page = provider.page
    page.visible.add(key(BUY_NEW))
    page.on_click[key(BUY_NEW)] = lambda p: p.texts.add("Thanks")
    execution_id = simulate(client, definition(), debug=True)
    wait_done(client, execution_id, {"waiting_for_user"})

    # 单步试运行：不允许付款步骤；导航步骤可执行
    bad = client.post(url(execution_id, "exec"), headers=ADMIN, json={"step": {"type": "payment_submit"}})
    assert bad.status_code == 422
    tried = client.post(url(execution_id, "exec"), headers=ADMIN, json={
        "step": {"type": "wait_for", "condition": {"visible": BUY_NEW}, "timeout_ms": 200}}).json()
    assert tried["ok"] is True

    fixed = definition(BUY_NEW)
    r = client.post(url(execution_id, "continue"), headers=ADMIN, json={"definition": fixed, "from_step": "buy"})
    assert r.status_code == 200, r.text
    done = wait_done(client, execution_id)
    assert done["status"] == "succeeded", done
    used = client.get(url(execution_id, "definition"), headers=ADMIN).json()
    assert used["steps"][1]["target"] == BUY_NEW
    # 把调试中修好的定义保存为编排草稿
    saved = client.post(url(execution_id, "save-draft"), headers=ADMIN).json()
    draft = client.get(f"/api/workflows/{saved['workflow_id']}", headers=ADMIN).json()["definition"]
    assert draft["steps"][1]["target"] == BUY_NEW


def test_breakpoint_and_stop(client, provider):
    execution_id = simulate(client, definition(), debug=True, breakpoints=["buy"])
    paused = wait_done(client, execution_id, {"waiting_for_user"})
    assert "断点" in paused["message"]
    assert [s["step_id"] for s in paused["steps"]] == ["open"]
    assert client.post(f"/api/executions/{execution_id}/cancel", headers=ADMIN).status_code == 200
    assert wait_done(client, execution_id)["status"] == "cancelled"


def test_without_debug_failure_finishes_and_live_ops_are_refused(client, provider):
    execution_id = simulate(client, definition())
    done = wait_done(client, execution_id)
    assert done["status"] == "failed"
    r = client.post(url(execution_id, "probe"), headers=ADMIN, json={"target": BUY})
    assert r.status_code == 409
    evidence = client.get(url(execution_id, "evidence"), headers=ADMIN).json()
    failed = [e for e in evidence if e["status"] == "failed"]
    assert failed and failed[0]["checks"]["target"]["result"] is False
    assert client.get(url(execution_id, "report"), headers={"X-User-Id": "demo-user"}).status_code == 403


def test_redaction():
    aria = "\n".join([
        '- textbox "Card number" [ref=e4]: "4242 4242 4242 4242"',
        '- textbox "Card" [ref=f1e3]:',
        '  - /placeholder: 1234 1234 1234 1234',
        '  - text: "4111"',
        '- button "Pay" [ref=e5]',
        '- text: Signed in as someone@example.com',
        '- combobox "Country": United States',
    ])
    out = debug.redact_aria(aria)
    assert "4242" not in out and '"4111"' not in out and "someone@example.com" not in out
    assert "«已填写 19 字符»" in out and "«已填写 4 字符»" in out
    assert "/placeholder: 1234 1234 1234 1234" in out  # 占位符示例数字保留，定位要用
    assert debug.redact_text("card 4000 0566 5566 5556 ok") == "card «数字已隐藏» ok"
    assert 'button "Pay"' in out and "United States" in out


def test_hold_at_end_and_rerun_from_step(client, provider):
    page = provider.page
    page.visible.add(key(BUY))
    page.on_click[key(BUY)] = lambda p: p.texts.add("Thanks")
    highlighted = []
    page.highlight = lambda target: _record(highlighted, target)
    execution_id = simulate(client, definition(), debug=True, hold_at_end=True, observe_ms=10)
    held = wait_done(client, execution_id, {"waiting_for_user"})
    assert held["message"].startswith("流程走完")
    assert BUY in highlighted  # 观察模式高亮了要点击的元素
    assert client.get(url(execution_id, "state"), headers=ADMIN).json()["live"] is True

    # 从第 2 步重新执行，走完后再次保持
    assert client.post(url(execution_id, "continue"), headers=ADMIN, json={"from_step": "buy"}).status_code == 200
    deadline = time.time() + 5
    while True:  # 继续后状态会先回到 running，等第二轮走完再次保持
        again = wait_done(client, execution_id, {"waiting_for_user"})
        if [s["step_id"] for s in again["steps"]].count("buy") == 2 or time.time() > deadline:
            break
        time.sleep(0.05)
    assert [s["step_id"] for s in again["steps"]].count("buy") == 2
    # 不指定步骤继续 = 结束
    assert client.post(url(execution_id, "continue"), headers=ADMIN, json={}).status_code == 200
    assert wait_done(client, execution_id)["status"] == "succeeded"


async def _record(store, target):
    store.append(target)
