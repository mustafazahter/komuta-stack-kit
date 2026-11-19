"""Regression tests for the independent review findings (1-8) and the inf/nan digest issue."""

import asyncio
import json
import logging
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from stack_kit import BridgeConfig, Bridges, Stack, WebhookDispatcher, WebhookTarget, create_app, hook_signature, sign
from stack_kit.bridges import Bridge
from stack_kit.telegram import TelegramBot

from .conftest import TOKEN
from .test_telegram import ALLOWED, BOT_TOKEN, FakeTelegram, wait_for

AUTH = {"Authorization": f"Bearer {TOKEN}"}
SECRET = "hook-secret-abcdef-123"
GROUP = -100123


# --------------------------------------------------------------------------- 1 + 2: Telegram


def group_message(user: int, text: str, update_id: int, key: str = "message") -> dict:
    return {"update_id": update_id, key: {"message_id": update_id, "chat": {"id": GROUP, "type": "supergroup"},
                                          "from": {"id": user}, "text": text}}


@pytest.mark.anyio
async def test_only_requesting_user_can_confirm_in_group():
    fake = FakeTelegram()
    stack = Stack("g")
    results = []

    @stack.command("buy")
    async def buy(ctx):
        results.append(await ctx.confirm("sure?", timeout=3))

    bot = TelegramBot(BOT_TOKEN, allowed_chat_ids=[GROUP], stack=stack, transport=httpx.MockTransport(fake.handler))
    task = asyncio.create_task(bot.process_update(group_message(1, "/buy", 1)))
    await wait_for(lambda: any("reply_markup" in p for p in fake.sent()))
    data = [p for p in fake.sent() if "reply_markup" in p][-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    cq = {"id": "q1", "data": data, "message": {"message_id": 5, "chat": {"id": GROUP}}}
    await bot.process_update({"update_id": 2, "callback_query": {**cq, "from": {"id": 999}}})
    answer = fake.sent("answerCallbackQuery")[-1]
    assert answer["show_alert"] is True and "not yours" in answer["text"]
    assert results == [] and not task.done()
    await bot.process_update({"update_id": 3, "callback_query": {**cq, "id": "q2", "from": {"id": 1}}})
    await task
    assert results == [True]
    await bot.aclose()


@pytest.mark.anyio
async def test_edited_message_never_runs_a_command():
    fake = FakeTelegram()
    stack = Stack("e")
    ran = []

    @stack.command("buy")
    async def buy(ctx):
        ran.append(ctx.text)

    bot = TelegramBot(BOT_TOKEN, allowed_chat_ids=[GROUP], stack=stack, transport=httpx.MockTransport(fake.handler),
                      set_commands=False, poll_timeout=1)
    await bot.process_update(group_message(1, "/buy 2", 1, key="edited_message"))
    assert ran == []
    await bot.process_update(group_message(1, "/buy 1", 2))
    assert ran == ["/buy 1"]
    task = asyncio.create_task(bot.run())
    await wait_for(lambda: fake.sent("getUpdates"))
    await bot.aclose()
    await task
    assert fake.sent("getUpdates")[0]["allowed_updates"] == ["message", "callback_query"]


# --------------------------------------------------------------------------- 3: timeout + idempotency


@pytest.mark.anyio
async def test_timeout_reports_unknown_outcome_and_idempotency_replays():
    s = Stack("s", tool_timeout=0.2)
    done = []

    @s.tool("s.buy", scope="trade")
    def buy(n: int) -> dict:
        time.sleep(0.5)
        done.append(n)
        return {"filled": n}

    r = await s.call("s.buy", {"n": 1}, idempotency_key="order-1")
    assert r["error"]["code"] == "timeout" and r["error"]["outcome_unknown"] is True
    assert "unknown" in r["error"]["message"]
    again = await s.call("s.buy", {"n": 1}, idempotency_key="order-1")  # still running
    assert again["error"]["code"] == "in_progress" and again["error"]["outcome_unknown"] is True
    await asyncio.sleep(0.6)
    replay = await s.call("s.buy", {"n": 1}, idempotency_key="order-1")
    assert replay == {"ok": True, "result": {"filled": 1}, "idempotent_replay": True}
    assert done == [1]  # executed exactly once
    conflict = await s.call("s.buy", {"n": 2}, idempotency_key="order-1")
    assert conflict["error"]["code"] == "idempotency_conflict"
    bad = await s.call("s.buy", {"n": 1}, idempotency_key="")
    assert bad["error"]["code"] == "invalid_args"


@pytest.mark.anyio
async def test_idempotency_with_confirm_and_read_scope():
    s = Stack("c")
    runs = []

    @s.tool("c.pay", confirm=True, scope="trade")
    def pay(amount: int) -> int:
        runs.append(amount)
        return amount

    @s.tool("c.read")
    def read() -> int:
        runs.append("read")
        return len(runs)

    p = await s.call("c.pay", {"amount": 5}, idempotency_key="k")  # preview does not burn the key
    assert p["needs_confirmation"]
    ok = await s.call("c.pay", {"amount": 5}, confirm_id=p["confirm_id"], idempotency_key="k")
    assert ok["ok"] and runs == [5]
    replay = await s.call("c.pay", {"amount": 5}, idempotency_key="k")  # no new confirmation needed
    assert replay["idempotent_replay"] and runs == [5]
    await s.call("c.read", idempotency_key="k2")
    await s.call("c.read", idempotency_key="k2")
    assert runs.count("read") == 2  # read tools ignore the key


@pytest.mark.anyio
async def test_async_tool_timeout_is_cancelled():
    s = Stack("a", tool_timeout=0.05)
    finished = []

    @s.tool("a.slow", scope="admin")
    async def slow():
        await asyncio.sleep(0.3)
        finished.append(1)

    r = await s.call("a.slow", idempotency_key="x")
    assert r["error"]["outcome_unknown"] is True
    await asyncio.sleep(0.4)
    assert finished == []
    rerun = await s.call("a.slow", idempotency_key="x")  # cancelled run released the key
    assert rerun["error"]["code"] == "timeout"


def test_http_idempotency_key():
    s = Stack("h")
    runs = []

    @s.tool("h.order", scope="trade")
    def order(n: int) -> int:
        runs.append(n)
        return n

    with TestClient(create_app(s, config=BridgeConfig(token=TOKEN), load_plugins=False)) as c:
        body = {"args": {"n": 3}, "idempotency_key": "abc"}
        assert c.post("/bridge/call/h.order", json=body, headers=AUTH).json() == {"ok": True, "result": 3}
        r = c.post("/bridge/call/h.order", json=body, headers=AUTH).json()
        assert r["idempotent_replay"] is True and runs == [3]
        r = c.post("/bridge/call/h.order", json={"args": {"n": 4}, "idempotency_key": "abc"}, headers=AUTH)
        assert r.status_code == 409 and r.json()["error"]["code"] == "idempotency_conflict"
        r = c.post("/bridge/call/h.order", json={"args": {"n": 4}, "idempotency_key": 5}, headers=AUTH)
        assert r.status_code == 400


@pytest.mark.anyio
async def test_confirm_digest_keeps_inf_and_nan_apart():
    s = Stack("d")
    ran = []

    @s.tool("d.order", confirm=True, scope="trade")
    def order(price: float) -> None:
        ran.append(price)

    # non-finite numbers are rejected outright (they also break JSON responses)
    for raw in ('{"price": Infinity}', '{"price": NaN}'):
        assert (await s.call("d.order", json.loads(raw)))["error"]["code"] == "invalid_args"
    # and the digest itself keeps values the JSON dump would merge apart
    from stack_kit.confirm import args_digest
    assert args_digest("d.order", {"price": float("inf")}) != args_digest("d.order", {"price": float("nan")})
    assert ran == []


# --------------------------------------------------------------------------- 4: rate limiting


def limited_app(**kw):
    s = Stack("r")

    @s.hook("tv")
    def tv(req):
        return "ok"

    cfg = BridgeConfig(token=TOKEN, hook_secret=SECRET, auth_fail_limit=3, auth_fail_window=60, **kw)
    return create_app(s, config=cfg, load_plugins=False)


def test_valid_token_is_never_locked_out():
    with TestClient(limited_app()) as c:
        for _ in range(5):
            c.get("/bridge/manifest", headers={"Authorization": "Bearer nope"})
        assert c.get("/bridge/manifest", headers={"Authorization": "Bearer nope"}).status_code == 429
        assert c.get("/bridge/manifest", headers=AUTH).status_code == 200
        r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers=AUTH)
        assert r.status_code == 200


