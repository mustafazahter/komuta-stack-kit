"""Example stack with the admin UI (/ui), settings and write-only secrets.

    UI_AUTH=password UI_PASSWORD=change-me-please BRIDGE_TOKEN=dev-token-change-me-0123456789 \
    DATA_DIR=/tmp/ui-demo-data python examples/ui_stack.py
    # open http://127.0.0.1:8080/ui/
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn

from stack_kit import configure, create_app, emit, env_int, env_str, load_dotenv, tool
from stack_kit.ui import Setting, mount_ui, secret_store, secrets_router, settings_router, settings_store

load_dotenv()
stack = configure(name="demo", version="0.2.0")

settings = settings_store([
    Setting("DEFAULT_SYMBOL", "str", default="XAUUSD", description="Komutlarda sembol verilmezse"),
    Setting("MAX_LOT", "float", default=0.1, min=0.01, max=5, description="Tek emirde en fazla lot"),
    Setting("MODE", "choice", default="demo", choices=["demo", "dry"], description="Çalışma modu"),
    Setting("CONFIRM_TRADES", "bool", default=True, description="İşlemler Telegram'da onay istesin"),
])
secrets = secret_store()


@tool("demo.ping", "Bağlantıyı dener")
def ping() -> dict:
    emit("demo.pinged", {"symbol": settings.get("DEFAULT_SYMBOL")})
    return {"pong": True, "has_llm_key": secrets.has("LLM_API_KEY")}


@tool("demo.buy", "Örnek alış (onay ister)", confirm=True, scope="trade")
def buy(lot: float = 0.01) -> dict:
    return {"bought": settings.get("DEFAULT_SYMBOL"), "lot": min(lot, settings.get("MAX_LOT"))}


app = create_app(stack)
mount_ui(app, stack, title="Demo stack", api_router=[
    settings_router(settings),
    secrets_router(secrets, ["TELEGRAM_BOT_TOKEN", "LLM_API_KEY"]),
])

if __name__ == "__main__":
    uvicorn.run(app, host=env_str("HTTP_HOST", "127.0.0.1"), port=env_int("HTTP_PORT", 8080))
