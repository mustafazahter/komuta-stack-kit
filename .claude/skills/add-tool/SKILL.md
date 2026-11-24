---
name: add-tool
description: Add a @tool to a plugin or example in this kit repo and test it over the CLI and HTTP. Use when adding a callable tool (bridge + MCP) here.
---

# Add a tool

```python
from stack_kit import ToolError, tool

@tool("example.add", "Adds two numbers", scope="read")          # confirm=True if it moves money / changes state
def add(a: float, b: float = 0) -> float:
    return a + b
```

- Name is `<stack>.<action>`, lower case (`^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$`); the MCP name is `example_add`.
- Parameter types define the schema; parameter names starting with `_` are forbidden. Error shown to the user: `raise ToolError("message", code="code")`.
- `scope`: `read` | `trade` | `admin`.

Try it:

```bash
.venv/bin/python -m stack_kit tools
.venv/bin/python -m stack_kit call example.add '{"a": 2, "b": 3}'
```

Test (under `tests/` in this repo):

```python
import pytest
from stack_kit import Stack

@pytest.mark.anyio
async def test_add():
    s = Stack("t")
    s.add_tool(lambda a, b=0: a + b, "example.add")
    assert (await s.call("example.add", {"a": 2, "b": 3}))["result"] == 5
```

```bash
.venv/bin/python -m pytest -q
```
