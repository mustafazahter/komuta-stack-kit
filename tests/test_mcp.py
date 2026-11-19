import json

import pytest


def rpc(client, auth, payload, headers=None):
    h = {**auth, "Accept": "application/json, text/event-stream", **(headers or {})}
    return client.post("/mcp", content=json.dumps(payload), headers={**h, "Content-Type": "application/json"})


def test_requires_bearer(client):
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 401


def test_full_handshake(client, auth):
    r = rpc(client, auth, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}})
    assert r.status_code == 200
    res = r.json()["result"]
    assert r.json()["id"] == 1 and r.json()["jsonrpc"] == "2.0"
    assert res["protocolVersion"] == "2025-06-18"
    assert res["capabilities"] == {"tools": {"listChanged": False}}
    assert res["serverInfo"] == {"name": "demo", "version": "1.2.3"}

    r = rpc(client, auth, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert r.status_code == 202 and r.content == b""

    assert rpc(client, auth, {"jsonrpc": "2.0", "id": "p", "method": "ping"}).json() == {
        "jsonrpc": "2.0", "id": "p", "result": {}}

    tools = rpc(client, auth, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).json()["result"]["tools"]
    names = {t["name"] for t in tools}
    assert {"demo_echo", "demo_buy", "demo_add"} <= names
    buy = next(t for t in tools if t["name"] == "demo_buy")
    assert "_confirm_id" in buy["inputSchema"]["properties"]
    assert buy["annotations"]["destructiveHint"] is True
    echo = next(t for t in tools if t["name"] == "demo_echo")
    assert echo["inputSchema"]["required"] == ["text"] and echo["annotations"]["readOnlyHint"] is True

    r = rpc(client, auth, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                           "params": {"name": "demo_echo", "arguments": {"text": "yo"}}}).json()["result"]
    assert r["isError"] is False
    assert json.loads(r["content"][0]["text"]) == {"text": "yo"}
    assert r["content"][0]["type"] == "text"


def test_version_negotiation(client, auth):
    r = rpc(client, auth, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "1999-01-01"}})
    assert r.json()["result"]["protocolVersion"] == "2025-11-25"
    r = rpc(client, auth, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"MCP-Protocol-Version": "1999-01-01"})
    assert r.status_code == 400
    r = rpc(client, auth, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"MCP-Protocol-Version": "2025-03-26"})
    assert r.status_code == 200


def test_two_step_confirm_always(client, auth):
    call = {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
            "params": {"name": "demo_buy", "arguments": {"symbol": "XAUUSD"}}}
    first = rpc(client, auth, call).json()["result"]
    text = first["content"][0]["text"]
    assert first["isError"] is False and "NOT executed" in text
    cid = text.split('"_confirm_id": "')[1].split('"')[0]
    assert cid.startswith("cf_")
    # 'confirmed' shortcut does not exist on MCP: extra args are rejected and nothing runs
    sneaky = rpc(client, auth, {**call, "params": {"name": "demo_buy",
                                                   "arguments": {"symbol": "XAUUSD", "confirmed": True}}})
    assert sneaky.json()["result"]["isError"] is True
    # wrong args with the id
    wrong = rpc(client, auth, {**call, "params": {"name": "demo_buy",
                                                  "arguments": {"symbol": "EURUSD", "_confirm_id": cid}}})
    assert "confirm_mismatch" in wrong.json()["result"]["content"][0]["text"]
    # fresh preview then correct second step
    first = rpc(client, auth, call).json()["result"]["content"][0]["text"]
    cid = first.split('"_confirm_id": "')[1].split('"')[0]
    ok = rpc(client, auth, {**call, "params": {"name": "demo_buy",
                                               "arguments": {"symbol": "XAUUSD", "_confirm_id": cid}}}).json()
    assert ok["result"]["isError"] is False
    assert json.loads(ok["result"]["content"][0]["text"]) == {"bought": "XAUUSD", "lot": 0.1}
    reuse = rpc(client, auth, {**call, "params": {"name": "demo_buy",
                                                  "arguments": {"symbol": "XAUUSD", "_confirm_id": cid}}}).json()
    assert reuse["result"]["isError"] is True and "confirm_unknown" in reuse["result"]["content"][0]["text"]


