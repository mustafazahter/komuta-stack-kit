import json
import threading
import time

import httpx
import pytest

from stack_kit import Stack, WebhookDispatcher, WebhookTarget, parse_webhooks_out, sign, verify_signature


def test_sign_and_verify():
    body = b'{"a":1}'
    ts = int(time.time())
    sig = sign("sec", ts, body)
    assert sig.startswith("sha256=") and len(sig) == 7 + 64
    assert verify_signature("sec", body, ts, sig)
    assert verify_signature("sec", body.decode(), str(ts), sig)
    assert not verify_signature("sec", b'{"a":2}', ts, sig)
    assert not verify_signature("other", body, ts, sig)
    assert not verify_signature("sec", body, ts - 1000, sign("sec", ts - 1000, body))  # too old
    assert verify_signature("sec", body, ts - 1000, sign("sec", ts - 1000, body), tolerance=0)
    assert not verify_signature("sec", body, "abc", sig)
    assert not verify_signature("sec", body, None, sig)
    assert not verify_signature("", body, ts, sig)


def test_parse_webhooks_out():
    t = parse_webhooks_out("https://a.example/h|s1, http://b:5678/x?y=1|s2")
    assert t == [WebhookTarget("https://a.example/h", "s1"), WebhookTarget("http://b:5678/x?y=1", "s2")]
    assert t[1].safe_url() == "http://b:5678/…"
    assert parse_webhooks_out("") == []
    for bad in ["https://a.example/h", "ftp://x|s", "https://a|"]:
        with pytest.raises(ValueError):
            parse_webhooks_out(bad)


@pytest.mark.anyio
async def test_emit_delivers_signed_with_retries():
    received = []
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= 2:
            return httpx.Response(503)
        received.append(request)
        return httpx.Response(200)

    stack = Stack("mt5")
    stack.webhooks = WebhookDispatcher([WebhookTarget("https://n8n.example/webhook/x", "whsec")],
                                       backoff_base=0.01, transport=httpx.MockTransport(handler))
    await stack.startup()
    try:
        stack.emit("order.opened", {"ticket": 42})
        await stack.webhooks.drain(5)
    finally:
        await stack.shutdown()
    assert calls["n"] == 3
    assert stack.webhooks.stats["delivered"] == 1 and stack.webhooks.stats["failed"] == 0
    req = received[0]
    assert req.headers["X-Stack-Event"] == "order.opened"
    body = req.content
    assert verify_signature("whsec", body, req.headers["X-Stack-Timestamp"], req.headers["X-Stack-Signature"])
    payload = json.loads(body)
    assert payload["event"] == "order.opened" and payload["data"] == {"ticket": 42} and payload["stack"] == "mt5"
    assert payload["id"] == 1


@pytest.mark.anyio
async def test_gives_up_after_5_attempts_and_4xx_is_final():
    calls = {"a": 0, "b": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "a.example":
            calls["a"] += 1
            raise httpx.ConnectError("down")
        calls["b"] += 1
        return httpx.Response(400)

    d = WebhookDispatcher([WebhookTarget("https://a.example/", "s"), WebhookTarget("https://b.example/", "s")],
                          backoff_base=0.001, transport=httpx.MockTransport(handler))
    await d.start()
    d.enqueue({"id": 1, "event": "x", "data": None})
    await d.drain(5)
    await d.stop()
    assert calls == {"a": 5, "b": 1}
    assert d.stats["failed"] == 2


@pytest.mark.anyio
async def test_bounded_queue_and_thread_safe_enqueue():
    gate = threading.Event()
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content)["id"])
        return httpx.Response(200)

    d = WebhookDispatcher([WebhookTarget("https://a.example/", "s")], queue_size=2,
                          transport=httpx.MockTransport(handler))
    # before start: pending buffer is bounded too
    assert d.enqueue({"id": 1, "event": "x"}) and d.enqueue({"id": 2, "event": "x"})
    assert d.enqueue({"id": 3, "event": "x"}) is False
    assert d.stats["dropped"] == 1
    await d.start()
    await d.drain(5)

    def from_thread():
        d.enqueue({"id": 10, "event": "x"})
        gate.set()

    threading.Thread(target=from_thread).start()
    gate.wait(2)
    await d.drain(5)
    import asyncio
    for _ in range(50):
        if 10 in seen:
            break
        await asyncio.sleep(0.01)
    await d.stop()
    assert sorted(seen) == [1, 2, 10]


def test_no_targets_means_no_queue():
    d = WebhookDispatcher()
    assert d.enqueue({"id": 1, "event": "x"}) is False


def test_split_env_webhooks(monkeypatch):
    from stack_kit import BridgeConfig, webhooks_out_from_env

    monkeypatch.setenv("WEBHOOKS_OUT", "https://a.example/h|s1")
    monkeypatch.setenv("WEBHOOKS_OUT_URL", "https://n8n.example/webhook/x")
    monkeypatch.setenv("WEBHOOKS_OUT_SECRET", "split-secret-1")
    monkeypatch.setenv("WEBHOOKS_OUT_URL_3", "http://c.example/")
    monkeypatch.setenv("WEBHOOKS_OUT_SECRET_3", "split-secret-3")
    t = webhooks_out_from_env()
    assert [(x.url, x.secret) for x in t] == [
        ("https://a.example/h", "s1"),
        ("https://n8n.example/webhook/x", "split-secret-1"),
        ("http://c.example/", "split-secret-3"),
    ]
    assert len(BridgeConfig.from_env().webhooks_out) == 3
    monkeypatch.setenv("WEBHOOKS_OUT_URL_2", "http://b.example/")
    with pytest.raises(ValueError, match="WEBHOOKS_OUT_SECRET_2"):
        webhooks_out_from_env()
    assert webhooks_out_from_env({}) == []


def test_same_target_from_both_forms_is_deduplicated(monkeypatch):
    from stack_kit import webhooks_out_from_env

    monkeypatch.setenv("WEBHOOKS_OUT", "https://n8n.example/x|sec-123456")
    monkeypatch.setenv("WEBHOOKS_OUT_URL", "https://n8n.example/x")
    monkeypatch.setenv("WEBHOOKS_OUT_SECRET", "sec-123456")
    assert len(webhooks_out_from_env()) == 1
