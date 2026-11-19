import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient

from stack_kit import BridgeConfig, Stack, ToolError, create_app, hook_signature, sign, verify_hook_signature

from .conftest import TOKEN

SECRET = "hook-secret-abcdef"


@pytest.fixture
def hook_client():
    stack = Stack("h")
    got = []

    @stack.hook("tv")
    def tv(req):
        got.append((req.via, req.json()))
        stack.emit("signal.received", req.json())
        return {"accepted": True}

    @stack.hook("tv-body", body_secret_field="secret")
    async def tv_body(req):
        got.append((req.via, req.json()))
        return "ok"

    @stack.hook("bad")
    def bad(req):
        raise ToolError("unsupported payload", code="bad_payload")

    @stack.hook("slow")
    async def slow(req):
        await asyncio.sleep(2)

    app = create_app(stack, config=BridgeConfig(token=TOKEN, hook_secret=SECRET, hook_timeout=0.1,
                                                hook_max_body=1000, auth_fail_limit=50),
                     load_plugins=False)
    with TestClient(app) as c:
        c.got = got  # type: ignore[attr-defined]
        c.stack = stack  # type: ignore[attr-defined]
        yield c


def test_hmac_signature(hook_client):
    body = json.dumps({"action": "buy"}).encode()
    r = hook_client.post("/hook/tv", content=body, headers={"X-Signature": hook_signature(SECRET, body)})
    assert r.status_code == 200 and r.json() == {"ok": True, "result": {"accepted": True}}
    assert hook_client.got[-1] == ("signature", {"action": "buy"})
    assert hook_client.stack.event_log.since(0)[-1]["event"] == "signal.received"


def test_bad_or_missing_signature(hook_client):
    body = b'{"action":"buy"}'
    assert hook_client.post("/hook/tv", content=body).status_code == 401
    r = hook_client.post("/hook/tv", content=body, headers={"X-Signature": "sha256=" + "0" * 64})
    assert r.status_code == 401
    tampered = hook_signature(SECRET, body)
    r = hook_client.post("/hook/tv", content=b'{"action":"sell"}', headers={"X-Signature": tampered})
    assert r.status_code == 401


def test_bearer_token(hook_client):
    r = hook_client.post("/hook/tv", json={"a": 1}, headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200 and hook_client.got[-1][0] == "token"


def test_stack_signature_from_other_stack(hook_client):
    body = b'{"from":"other"}'
    ts = str(int(time.time()))
    r = hook_client.post("/hook/tv", content=body,
                         headers={"X-Stack-Timestamp": ts, "X-Stack-Signature": sign(SECRET, ts, body)})
    assert r.status_code == 200 and hook_client.got[-1][0] == "stack-signature"
    old = str(int(time.time()) - 3600)
    r = hook_client.post("/hook/tv", content=body,
                         headers={"X-Stack-Timestamp": old, "X-Stack-Signature": sign(SECRET, old, body)})
    assert r.status_code == 401


def test_body_secret_opt_in(hook_client):
    r = hook_client.post("/hook/tv-body", json={"secret": SECRET, "ticker": "XAUUSD"})
    assert r.status_code == 200
    assert hook_client.got[-1] == ("body-secret", {"ticker": "XAUUSD"})  # secret removed
    assert hook_client.post("/hook/tv-body", json={"secret": "wrong", "ticker": "X"}).status_code == 401
    # hooks without the opt-in never accept a body secret
    assert hook_client.post("/hook/tv", json={"secret": SECRET}).status_code == 401


def test_unknown_hook_after_auth(hook_client):
    assert hook_client.post("/hook/nope", content=b"{}").status_code == 401  # do not reveal hook names
    r = hook_client.post("/hook/nope", content=b"{}", headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 404


def test_limits_and_errors(hook_client):
    auth = {"Authorization": f"Bearer {TOKEN}"}
    r = hook_client.post("/hook/tv", content=b"x" * 2000, headers=auth)
    assert r.status_code == 413
    r = hook_client.post("/hook/slow", content=b"{}", headers=auth)
    assert r.status_code == 504 and r.json()["error"]["code"] == "timeout"
    r = hook_client.post("/hook/bad", content=b"{}", headers=auth)
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_payload"
    r = hook_client.post("/hook/tv", content=b"not json", headers=auth)
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_request"


def test_verify_hook_signature_helper():
    body = b"abc"
    sig = hook_signature("s3cret", body)
    assert verify_hook_signature("s3cret", body, sig)
    assert verify_hook_signature("s3cret", body, sig.split("=", 1)[1])  # bare hex accepted
    assert not verify_hook_signature("other", body, sig)
    assert not verify_hook_signature("s3cret", body, None)
