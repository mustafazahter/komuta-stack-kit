---
name: add-bridge
description: Connect this process to another stack's bridge (BRIDGES or BRIDGE_<NAME>_URL/_TOKEN) and call its tools with the Bridges client. Use when a stack must call tools of another stack or of the same process.
---

# Add a bridge

Environment (the two forms merge; on the same name the split form wins):

```bash
BRIDGES='mt5=http://mt5-trader:8080|<token>,ai=local'
BRIDGE_MT5_URL=http://mt5-trader:8080      # Komuta: valueFrom.service ... property: url
BRIDGE_MT5_TOKEN=<token>                   # Komuta: valueFrom.secret
```

Check (prints no token):

```bash
BRIDGE_MT5_URL=http://mt5-trader:8080 BRIDGE_MT5_TOKEN=xxxxxxxxxxxx .venv/bin/python -m stack_kit doctor
# [ok] BRIDGES (+ BRIDGE_<NAME>_URL/_TOKEN): 1
#        - mt5 = http://mt5-trader:8080, token set
```

List / call the tools of a remote bridge:

```bash
BRIDGE_TOKEN=<remote token> .venv/bin/python -m stack_kit tools --url http://127.0.0.1:18765
BRIDGE_TOKEN=<remote token> .venv/bin/python -m stack_kit call hello.greet '{"name":"Ada"}' --url http://127.0.0.1:18765
```

In code:

```python
from stack_kit import Bridges
bridges = Bridges.from_env()
r = await bridges.call("mt5.buy", {"symbol": "XAUUSD", "lot": 0.01})
if r.get("needs_confirmation"):          # show the preview to a human; if approved:
    r = await bridges.call("mt5.buy", {"symbol": "XAUUSD", "lot": 0.01}, confirm_id=r["confirm_id"])
```

Network errors come back as results (`timeout`, `unreachable`, `remote_error`); if the same tool name exists on two bridges, `BridgeError(name_conflict)` is raised. Test pattern: `tests/test_bridges.py` (`httpx.ASGITransport(app=create_app(...))`).

Surfaces may be closed (bridge gate; closed = 404). Check and open:

```bash
.venv/bin/python -m stack_kit gate status
.venv/bin/python -m stack_kit gate enable bridge
```

