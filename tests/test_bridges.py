import httpx
import pytest

from stack_kit import BridgeConfig, BridgeError, Bridges, Stack, create_app, parse_bridges
from stack_kit.bridges import Bridge

from .conftest import TOKEN, build_demo_stack


def test_parse_bridges():
    b = parse_bridges("mt5=http://mt5:8080/|tok123456, me=local")
    assert [(x.name, x.url, x.token) for x in b] == [("mt5", "http://mt5:8080", "tok123456"), ("me", None, None)]
    assert "tok123456" not in repr(b)
    assert parse_bridges(None) == []
    for bad in ["nameonly", "x=ftp://a|t", "x=http://a", "x=http://a|t,x=local", "bad name=local"]:
        with pytest.raises(BridgeError):
            parse_bridges(bad)


def test_from_env(monkeypatch):
    monkeypatch.setenv("BRIDGES", "a=local")
    assert [b.name for b in Bridges.from_env().bridges] == ["a"]


def remote_transport(stack: Stack) -> httpx.ASGITransport:
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)
    return httpx.ASGITransport(app=app)


@pytest.mark.anyio
async def test_remote_and_local():
    remote = build_demo_stack("mt5")
    local = Stack("ai")

    @local.tool("ai.ask")
    def ask(q: str) -> str:
        return f"answer:{q}"

    bridges = Bridges([Bridge("mt5", "http://mt5.test", TOKEN), Bridge("me")], stack=local,
                      transport=remote_transport(remote))
    async with bridges:
        tools = await bridges.tools()
        by = {t["name"]: t["bridge"] for t in tools}
        assert by["demo.echo"] == "mt5" and by["ai.ask"] == "me"
        assert (await bridges.call("demo.echo", {"text": "x"})) == {"ok": True, "result": {"text": "x"}}
        assert (await bridges.call("ai.ask", {"q": "hi"})) == {"ok": True, "result": "answer:hi"}

        r = await bridges.call("demo.buy", {"symbol": "XAUUSD"})
        assert r["needs_confirmation"]
        done = await bridges.call("demo.buy", {"symbol": "XAUUSD"}, confirm_id=r["confirm_id"])
        assert done["ok"] and done["result"]["bought"] == "XAUUSD"
        again = await bridges.call("demo.buy", {"symbol": "XAUUSD"}, confirm_id=r["confirm_id"])
        assert again["error"]["code"] == "confirm_unknown"
        assert (await bridges.call("demo.buy", {"symbol": "X"}, confirmed=True))["needs_confirmation"]
        remote.allow_onestep_confirm = True
        assert (await bridges.call("demo.buy", {"symbol": "X"}, confirmed=True))["ok"]
        assert (await bridges.call("demo.echo", {}))["error"]["code"] == "invalid_args"
        assert (await bridges.call("missing.tool"))["error"]["code"] == "not_found"


