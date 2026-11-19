<div align="center">

# 🧩 komuta-stack-kit

**The shared bridge of Komuta stacks.**
Write a Python function, add `@tool`: it becomes an HTTP bridge endpoint, an MCP tool, a webhook target, a Telegram command and a tool other stacks can call.

[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP-6E56CF)](docs/PROTOCOL.md)
[![Protocol](https://img.shields.io/badge/bridge%20protocol-v1-0A7EA4)](docs/PROTOCOL.md)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Türkçe](README.md) · [API](docs/API.md) · [Protocol](docs/PROTOCOL.md) · [Security](docs/SECURITY.md) · [Recipes](docs/RECIPES.md)

</div>

> The detailed documentation (API, protocol, security, recipes) is written in Turkish; code, identifiers, commands and examples are in English and readable on their own.

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Your first tool in one file](#your-first-tool-in-one-file)
- [Plugins](#plugins)
- [Confirmation flow](#confirmation-flow)
- [Webhooks, events and bridges](#webhooks-events-and-bridges)
- [Telegram](#telegram)
- [Admin UI](#admin-ui)
- [CLI](#cli)
- [Vendoring into a stack repo](#vendoring-into-a-stack-repo)
- [FAQ](#faq)

## Features

| | |
|---|---|
| 🛠️ Tool registry | `@tool("weather.convert", "...")`, JSON schema from type hints, sync or async. |
| 🔌 Plugin loader | `plugins/*.py` loaded at startup; a broken plugin never crashes the app and shows up in the manifest. |
| 🌉 HTTP bridge | `/health`, `/bridge/manifest`, `/bridge/call/{name}`, `/bridge/events`, `/hook/{name}`; bearer token compared in constant time, rate limit on auth failures, body size limits. |
| 🤖 MCP server | `POST /mcp`, Streamable HTTP, JSON-RPC 2.0 (initialize, ping, tools/list, tools/call, batches). |
| ✅ Confirmations | `confirm=True` tools return a preview plus a single-use `confirm_id` bound to the arguments (120 s). Always two steps on MCP. |
| 📣 Events | `emit("order.opened", data)` → in-memory ring buffer + signed webhooks with 5 attempts and exponential backoff. |
| 🔗 Bridges client | `Bridges.from_env()` calls tools of other stacks, or of the same process (`local`). |
| 💬 Telegram | Long polling over httpx, allow-list, `@command`, automatic `/help` and `/id`, inline confirm buttons. |
| 🩺 CLI | `python -m stack_kit tools | call | doctor | new-plugin`; `doctor` never prints secrets. |

Dependencies: **fastapi, uvicorn, httpx, pydantic>=2** only (plus optional `cryptography` via `[ui]` for the admin UI's Komuta mode).

## Architecture

```mermaid
flowchart LR
    CL[Claude / MCP client] -- "POST /mcp" --> APP[create_app · FastAPI]
    N8N[n8n] -- "POST /bridge/call/{name}" --> APP
    TV[TradingView] -- "POST /hook/{name}" --> APP
    TG[Telegram] <-- "long polling" --> BOT[TelegramBot]
    PL[plugins/*.py] -- "@tool @hook @command" --> REG[(Stack registry)]
    APP --> REG
    BOT --> REG
    REG -- "emit()" --> EV[EventLog + WebhookDispatcher]
    EV -- "signed POST" --> RX[webhook receivers]
    BR[Bridges] -- "Bearer" --> OTHER[another stack, protocol v1]
```

## Quick start

```bash
cd stack-kit
uv venv --python 3.12
uv pip install -e ".[dev]"
.venv/bin/python -m pytest

BRIDGE_TOKEN=dev-token-change-me-0123456789 .venv/bin/python examples/hello_stack.py
```

In another terminal:

```bash
curl -s localhost:8080/health
# {"ok":true,"stack":"hello","version":"0.1.0"}

curl -s -X POST localhost:8080/bridge/call/hello.greet \
  -H "Authorization: Bearer dev-token-change-me-0123456789" \
  -H 'Content-Type: application/json' -d '{"args":{"name":"Ada"}}'
# {"ok":true,"result":{"text":"Merhaba Ada."}}
```

Without `BRIDGE_TOKEN` a random token is generated and logged **once**. Always set it in production.

## Your first tool in one file

```python
from stack_kit import ToolError, configure, run, tool

configure(name="weather", version="0.1.0")


@tool("weather.convert", "Celsius to Fahrenheit")
def convert(celsius: float) -> dict:
    return {"fahrenheit": celsius * 9 / 5 + 32}


@tool("weather.clear_alerts", "Deletes all alerts", confirm=True, scope="admin")
async def clear_alerts(city: str) -> str:
    if not city:
        raise ToolError("city is required", code="invalid_args")
    return f"alerts of {city} deleted"


if __name__ == "__main__":
    run()
```

`weather.convert` is now available as `POST /bridge/call/weather.convert`, as the MCP tool `weather_convert`, and through `Bridges.call("weather.convert", ...)` from other stacks.

## Plugins

```bash
.venv/bin/python -m stack_kit new-plugin hello2      # creates plugins/hello2.py
.venv/bin/python -m stack_kit tools
.venv/bin/python -m stack_kit call hello2.hello '{"who": "Ada"}'
```

Files starting with `_` are skipped. A failing plugin is logged, listed in `plugin_errors` of the manifest, and the tools it registered before failing are removed.

## Confirmation flow

1. First call → `{"ok": false, "needs_confirmation": true, "confirm_id": "cf_...", "preview": ..., "expires_in": 120}`. Nothing runs.
2. Same arguments + `confirm_id` → the tool runs. The id is single-use (even a failed attempt burns it) and bound to tool name + argument digest.
3. HTTP shortcut `"confirmed": true` for trusted automation; disable with `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true`. **No shortcut on MCP.**

## Webhooks, events and bridges

```bash
HOOK_SECRET=...                                   # X-Signature: sha256=<hmac(HOOK_SECRET, body)>
WEBHOOKS_OUT='https://n8n.example/webhook/x|whsec'
BRIDGES='mt5=http://mt5-trader:8080|<token>,ai=local'
# Split form for Komuta (no env interpolation); merged with the above, split form wins:
WEBHOOKS_OUT_URL=https://n8n.example/webhook/x    WEBHOOKS_OUT_SECRET=whsec       # _2 .. _9 for more
BRIDGE_MT5_URL=http://mt5-trader:8080             BRIDGE_MT5_TOKEN=<token>        # BRIDGE_<NAME>_URL=local too
```

Outgoing webhooks carry `X-Stack-Event`, `X-Stack-Timestamp` and `X-Stack-Signature: sha256=<hmac(secret, timestamp + "." + body)>`; verify them with `stack_kit.verify_signature(...)` or the standalone code in [RECIPES.md §5](docs/RECIPES.md#5-giden-webhook-imzasını-doğrulama).

## Telegram

```python
from stack_kit import get_stack
from stack_kit.telegram import TelegramBot, command

@command("price", help="/price XAUUSD")
async def price(ctx):
    r = await ctx.run_tool("mt5.price", {"symbol": ctx.args[0]})   # confirm buttons when needed
    return str(r.get("result"))

bot = TelegramBot()                         # TELEGRAM_BOT_TOKEN, ALLOWED_CHAT_IDS
get_stack().background(bot.run)
get_stack().on_shutdown(bot.aclose)
```

With an empty `ALLOWED_CHAT_IDS` only `/id` and `/start` answer. The token never reaches the logs.

## Admin UI

Each stack can expose a small admin panel (`/ui`) protected by Komuta sign-in: status, settings, write-only secrets and your own pages. No build step, no external requests; the shared design language (`komuta-ui.css`, `komuta-ui.js`) ships with the kit.

```python
from stack_kit.ui import Setting, mount_ui, secret_store, secrets_router, settings_router, settings_store

settings = settings_store([Setting("MAX_LOT", "float", default=0.1, min=0.01, max=5)])
app = create_app(stack)
mount_ui(app, stack, title="My stack", static_dir="ui",
         api_router=[settings_router(settings), secrets_router(secret_store(), ["LLM_API_KEY"])])
```

- `UI_AUTH=komuta` (default): verifies the `x-komuta-identity` ES256 JWT (kid from the published key set, `iss=komuta-access`, `aud` = your host, `exp`/`nbf`/`sid`); needs `pip install "komuta-stack-kit[ui]"`; set `UI_ALLOWED_HOSTS`.
- `UI_AUTH=password`: self-hosting; `UI_PASSWORD`, signed HttpOnly SameSite=Strict cookie, brute-force limit, CSRF.
- `UI_AUTH=off`: local only, requires `UI_ALLOW_INSECURE=1`.

Without a valid identity the UI is closed (403). On Komuta, exempt `/health`, `/bridge/`, `/mcp`, `/hook/` from sign-in; they keep their own token/HMAC protection. Details: [docs/UI.md](docs/UI.md).

```bash
uv pip install -e ".[ui]"
UI_AUTH=password UI_PASSWORD=change-me-please BRIDGE_TOKEN=dev-token-change-me-0123456789 \
DATA_DIR=/tmp/ui-demo-data .venv/bin/python examples/ui_stack.py      # http://127.0.0.1:8080/ui/
```

## CLI

```bash
.venv/bin/python -m stack_kit tools [--url URL] [--json]
.venv/bin/python -m stack_kit call NAME '{"arg": 1}' [--confirmed | --confirm-id ID] [--url URL]
.venv/bin/python -m stack_kit doctor
.venv/bin/python -m stack_kit new-plugin NAME
```

## Vendoring into a stack repo

```bash
scripts/sync-kit.sh ../mt5-trader            # copies stack_kit/
scripts/sync-kit.sh ../mt5-trader --skills   # also copies skills-shared/* into .claude/skills/
```

Developer skills for Claude Code live in `.claude/skills/` (this repo) and `skills-shared/` (templates for stack repos). See [CLAUDE.md](CLAUDE.md) and [AGENTS.md](AGENTS.md).

## FAQ

- **Can an AI move money through MCP on its own?** Not with `confirm=True` tools: the first call only returns a preview; executing needs a second call with the single-use `_confirm_id`.
- **Sync functions?** Yes, they run in a thread pool.
- **Multiple replicas?** Confirmations and the event buffer are in memory; run stacks that use confirmations as a single replica.

## License

[MIT](LICENSE)
