"""Tek dosyalık örnek stack / single-file example stack.

    BRIDGE_TOKEN=dev-token-change-me-0123456789 python examples/hello_stack.py

Then: curl -s localhost:8080/health
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run from a checkout without installing

from stack_kit import ToolError, configure, emit, hook, run, tool

configure(name="hello", version="0.1.0", events=["greeting.sent"])


@tool("hello.greet", "Birini selamlar / Greets someone")
def greet(name: str, excited: bool = False) -> dict:
    text = f"Merhaba {name}" + ("!" if excited else ".")
    emit("greeting.sent", {"name": name})
    return {"text": text}


@tool("hello.transfer", "Puan aktarır (onay ister) / Moves points (needs confirmation)",
      confirm=True, scope="trade")
async def transfer(to: str, points: int) -> dict:
    if points <= 0:
        raise ToolError("points must be positive", code="invalid_args")
    return {"to": to, "points": points, "status": "done"}


@hook("ping")
def ping(req):
    return {"received": req.json()}


if __name__ == "__main__":
    run(dotenv=None)
