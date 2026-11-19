---
name: add-bridge
description: Connect this process to another stack's bridge (BRIDGES or BRIDGE_<NAME>_URL/_TOKEN) and call its tools with the Bridges client. Use when a stack must call tools of another stack or of the same process.
---

# Köprü ekle

Ortam (ikisi birleşir, aynı adda parçalı kazanır):

```bash
BRIDGES='mt5=http://mt5-trader:8080|<token>,ai=local'
BRIDGE_MT5_URL=http://mt5-trader:8080      # Komuta: valueFrom.service ... property: url
BRIDGE_MT5_TOKEN=<token>                   # Komuta: valueFrom.secret
```

Kontrol (token yazdırmaz):

```bash
BRIDGE_MT5_URL=http://mt5-trader:8080 BRIDGE_MT5_TOKEN=xxxxxxxxxxxx .venv/bin/python -m stack_kit doctor
# [ok] BRIDGES (+ BRIDGE_<NAME>_URL/_TOKEN): 1
#        - mt5 = http://mt5-trader:8080, token set
```

Uzak bir köprünün araçlarını listele / çağır:

```bash
BRIDGE_TOKEN=<uzak token> .venv/bin/python -m stack_kit tools --url http://127.0.0.1:18765
BRIDGE_TOKEN=<uzak token> .venv/bin/python -m stack_kit call hello.greet '{"name":"Ada"}' --url http://127.0.0.1:18765
```

Kodda:

```python
from stack_kit import Bridges
bridges = Bridges.from_env()
r = await bridges.call("mt5.buy", {"symbol": "XAUUSD", "lot": 0.01})
if r.get("needs_confirmation"):          # önizlemeyi insana göster, onaylarsa:
    r = await bridges.call("mt5.buy", {"symbol": "XAUUSD", "lot": 0.01}, confirm_id=r["confirm_id"])
```

Ağ hataları sonuç döner (`timeout`, `unreachable`, `remote_error`); aynı araç adı iki köprüde varsa `BridgeError(name_conflict)`. Test kalıbı: `tests/test_bridges.py` (`httpx.ASGITransport(app=create_app(...))`).

Yüzeyler kapalı olabilir (köprü kapısı; kapalı = 404). Kontrol ve açma:

```bash
.venv/bin/python -m stack_kit gate status
.venv/bin/python -m stack_kit gate enable bridge
```