def test_tool_errors_are_results(client, auth):
    r = rpc(client, auth, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "demo_fail", "arguments": {}}}).json()["result"]
    assert r["isError"] is True and "market_closed" in r["content"][0]["text"]
    r = rpc(client, auth, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "demo_crash"}}).json()["result"]
    assert r["isError"] is True and "hunter2" not in r["content"][0]["text"]


@pytest.mark.parametrize("payload,code", [
    ({"jsonrpc": "2.0", "id": 1, "method": "nope"}, -32601),
    ({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "missing_tool"}}, -32602),
    ({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": 5}}, -32602),
    ({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": [1]}, -32602),
    ({"jsonrpc": "1.0", "id": 1, "method": "ping"}, -32600),
    ({"jsonrpc": "2.0", "id": None, "method": "ping"}, -32600),
    ({"jsonrpc": "2.0", "id": True, "method": "ping"}, -32600),
    ({"id": 1}, -32600),
])
def test_error_codes(client, auth, payload, code):
    body = rpc(client, auth, payload).json()
    assert body["error"]["code"] == code and body["jsonrpc"] == "2.0"


def test_parse_error_and_bad_top_level(client, auth):
    r = client.post("/mcp", content=b"{nope", headers={**auth, "Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == -32700 and r.json()["id"] is None
    r = rpc(client, auth, "just a string")
    assert r.status_code == 400 and r.json()["error"]["code"] == -32600
    r = rpc(client, auth, [])
    assert r.status_code == 400 and r.json()["error"]["code"] == -32600


def test_batch(client, auth):
    batch = [
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "demo_add", "arguments": {"a": 2, "b": 3}}},
        {"jsonrpc": "2.0", "id": 3, "method": "bogus"},
        42,
    ]
    r = rpc(client, auth, batch)
    assert r.status_code == 200
    out = r.json()
    assert len(out) == 4  # notification produces no response
    assert out[0] == {"jsonrpc": "2.0", "id": 1, "result": {}}
    assert out[1]["result"]["content"][0]["text"] == "5.0"
    assert out[2]["error"]["code"] == -32601
    assert out[3]["error"]["code"] == -32600 and out[3]["id"] is None


def test_batch_of_notifications_only(client, auth):
    r = rpc(client, auth, [{"jsonrpc": "2.0", "method": "notifications/initialized"}])
    assert r.status_code == 202


def test_client_response_message_is_accepted(client, auth):
    r = rpc(client, auth, {"jsonrpc": "2.0", "id": 9, "result": {}})
    assert r.status_code == 202


def test_batch_and_response_limits(stack):
    from fastapi.testclient import TestClient

    from stack_kit import BridgeConfig, create_app

    from .conftest import TOKEN

    app = create_app(stack, config=BridgeConfig(token=TOKEN, mcp_max_batch=5, mcp_max_response_bytes=4000),
                     load_plugins=False)
    auth = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app) as c:
        ok = rpc(c, auth, [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(5)])
        assert ok.status_code == 200 and len(ok.json()) == 5
        big = rpc(c, auth, [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(6)])
        assert big.status_code == 400 and big.json()["error"]["code"] == -32600 and "batch" in big.json()["error"]["message"]
        many_lists = rpc(c, auth, [{"jsonrpc": "2.0", "id": i, "method": "tools/list"} for i in range(5)])
        assert many_lists.status_code == 400 and "too large" in many_lists.json()["error"]["message"]


def test_limits_from_env(monkeypatch):
    from stack_kit import BridgeConfig

    monkeypatch.setenv("MCP_MAX_BATCH", "7")
    monkeypatch.setenv("MCP_MAX_RESPONSE_BYTES", "12345")
    cfg = BridgeConfig.from_env()
    assert cfg.mcp_max_batch == 7 and cfg.mcp_max_response_bytes == 12345
