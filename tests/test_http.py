import logging

from fastapi.testclient import TestClient

from stack_kit import BridgeConfig, Stack, create_app

from .conftest import TOKEN, build_demo_stack


def test_health_is_public(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "stack": "demo", "version": "1.2.3"}


def test_manifest_requires_auth(client, auth):
    assert client.get("/bridge/manifest").status_code == 401
    assert client.get("/bridge/manifest", headers={"Authorization": "Bearer wrong"}).status_code == 401
    r = client.get("/bridge/manifest", headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert body["protocol"] == 1 and len(body["tools"]) == 5
    assert TOKEN not in r.text
    r = client.get("/bridge/manifest", headers={"X-Bridge-Token": TOKEN})
    assert r.status_code == 200


def test_auth_error_shape(client):
    r = client.post("/bridge/call/demo.echo", json={"args": {"text": "a"}})
    assert r.status_code == 401
    assert r.json() == {"ok": False, "error": {"code": "unauthorized", "message": "missing or invalid bridge token"}}
    assert r.headers["www-authenticate"] == "Bearer"


def test_all_protected_endpoints(client):
    for method, path in [("get", "/bridge/manifest"), ("post", "/bridge/call/demo.echo"),
                         ("get", "/bridge/events"), ("post", "/mcp")]:
        assert getattr(client, method)(path).status_code == 401, path


def test_call_ok_and_errors(client, auth):
    r = client.post("/bridge/call/demo.echo", json={"args": {"text": "hi", "times": 2}}, headers=auth)
    assert r.status_code == 200 and r.json() == {"ok": True, "result": {"text": "hihi"}}
    r = client.post("/bridge/call/demo.echo", json={"args": {}}, headers=auth)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_args"
    r = client.post("/bridge/call/nope.tool", json={}, headers=auth)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = client.post("/bridge/call/demo.fail", json={}, headers=auth)
    assert r.status_code == 400 and r.json()["error"] == {"code": "market_closed", "message": "market closed"}
    r = client.post("/bridge/call/demo.crash", json={}, headers=auth)
    assert r.status_code == 500 and "hunter2" not in r.text
    r = client.post("/bridge/call/demo.echo", content=b"not json", headers=auth)
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_request"
    r = client.post("/bridge/call/demo.echo", json={"args": [1]}, headers=auth)
    assert r.status_code == 400
    r = client.post("/bridge/call/demo.add", content=b"", headers=auth)
    assert r.json()["error"]["code"] == "invalid_args"  # empty body == {} -> missing 'a'


def test_http_confirm_flow(client, auth):
    r = client.post("/bridge/call/demo.buy", json={"args": {"symbol": "XAUUSD"}}, headers=auth)
    body = r.json()
    assert r.status_code == 200 and body["needs_confirmation"] and body["expires_in"] == 120
    cid = body["confirm_id"]
    r = client.post("/bridge/call/demo.buy", json={"args": {"symbol": "EURUSD"}, "confirm_id": cid}, headers=auth)
    assert r.status_code == 409 and r.json()["error"]["code"] == "confirm_mismatch"

    cid = client.post("/bridge/call/demo.buy", json={"args": {"symbol": "XAUUSD"}}, headers=auth).json()["confirm_id"]
    r = client.post("/bridge/call/demo.buy", json={"args": {"symbol": "XAUUSD"}, "confirm_id": cid}, headers=auth)
    assert r.json() == {"ok": True, "result": {"bought": "XAUUSD", "lot": 0.1}}
    r = client.post("/bridge/call/demo.buy", json={"args": {"symbol": "XAUUSD"}, "confirm_id": cid}, headers=auth)
    assert r.status_code == 409 and r.json()["error"]["code"] == "confirm_unknown"

    r = client.post("/bridge/call/demo.buy", json={"args": {"symbol": "XAUUSD"}, "confirmed": True}, headers=auth)
    assert r.json()["needs_confirmation"] is True  # trade tool: no one-step shortcut by default


def test_onestep_confirm_opt_in():
    stack = build_demo_stack()
    app = create_app(stack, config=BridgeConfig(token=TOKEN, allow_onestep_confirm=True), load_plugins=False)
    with TestClient(app) as c:
        r = c.post("/bridge/call/demo.buy", json={"args": {"symbol": "X"}, "confirmed": True},
                   headers={"Authorization": f"Bearer {TOKEN}"})
        assert r.json()["ok"] is True
    app2 = create_app(build_demo_stack(), config=BridgeConfig(token=TOKEN, allow_onestep_confirm=True,
                                                             require_confirm_roundtrip=True), load_plugins=False)
    with TestClient(app2) as c:
        r = c.post("/bridge/call/demo.buy", json={"args": {"symbol": "X"}, "confirmed": True},
                   headers={"Authorization": f"Bearer {TOKEN}"})
        assert r.json()["needs_confirmation"] is True  # roundtrip requirement still wins


def test_roundtrip_required_disables_shortcut():
    stack = build_demo_stack()
    app = create_app(stack, config=BridgeConfig(token=TOKEN, require_confirm_roundtrip=True), load_plugins=False)
    with TestClient(app) as c:
        r = c.post("/bridge/call/demo.buy", json={"args": {"symbol": "X"}, "confirmed": True},
                   headers={"Authorization": f"Bearer {TOKEN}"})
        assert r.json()["needs_confirmation"] is True


def test_roundtrip_env(monkeypatch):
    monkeypatch.setenv("BRIDGE_TOKEN", TOKEN)
    monkeypatch.setenv("BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP", "true")
    stack = build_demo_stack()
    with TestClient(create_app(stack, load_plugins=False)) as c:
        r = c.post("/bridge/call/demo.buy", json={"args": {"symbol": "X"}, "confirmed": True},
                   headers={"Authorization": f"Bearer {TOKEN}"})
        assert r.json()["needs_confirmation"] is True


def test_events_endpoint(client, auth, stack):
    stack.allow_onestep_confirm = True
    client.post("/bridge/call/demo.buy", json={"args": {"symbol": "A"}, "confirmed": True}, headers=auth)
    client.post("/bridge/call/demo.buy", json={"args": {"symbol": "B"}, "confirmed": True}, headers=auth)
    r = client.get("/bridge/events", headers=auth).json()
    assert [e["data"]["symbol"] for e in r["events"]] == ["A", "B"]
    assert r["last_id"] == 2 and r["events"][0]["event"] == "order.opened" and r["events"][0]["stack"] == "demo"
    r = client.get("/bridge/events?since=1&limit=10", headers=auth).json()
    assert [e["id"] for e in r["events"]] == [2]


def test_body_limit():
    stack = build_demo_stack()
    app = create_app(stack, config=BridgeConfig(token=TOKEN, max_body=100), load_plugins=False)
    with TestClient(app) as c:
        r = c.post("/bridge/call/demo.echo", json={"args": {"text": "x" * 500}},
                   headers={"Authorization": f"Bearer {TOKEN}"})
        assert r.status_code == 413 and r.json()["error"]["code"] == "payload_too_large"


def test_rate_limit_on_auth_failures(stack):
    app = create_app(stack, config=BridgeConfig(token=TOKEN, auth_fail_limit=3, auth_fail_window=60),
                     load_plugins=False)
    with TestClient(app) as c:
        for _ in range(3):
            assert c.get("/bridge/manifest", headers={"Authorization": "Bearer nope"}).status_code == 401
        r = c.get("/bridge/manifest", headers={"Authorization": "Bearer still-wrong"})
        assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
        assert int(r.headers["retry-after"]) >= 1
        # a valid token always passes, even from a blocked address
        assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200
        assert c.get("/health").status_code == 200


def test_generated_token_logged_once_and_redacted_elsewhere(caplog):
    caplog.set_level(logging.INFO)
    stack = Stack("gen")
    app = create_app(stack, config=BridgeConfig(), load_plugins=False)
    token = app.state.config.token
    assert app.state.config.token_generated and len(token) >= 32
    shown = [r for r in caplog.records if token in r.getMessage()]
    assert len(shown) == 1 and "BRIDGE_TOKEN" in shown[0].getMessage()
    logging.getLogger("stack_kit").warning("leak attempt %s", token)
    assert token not in caplog.records[-1].getMessage()
    with TestClient(app) as c:
        assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_unknown_route_and_mcp_get(client):
    r = client.get("/nope")
    assert r.status_code == 404 and r.json()["ok"] is False
    r = client.get("/mcp")
    assert r.status_code == 405 and r.headers["allow"] == "POST"


def test_create_app_twice_does_not_reload_plugins(tmp_path):
    (tmp_path / "p.py").write_text("from stack_kit import tool\n@tool('p.x')\ndef x():\n    return 1\n")
    stack = Stack("twice")
    create_app(stack, config=BridgeConfig(token=TOKEN), plugins_dir=str(tmp_path))
    create_app(stack, config=BridgeConfig(token=TOKEN), plugins_dir=str(tmp_path))
    assert stack.plugin_errors == [] and list(stack.tools) == ["p.x"]
