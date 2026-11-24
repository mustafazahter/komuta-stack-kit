---
name: add-hook
description: Add an incoming webhook (@hook) and test it with an HMAC-signed curl request. Use for TradingView, n8n or any service that POSTs to /hook/<name>.
---

# Add an incoming webhook

```python
from stack_kit import ToolError, emit, hook

@hook("example")                                 # sources that cannot send headers, such as TradingView: body_secret_field="secret"
def example(req):                                # req.json(), req.body, req.headers, req.via
    data = req.json()
    if not isinstance(data, dict):
        raise ToolError("JSON object expected", code="bad_payload")
    emit("example.received", data)
    return {"accepted": True}
```

Authentication: `X-Signature: sha256=<hmac(HOOK_SECRET, raw body)>` or `Authorization: Bearer <BRIDGE_TOKEN>`. Body limit 256 KiB, timeout 10 s.

Try it by hand (if you put the hook under `examples/plugins/`):

```bash
BRIDGE_TOKEN=dev-token-change-me-0123456789 HOOK_SECRET=hook-secret-change-me HTTP_HOST=127.0.0.1 HTTP_PORT=18765 \
PLUGINS_DIR=examples/plugins .venv/bin/python examples/hello_stack.py &

BODY='{"hello":"world"}'
SIG=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac 'hook-secret-change-me' | sed 's/^.* //')
curl -s -X POST http://127.0.0.1:18765/hook/ping -H "X-Signature: sha256=$SIG" -H 'Content-Type: application/json' -d "$BODY"
# {"ok":true,"result":{"received":{"hello":"world"}}}
```

Test pattern: `tests/test_hooks.py` (sign with `hook_signature(SECRET, body)`, POST with `TestClient`).
