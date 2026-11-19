import pytest

from stack_kit import ConfirmStore


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_store_success_reuse_expiry_mismatch():
    clock = Clock()
    store = ConfirmStore(ttl=120, clock=clock)
    cid = store.issue("x.buy", {"lot": 0.1})
    assert store.consume(cid, "x.buy", {"lot": 0.1}) is None
    assert store.consume(cid, "x.buy", {"lot": 0.1}) == "confirm_unknown"  # single use

    cid = store.issue("x.buy", {"lot": 0.1})
    clock.t += 121
    assert store.consume(cid, "x.buy", {"lot": 0.1}) == "confirm_expired"

    cid = store.issue("x.buy", {"lot": 0.1})
    assert store.consume(cid, "x.buy", {"lot": 0.2}) == "confirm_mismatch"
    assert store.consume(cid, "x.buy", {"lot": 0.1}) == "confirm_unknown"  # failed attempt burns it

    cid = store.issue("x.buy", {"lot": 0.1})
    assert store.consume(cid, "x.sell", {"lot": 0.1}) == "confirm_mismatch"
    assert store.consume("cf_made_up", "x.buy", {}) == "confirm_unknown"


def test_store_bounded():
    store = ConfirmStore(max_items=3)
    for _ in range(10):
        store.issue("x", {})
    assert len(store) == 3


@pytest.mark.anyio
async def test_stack_confirm_flow(stack):
    r = await stack.call("demo.buy", {"symbol": "XAUUSD"})
    assert r["ok"] is False and r["needs_confirmation"] is True
    assert r["preview"]["args"] == {"symbol": "XAUUSD", "lot": 0.1}
    assert r["expires_in"] == 120
    cid = r["confirm_id"]

    # different args -> rejected, and the id is burned
    bad = await stack.call("demo.buy", {"symbol": "XAUUSD", "lot": 5}, confirm_id=cid)
    assert bad["error"]["code"] == "confirm_mismatch"
    again = await stack.call("demo.buy", {"symbol": "XAUUSD"}, confirm_id=cid)
    assert again["error"]["code"] == "confirm_unknown"

    r = await stack.call("demo.buy", {"symbol": "XAUUSD"})
    ok = await stack.call("demo.buy", {"symbol": "XAUUSD", "lot": "0.1"}, confirm_id=r["confirm_id"])
    assert ok == {"ok": True, "result": {"bought": "XAUUSD", "lot": 0.1}}
    reused = await stack.call("demo.buy", {"symbol": "XAUUSD"}, confirm_id=r["confirm_id"])
    assert reused["error"]["code"] == "confirm_unknown"


@pytest.mark.anyio
async def test_stack_confirm_expiry(stack):
    clock = Clock()
    stack.confirmations._clock = clock
    r = await stack.call("demo.buy", {"symbol": "X"})
    clock.t += 120.5
    late = await stack.call("demo.buy", {"symbol": "X"}, confirm_id=r["confirm_id"])
    assert late["error"]["code"] == "confirm_expired"


@pytest.mark.anyio
async def test_confirmed_shortcut_and_roundtrip_switch(stack, monkeypatch):
    # trade/admin confirm tools: the one-step shortcut is OFF by default
    r = await stack.call("demo.buy", {"symbol": "X"}, confirmed=True)
    assert r.get("needs_confirmation") is True
    monkeypatch.setenv("BRIDGE_ALLOW_ONESTEP_CONFIRM", "1")
    r = await stack.call("demo.buy", {"symbol": "X"}, confirmed=True)
    assert r["ok"] is True
    monkeypatch.setenv("BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP", "true")
    r = await stack.call("demo.buy", {"symbol": "X"}, confirmed=True)
    assert r.get("needs_confirmation") is True
    # explicit override wins
    r = await stack.call("demo.buy", {"symbol": "X"}, confirmed=True, allow_shortcut=False)
    assert r.get("needs_confirmation") is True


@pytest.mark.anyio
async def test_read_scope_confirm_tool_keeps_shortcut():
    from stack_kit import Stack

    s = Stack("r")

    @s.tool("r.export", confirm=True, scope="read")
    def export() -> str:
        return "done"

    assert (await s.call("r.export", confirmed=True)) == {"ok": True, "result": "done"}
    s.allow_onestep_confirm = False  # only affects trade/admin
    assert (await s.call("r.export", confirmed=True))["ok"] is True
