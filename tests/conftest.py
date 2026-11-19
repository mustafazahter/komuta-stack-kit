import pytest
from fastapi.testclient import TestClient

from stack_kit import BridgeConfig, Stack, ToolError, create_app

TOKEN = "test-token-0123456789abcdef"
ENV_VARS = [
    "BRIDGE_TOKEN", "HOOK_SECRET", "WEBHOOKS_OUT", "BRIDGES", "PLUGINS_DIR", "HTTP_HOST", "HTTP_PORT",
    "BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP", "TELEGRAM_BOT_TOKEN", "ALLOWED_CHAT_IDS", "STACK_MODULES",
    "STACK_NAME", "STACK_VERSION", "TOOL_TIMEOUT",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    import os

    for var in list(os.environ):
        if var in ENV_VARS or var.startswith(("BRIDGE_", "WEBHOOKS_OUT")):
            monkeypatch.delenv(var, raising=False)


@pytest.fixture
def anyio_backend():
    return "asyncio"


def build_demo_stack(name: str = "demo") -> Stack:
    stack = Stack(name, "1.2.3", events=["order.opened"])

    @stack.tool("demo.echo", "Echo back", scope="read")
    def echo(text: str, times: int = 1) -> dict:
        return {"text": text * times}

    @stack.tool("demo.add", "Add numbers")
    async def add(a: float, b: float = 0) -> float:
        return a + b

    @stack.tool("demo.buy", "Buy something", confirm=True, scope="trade")
    def buy(symbol: str, lot: float = 0.1) -> dict:
        stack.emit("order.opened", {"symbol": symbol, "lot": lot})
        return {"bought": symbol, "lot": lot}

    @stack.tool("demo.fail", "Raises a ToolError")
    def fail() -> None:
        raise ToolError("market closed", code="market_closed")

    @stack.tool("demo.crash", "Raises an unexpected error")
    def crash() -> None:
        raise RuntimeError("db password=hunter2-secret at /srv/app")

    return stack


@pytest.fixture
def stack():
    return build_demo_stack()


@pytest.fixture
def config():
    return BridgeConfig(token=TOKEN, hook_secret="hook-secret-abcdef")


@pytest.fixture
def client(stack, config):
    app = create_app(stack, config=config, load_plugins=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth():
    return {"Authorization": f"Bearer {TOKEN}"}