def test_hook_and_bridge_limiters_are_separate():
    body = b"{}"
    with TestClient(limited_app()) as c:
        for _ in range(5):
            c.post("/hook/tv", content=body, headers={"X-Signature": "sha256=00"})
        assert c.post("/hook/tv", content=body, headers={"X-Signature": "sha256=00"}).status_code == 429
        # valid hook signature still passes, and bridge callers are unaffected
        assert c.post("/hook/tv", content=body, headers={"X-Signature": hook_signature(SECRET, body)}).status_code == 200
        assert c.get("/bridge/manifest", headers={"Authorization": "Bearer nope"}).status_code == 401
        for _ in range(5):
            c.get("/bridge/manifest", headers={"Authorization": "Bearer nope"})
        assert c.post("/hook/tv", content=body, headers=AUTH).status_code == 200


# --------------------------------------------------------------------------- 5: Bridges negative cache


@pytest.mark.anyio
async def test_dead_bridge_does_not_stall_calls():
    s = Stack("s5")

    @s.tool("s5.ping")
    def ping() -> str:
        return "pong"

    hits = {"n": 0}

    async def handler(req: httpx.Request):
        hits["n"] += 1
        await asyncio.sleep(0.3)
        raise httpx.ReadTimeout("t", request=req)

    async with Bridges([Bridge("me"), Bridge("dead", "http://dead:1", "x" * 10)], stack=s,
                       transport=httpx.MockTransport(handler), negative_ttl=15) as b:
        t0 = time.monotonic()
        assert (await b.call("s5.ping"))["ok"] is True
        assert time.monotonic() - t0 < 0.2 and hits["n"] == 0  # owner known locally: no wait
        await b.tools()
        await b.tools()
        assert hits["n"] == 1 and b.errors["dead"]["code"] == "timeout"  # failure cached
        t0 = time.monotonic()
        assert (await b.call("missing.tool"))["error"]["code"] == "not_found"
        assert time.monotonic() - t0 < 0.2 and hits["n"] == 1
        b.negative_ttl = 0
        await b.tools()
        assert hits["n"] == 2


