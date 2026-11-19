import asyncio
from typing import Annotated, Literal

import pytest
from pydantic import Field

from stack_kit import Stack, emit, get_stack, tool, use_stack


def test_schema_from_type_hints():
    s = Stack("x")

    @s.tool("x.order", "Place order")
    def order(symbol: str, lot: float = 0.1, side: Literal["buy", "sell"] = "buy",
              tags: list[str] | None = None,
              price: Annotated[float, Field(gt=0, description="Limit price")] = 1.0) -> dict:
        return {}

    schema = s.tools["x.order"].input_schema
    assert schema["type"] == "object"
    assert schema["required"] == ["symbol"]
    assert schema["additionalProperties"] is False
    props = schema["properties"]
    assert props["symbol"]["type"] == "string"
    assert props["lot"] == {"type": "number", "default": 0.1}
    assert props["side"]["enum"] == ["buy", "sell"]
    assert props["price"]["exclusiveMinimum"] == 0
    assert props["price"]["description"] == "Limit price"
    assert "title" not in schema


def test_no_params_schema_and_docstring_description():
    s = Stack("x")

    @s.tool("x.ping")
    def ping():
        """Pong döner."""
        return "pong"

    t = s.tools["x.ping"]
    assert t.input_schema["properties"] == {}
    assert t.description == "Pong döner."


@pytest.mark.parametrize("bad", ["Upper.case", "x-y", "", "x..y", ".x", "x." + "a" * 70, "1x"])
def test_invalid_tool_names(bad):
    s = Stack("x")
    with pytest.raises(ValueError):
        s.add_tool(lambda: 1, bad)


def test_duplicate_and_mcp_collision():
    s = Stack("x")
    s.add_tool(lambda: 1, "a.b_c")
    with pytest.raises(ValueError):
        s.add_tool(lambda: 1, "a.b_c")
    with pytest.raises(ValueError, match="collides"):
        s.add_tool(lambda: 1, "a_b.c")


def test_bad_scope_and_varargs():
    s = Stack("x")
    with pytest.raises(ValueError):
        s.add_tool(lambda: 1, "x.a", scope="root")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        s.add_tool(lambda *a: 1, "x.b")
    with pytest.raises(TypeError):
        s.add_tool(lambda _hidden=1: 1, "x.c")


@pytest.mark.anyio
async def test_call_sync_async_and_validation(stack):
    assert await stack.call("demo.echo", {"text": "ab", "times": 2}) == {"ok": True, "result": {"text": "abab"}}
    assert await stack.call("demo.add", {"a": 1, "b": "2.5"}) == {"ok": True, "result": 3.5}
    r = await stack.call("demo.echo", {"times": "x"})
    assert r["ok"] is False and r["error"]["code"] == "invalid_args"
    assert "text" in r["error"]["message"] and "times" in r["error"]["message"]
    r = await stack.call("demo.echo", {"text": "a", "extra": 1})
    assert r["error"]["code"] == "invalid_args"
    r = await stack.call("demo.echo", ["not", "a", "dict"])  # type: ignore[arg-type]
    assert r["error"]["code"] == "invalid_args"
    assert (await stack.call("nope.x"))["error"]["code"] == "not_found"


@pytest.mark.anyio
async def test_tool_errors_do_not_leak(stack, caplog):
    r = await stack.call("demo.fail")
    assert r == {"ok": False, "error": {"code": "market_closed", "message": "market closed"}}
    r = await stack.call("demo.crash")
    assert r["error"]["code"] == "internal_error"
    assert "hunter2" not in str(r) and "/srv" not in str(r)


@pytest.mark.anyio
async def test_timeout():
    s = Stack("x", tool_timeout=0.05)

    @s.tool("x.slow")
    async def slow():
        await asyncio.sleep(1)

    r = await s.call("x.slow")
    assert r["error"]["code"] == "timeout"


@pytest.mark.anyio
async def test_preview_function():
    s = Stack("x")

    def preview(symbol: str) -> str:
        return f"BUY {symbol}"

    @s.tool("x.buy", confirm=True, preview=preview)
    def buy(symbol: str):
        return "done"

    r = await s.call("x.buy", {"symbol": "EURUSD"})
    assert r["needs_confirmation"] and r["preview"] == "BUY EURUSD" and r["expires_in"] == 120


def test_module_level_decorators_and_use_stack():
    s = Stack("ctx")
    with use_stack(s):
        assert get_stack() is s

        @tool("ctx.hello")
        def hello() -> str:
            return "hi"

        emit("ctx.started", {"a": 1})
    assert "ctx.hello" in s.tools
    assert s.event_log.since(0)[0]["event"] == "ctx.started"
    assert "ctx.started" in s.events
    assert get_stack() is not s


@pytest.mark.anyio
async def test_emit_inside_tool_targets_calling_stack():
    s = Stack("own")

    @s.tool("own.go")
    def go():
        emit("own.went", {"x": 1})  # module-level emit inside a sync tool (worker thread)
        return True

    assert (await s.call("own.go"))["ok"]
    assert [e["event"] for e in s.event_log.since(0)] == ["own.went"]


@pytest.mark.anyio
async def test_lifecycle_hooks_and_background():
    s = Stack("life")
    seen = []

    @s.on_startup
    def start():
        seen.append("start")

    @s.on_shutdown
    async def stop():
        seen.append("stop")

    @s.background
    async def loop():
        seen.append("bg")
        await asyncio.sleep(10)

    await s.startup()
    await asyncio.sleep(0.01)
    await s.shutdown()
    assert seen == ["start", "bg", "stop"]
    with pytest.raises(TypeError):
        s.background(lambda: None)  # type: ignore[arg-type]


def test_manifest_shape(stack):
    m = stack.manifest()
    assert m["protocol"] == 1 and m["stack"] == "demo" and m["version"] == "1.2.3"
    names = {t["name"] for t in m["tools"]}
    assert {"demo.echo", "demo.buy"} <= names
    buy = next(t for t in m["tools"] if t["name"] == "demo.buy")
    assert set(buy) == {"name", "description", "input_schema", "confirm", "scope"}
    assert buy["confirm"] is True and buy["scope"] == "trade"
    assert m["events"] == ["order.opened"]
    assert m["plugin_errors"] == []
