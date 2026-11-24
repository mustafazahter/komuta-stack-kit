---
name: emit-event
description: Emit a stack event, deliver it to WEBHOOKS_OUT with signatures and verify it end to end with the example receiver. Use when something should notify n8n or another system.
---

# Emit an event

```python
from stack_kit import configure, emit

configure(events=["example.done"])               # declared in the manifest (optional; emit adds it too)
emit("example.done", {"id": 42})                  # safe from inside a tool and from a thread
```

Name: `^[a-z0-9][a-z0-9_.-]{0,99}$`. Targets: `WEBHOOKS_OUT='url|secret,...'` or `WEBHOOKS_OUT_URL` + `WEBHOOKS_OUT_SECRET` (`_2`..`_9`).

Try it end to end:

```bash
RECEIVER_SECRET=whsec-change-me .venv/bin/python examples/webhook_receiver.py &
BRIDGE_TOKEN=dev-token-change-me-0123456789 HTTP_HOST=127.0.0.1 HTTP_PORT=18765 \
WEBHOOKS_OUT='http://127.0.0.1:9000/events|whsec-change-me' .venv/bin/python examples/hello_stack.py &
curl -s -X POST http://127.0.0.1:18765/bridge/call/hello.greet -H "Authorization: Bearer dev-token-change-me-0123456789" \
  -H 'Content-Type: application/json' -d '{"args":{"name":"Ada"}}'
# receiver: verified greeting.sent #1: {'name': 'Ada'}
curl -s -H "Authorization: Bearer dev-token-change-me-0123456789" "http://127.0.0.1:18765/bridge/events?since=0"
```

Verification on the receiving side: `stack_kit.verify_signature(secret, raw_body, ts, signature)` or `docs/RECIPES.md` §5. Test pattern: `tests/test_webhooks.py`.