# --------------------------------------------------------------------------- 6: deep JSON


def test_deep_json_is_401_or_400_not_500():
    s = Stack("j")

    @s.hook("tv2", body_secret_field="secret")
    def tv2(req):
        return "x"

    deep = b"[" * 100000 + b"]" * 100000
    with TestClient(create_app(s, config=BridgeConfig(token=TOKEN, hook_secret=SECRET), load_plugins=False),
                    raise_server_exceptions=False) as c:
        assert c.post("/hook/tv2", content=deep).status_code == 401
        r = c.post("/bridge/call/x.y", content=b'{"args":' + deep + b"}", headers=AUTH)
        assert r.status_code == 400
        r = c.post("/mcp", content=deep, headers=AUTH)
        assert r.status_code == 400 and r.json()["error"]["code"] == -32700


# --------------------------------------------------------------------------- 7: X-Timestamp


def test_x_timestamp_replay_window():
    s = Stack("t")

    @s.hook("tv")
    def tv(req):
        return req.via

    @s.hook("tvb", body_secret_field="secret")
    def tvb(req):
        return req.via

    body = b'{"a":1}'
    now = str(int(time.time()))
    old = str(int(time.time()) - 3600)
    with TestClient(create_app(s, config=BridgeConfig(token=TOKEN, hook_secret=SECRET), load_plugins=False)) as c:
        ok = c.post("/hook/tv", content=body, headers={"X-Timestamp": now, "X-Signature": sign(SECRET, now, body)})
        assert ok.status_code == 200
        stale = c.post("/hook/tv", content=body, headers={"X-Timestamp": old, "X-Signature": sign(SECRET, old, body)})
        assert stale.status_code == 401
        stripped = c.post("/hook/tv", content=body, headers={"X-Signature": sign(SECRET, old, body)})
        assert stripped.status_code == 401  # removing the header does not make a timed signature valid
        legacy = c.post("/hook/tv", content=body, headers={"X-Signature": hook_signature(SECRET, body)})
        assert legacy.status_code == 200  # v1 form unchanged
        b2 = json.dumps({"secret": SECRET, "x": 1}).encode()
        assert c.post("/hook/tvb", content=b2, headers={"X-Timestamp": old}).status_code == 401
        assert c.post("/hook/tvb", content=b2, headers={"X-Timestamp": now}).status_code == 200
        assert c.post("/hook/tvb", content=b2).status_code == 200

    strict = create_app(Stack("t2"), config=BridgeConfig(token=TOKEN, hook_secret=SECRET, hook_require_timestamp=True),
                        load_plugins=False)
    strict.state.stack.hooks.update(s.hooks)
    with TestClient(strict) as c:
        assert c.post("/hook/tv", content=body, headers={"X-Signature": hook_signature(SECRET, body)}).status_code == 401
        assert c.post("/hook/tv", content=body,
                      headers={"X-Timestamp": now, "X-Signature": sign(SECRET, now, body)}).status_code == 200
        assert c.post("/hook/tvb", content=json.dumps({"secret": SECRET}).encode(),
                      headers={"X-Timestamp": now}).status_code == 401


# --------------------------------------------------------------------------- 8: webhook worker robustness


@pytest.mark.anyio
async def test_unexpected_delivery_errors_are_retried_and_counted():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        raise RuntimeError("weird transport failure")

    d = WebhookDispatcher([WebhookTarget("https://a.example/", "s")], backoff_base=0.001, max_attempts=3,
                          transport=httpx.MockTransport(handler))
    await d.start()
    d.enqueue({"id": 1, "event": "x"})
    await d.drain(5)
    await d.stop()
    assert calls["n"] == 3 and d.stats["failed"] == 1


@pytest.mark.anyio
async def test_shutdown_waits_then_logs_dropped(caplog):
    caplog.set_level(logging.WARNING)
    release = threading.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200)

    d = WebhookDispatcher([WebhookTarget("https://a.example/", "s")], transport=httpx.MockTransport(handler),
                          concurrency=1, drain_timeout=0.2)
    await d.start()
    for i in range(3):
        d.enqueue({"id": i, "event": "x"})
    t0 = time.monotonic()
    await d.stop()
    assert 0.15 < time.monotonic() - t0 < 2
    assert d.stats["dropped"] >= 2
    assert "not finished and dropped" in caplog.text
    release.set()
