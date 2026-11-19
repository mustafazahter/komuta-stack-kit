---
name: add-tool
description: Add a @tool to a plugin or example in this kit repo and test it over the CLI and HTTP. Use when adding a callable tool (bridge + MCP) here.
---

# Araç ekle

```python
from stack_kit import ToolError, tool

@tool("ornek.topla", "İki sayıyı toplar", scope="read")          # para/durum değiştiriyorsa confirm=True
def topla(a: float, b: float = 0) -> float:
    return a + b
```

- Ad `<stack>.<eylem>`, küçük harf (`^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$`); MCP adı `ornek_topla`.
- Parametre tipleri şemayı belirler; `_` ile başlayan parametre adı yasak. Kullanıcıya hata: `raise ToolError("mesaj", code="kod")`.
- `scope`: `read` | `trade` | `admin`.

Dene:

```bash
.venv/bin/python -m stack_kit tools
.venv/bin/python -m stack_kit call ornek.topla '{"a": 2, "b": 3}'
```

Test (bu repoda `tests/` altına):

```python
import pytest
from stack_kit import Stack

@pytest.mark.anyio
async def test_topla():
    s = Stack("t")
    s.add_tool(lambda a, b=0: a + b, "ornek.topla")
    assert (await s.call("ornek.topla", {"a": 2, "b": 3}))["result"] == 5
```

```bash
.venv/bin/python -m pytest -q
```
