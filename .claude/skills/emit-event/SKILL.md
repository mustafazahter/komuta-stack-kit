---
name: emit-event
description: Emit a stack event, deliver it to WEBHOOKS_OUT with signatures and verify it end to end with the example receiver. Use when something should notify n8n or another system.
---

# Olay yayınla

```python
from stack_kit import configure, emit

configure(events=["ornek.done"])                 # manifestte ilan (isteğe bağlı; emit de ekler)
emit("ornek.done", {"id": 42})                    # araç içinden de, iş parçacığından da güvenli
```

Ad: `^[a-z0-9][a-z0-9_.-]{0,99}$`. Hedefler: `WEBHOOKS_OUT='url|secret,...'` veya `WEBHOOKS_OUT_URL` + `WEBHOOKS_OUT_SECRET` (`_2`..`_9`).

Uçtan uca dene:

```bash
RECEIVER_SECRET=whsec-change-me .venv/bin/python examples/webhook_receiver.py &
BRIDGE_TOKEN=dev-token-change-me-0123456789 HTTP_HOST=127.0.0.1 HTTP_PORT=18765 \
WEBHOOKS_OUT='http://127.0.0.1:9000/events|whsec-change-me' .venv/bin/python examples/hello_stack.py &
curl -s -X POST http://127.0.0.1:18765/bridge/call/hello.greet -H "Authorization: Bearer dev-token-change-me-0123456789" \
  -H 'Content-Type: application/json' -d '{"args":{"name":"Ada"}}'
# alıcı: verified greeting.sent #1: {'name': 'Ada'}
curl -s -H "Authorization: Bearer dev-token-change-me-0123456789" "http://127.0.0.1:18765/bridge/events?since=0"
```

Alıcı tarafında doğrulama: `stack_kit.verify_signature(secret, ham_gövde, ts, imza)` veya `docs/RECIPES.md` §5. Test kalıbı: `tests/test_webhooks.py`.