@pytest.mark.anyio
async def test_manifest_cache():
    remote = build_demo_stack("mt5")
    hits = {"n": 0}
    inner = remote_transport(remote)

    class Counting(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            if request.url.path == "/bridge/manifest":
                hits["n"] += 1
            return await inner.handle_async_request(request)

    async with Bridges([Bridge("mt5", "http://mt5.test", TOKEN)], transport=Counting()) as b:
        await b.tools()
        await b.tools()
        await b.call("demo.echo", {"text": "a"})
        assert hits["n"] == 1
        await b.tools(refresh=True)
        assert hits["n"] == 2
        b.manifest_ttl = 0
        await b.tools()
        assert hits["n"] == 3


@pytest.mark.anyio
async def test_name_conflict():
    remote = build_demo_stack("mt5")
    local = build_demo_stack("copy")
    async with Bridges([Bridge("mt5", "http://mt5.test", TOKEN), Bridge("me")], stack=local,
                       transport=remote_transport(remote)) as b:
        with pytest.raises(BridgeError) as exc:
            await b.tools()
        assert exc.value.code == "name_conflict" and "mt5" in exc.value.message and "me" in exc.value.message
        with pytest.raises(BridgeError):
            await b.call("demo.echo", {"text": "x"})


@pytest.mark.anyio
async def test_errors_unreachable_timeout_auth():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "down.test":
            raise httpx.ConnectError("refused")
        if request.url.host == "slow.test":
            raise httpx.ReadTimeout("slow")
        return httpx.Response(401, json={"ok": False, "error": {"code": "unauthorized", "message": "x"}})

    local = Stack("solo")

    @local.tool("solo.x")
    def x():
        return 1

    async with Bridges([Bridge("down", "http://down.test", "t" * 10), Bridge("slow", "http://slow.test", "t" * 10),
                        Bridge("deny", "http://deny.test", "t" * 10), Bridge("me")],
                       stack=local, transport=httpx.MockTransport(handler)) as b:
        tools = await b.tools()
        assert [t["name"] for t in tools] == ["solo.x"]
        assert b.errors["down"]["code"] == "unreachable"
        assert b.errors["slow"]["code"] == "timeout"
        assert b.errors["deny"]["code"] == "remote_error"
        assert "t" * 10 not in str(b.errors)


@pytest.mark.anyio
async def test_call_time_network_errors():
    remote = build_demo_stack("mt5")
    inner = remote_transport(remote)
    mode = {"fail": None}

    class Flaky(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            if request.url.path.startswith("/bridge/call") and mode["fail"] == "timeout":
                raise httpx.ReadTimeout("t")
            if request.url.path.startswith("/bridge/call") and mode["fail"] == "down":
                raise httpx.ConnectError("d")
            if request.url.path.startswith("/bridge/call") and mode["fail"] == "html":
                return httpx.Response(502, text="<html>bad gateway</html>")
            return await inner.handle_async_request(request)

    async with Bridges([Bridge("mt5", "http://mt5.test", TOKEN)], transport=Flaky()) as b:
        for fail, code in [("timeout", "timeout"), ("down", "unreachable"), ("html", "remote_error")]:
            mode["fail"] = fail
            assert (await b.call("demo.echo", {"text": "a"}))["error"]["code"] == code


def test_split_env_bridges(monkeypatch):
    from stack_kit import bridges_from_env

    monkeypatch.setenv("BRIDGES", "mt5=http://old:1|oldtoken123,ai=local")
    monkeypatch.setenv("BRIDGE_MT5_URL", "http://mt5-trader:8080/")
    monkeypatch.setenv("BRIDGE_MT5_TOKEN", "split-token-123456")
    monkeypatch.setenv("BRIDGE_N8N_FLOWS_URL", "https://n8n.example")
    monkeypatch.setenv("BRIDGE_N8N_FLOWS_TOKEN", "n8n-token-123456")
    monkeypatch.setenv("BRIDGE_SELF_URL", "local")
    monkeypatch.setenv("BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP", "true")  # not a bridge
    monkeypatch.setenv("BRIDGE_TOKEN", "x" * 20)  # not a bridge
    got = {b.name: (b.url, b.token) for b in bridges_from_env()}
    assert got == {
        "mt5": ("http://mt5-trader:8080", "split-token-123456"),  # split form wins
        "ai": (None, None),
        "n8n_flows": ("https://n8n.example", "n8n-token-123456"),
        "self": (None, None),
    }
    assert {b.name for b in Bridges.from_env().bridges} == set(got)


def test_split_env_bridges_errors(monkeypatch):
    from stack_kit import bridges_from_env

    monkeypatch.setenv("BRIDGE_MT5_URL", "http://mt5:8080")
    with pytest.raises(BridgeError, match="BRIDGE_MT5_TOKEN"):
        bridges_from_env()
    monkeypatch.setenv("BRIDGE_MT5_URL", "mt5:8080")
    monkeypatch.setenv("BRIDGE_MT5_TOKEN", "t" * 10)
    with pytest.raises(BridgeError):
        bridges_from_env()
    assert bridges_from_env({}) == []


def test_local_with_empty_token_suffix():
    assert parse_bridges("me=local|")[0].is_local
