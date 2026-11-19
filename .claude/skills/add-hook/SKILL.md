---
name: add-hook
description: Add an incoming webhook (@hook) and test it with an HMAC-signed curl request. Use for TradingView, n8n or any service that POSTs to /hook/<name>.
---

# Gelen webhook ekle

```python
from stack_kit import ToolError, emit, hook

@hook("ornek")                                   # TradingView gibi başlık atamayanlar: body_secret_field="secret"
def ornek(req):                                  # req.json(), req.body, req.headers, req.via
    data = req.json()
    if not isinstance(data, dict):
        raise ToolError("JSON nesne bekleniyor", code="bad_payload")
    emit("ornek.received", data)
    return {"accepted": True}
```

Kimlik: `X-Signature: sha256=<hmac(HOOK_SECRET, ham gövde)>` veya `Authorization: Bearer <BRIDGE_TOKEN>`. Gövde 256 KiB, süre 10 sn.

Elle dene (hook'u `examples/plugins/` altına koyduysan):

```bash
BRIDGE_TOKEN=dev-token-change-me-0123456789 HOOK_SECRET=hook-secret-change-me HTTP_HOST=127.0.0.1 HTTP_PORT=18765 \
PLUGINS_DIR=examples/plugins .venv/bin/python examples/hello_stack.py &

BODY='{"hello":"world"}'
SIG=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac 'hook-secret-change-me' | sed 's/^.* //')
curl -s -X POST http://127.0.0.1:18765/hook/ping -H "X-Signature: sha256=$SIG" -H 'Content-Type: application/json' -d "$BODY"
# {"ok":true,"result":{"received":{"hello":"world"}}}
```

Test kalıbı: `tests/test_hooks.py` (`hook_signature(SECRET, body)` ile imzala, `TestClient` ile POST et).
