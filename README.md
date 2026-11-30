<div align="center">

<img src="assets/komuta-stack-banner.svg" alt="Komuta Stack" width="100%">

# komuta-stack-kit

**The developer kit that fits any project into a common [Komuta](https://komuta.io) stack.**
Write a Python function, add `@tool`: the project's capability becomes a tool callable over an HTTP bridge, an MCP server and from other stacks. Whatever field your project is in, the same small core is enough.

[![Komuta Stack](https://img.shields.io/badge/Komuta-Stack-0A7EA4)](https://komuta.io/docs/stacks/stacks)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP-6E56CF)](docs/PROTOCOL.md#post-mcp--mcp-streamable-http-json-rpc-20)
[![Bridge protocol v1](https://img.shields.io/badge/bridge%20protocol-v1-0A7EA4)](docs/PROTOCOL.md)
[![Tests](https://img.shields.io/badge/tests-pytest-success)](tests/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

English · [Türkçe](README.tr.md) · [API](docs/API.md) · [Protocol](docs/PROTOCOL.md) · [Security](docs/SECURITY.md) · [Recipes](docs/RECIPES.md)

</div>

---

## Contents

- [What it does](#what-it-does)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Write your first tool in one file](#write-your-first-tool-in-one-file)
- [Turn an existing project into a stack](#turn-an-existing-project-into-a-stack)
- [Write a plugin](#write-a-plugin)
- [Confirmation flow: irreversible work waits for approval](#confirmation-flow)
- [Connect stacks to each other](#connect-stacks-to-each-other)
- [Bridge gate](#bridge-gate)
- [CLI](#cli)
- [Settings](#settings)
- [Optional modules](#optional-modules)
  - [Events and webhooks](#events-and-webhooks)
  - [Channel module](#channel-module-for-stacks-that-need-a-chat-channel)
  - [Admin panel (`stack_ui`)](#admin-panel-stack_ui)
- [Add it to a stack repo (vendor)](#add-it-to-a-stack-repo-vendor)
- [Developer skill pack (Claude Code)](#developer-skill-pack-claude-code)
- [Tests](#tests)
- [FAQ](#faq)
- [License](#license)

## What it does

The kit's goal is to offer a **schema**: analyse a project and fit it into a common stack shape. The core holds what suits every project; channels, bots and notifications come as optional modules for the projects that use them.

| Core | In short |
|---|---|
| **Tool registry** | `@tool("weather.now", "...")`: JSON schema from type hints, sync or async function. |
| **Plugin loader** | `plugins/*.py` load at startup; a broken plugin never crashes the app and shows up in the manifest. |
| **HTTP bridge** | `/health`, `/bridge/manifest`, `/bridge/call/{name}`, `/bridge/events`: bearer token, constant-time comparison, rate limit, body limit. |
| **MCP server** | `POST /mcp` (Streamable HTTP, JSON-RPC 2.0): Claude and other MCP clients see your tools directly. |
| **Confirmation flow** | `confirm=True` tools return a preview plus a single-use `confirm_id` first, then run. Always two steps over MCP. |
| **Bridges client** | `Bridges.from_env()` calls tools of other stacks, or of the same process (`local`). |
| **Bridge gate** | `/bridge`, `/mcp`, `/hook` switch on and off separately; a closed surface answers 404. |
| **CLI** | `python -m stack_kit tools \| call \| doctor \| new-plugin \| gate`: `doctor` never prints secrets. |

Dependencies are only **fastapi, uvicorn, httpx, pydantic>=2**. The admin panel is optional: a separate package, [**komuta-stack-ui**](#admin-panel-stack_ui) (`stack_ui`). Parts for specific needs, such as events/webhooks and a chat channel, live under [optional modules](#optional-modules).

## Architecture

```mermaid
flowchart LR
    subgraph Outside
        CL[Claude / MCP client]
        AUTO[n8n / automation / another service]
    end

    subgraph Stack service
        direction TB
        APP[create_app<br/>FastAPI]
        REG[(Stack<br/>tools · hooks)]
        PL[plugins/*.py]
        CF[ConfirmStore<br/>single-use confirm_id]
        BR[Bridges client]
    end

    OTHER[Another Komuta stack<br/>same protocol v1]

    CL -- "POST /mcp" --> APP
    AUTO -- "POST /bridge/call/{name}" --> APP
    PL -- "@tool" --> REG
    APP --> REG
    REG --> CF
    BR -- "Bearer" --> OTHER
    REG -. "local" .- BR
```

## Quick start

```bash
cd stack-kit
uv venv --python 3.12
uv pip install -e ".[dev]"
.venv/bin/python -m pytest            # everything must be green
```

Run the example stack:

```bash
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

> Without `BRIDGE_TOKEN` the kit generates a random token and writes it to the log **once**. Always set your own in production.

## Write your first tool in one file

`my_stack.py`:

```python
from stack_kit import ToolError, configure, run, tool

configure(name="weather", version="0.1.0")


@tool("weather.convert", "Converts Celsius to Fahrenheit")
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

```bash
BRIDGE_TOKEN=dev-token-change-me-0123456789 .venv/bin/python my_stack.py
```

That is it. `weather.convert` is now available as:

- HTTP: `POST /bridge/call/weather.convert` with body `{"args": {"celsius": 21}}`
- MCP: the `weather_convert` tool (adding it to Claude: [Recipes §3](docs/RECIPES.md#3-add-mcp-to-claude-desktop--claude-code))
- Another stack: `await Bridges.from_env().call("weather.convert", {"celsius": 21})`
- Manifest: `GET /bridge/manifest` (schema: `{"celsius": {"type": "number"}}`, required)

## Turn an existing project into a stack

The kit's real job is to leave the project as it is and give it a common face: you wrap its capabilities as `@tool`s and make it ready for Komuta with a Dockerfile, `/health`, an env/secret split and a `komuta.yaml`.

- **Converter:** the `convert-project-to-stack` skill in the `komuta-stack-spec` repo analyses the project and runs these steps in order; `new-stack-from-template` starts from scratch.
- **Example:** a small stack written with the kit and bridged into km-ai (`examples/ornek-stack/` in the `km-ai` repo).
- Whatever the project's field, the core is enough; projects that need channels or webhooks add them on top.

## Write a plugin

Fork the stack, put a `.py` file into `plugins/`, restart. With the template:

```bash
.venv/bin/python -m stack_kit new-plugin hello     # creates plugins/hello.py
.venv/bin/python -m stack_kit tools                # hello.hello, hello.reset show up
.venv/bin/python -m stack_kit call hello.hello '{"who": "Ada"}'
```

Rules:

- Files starting with `_` are not loaded (for helper modules).
- If a plugin fails the others keep loading; the error goes to the log and to `/bridge/manifest` → `plugin_errors`, and tools it half registered are rolled back.
- Tool names are `<stack>.<action>`, lower case. Over MCP the dot becomes an underscore.

## Confirmation flow

Every irreversible or money-moving tool must have `confirm=True`:

```mermaid
sequenceDiagram
    participant C as Caller (HTTP/MCP)
    participant S as Stack
    C->>S: call orders.cancel {order_no}
    S-->>C: needs_confirmation, preview, confirm_id (120 s, single use)
    Note over C: A human sees the preview and approves
    C->>S: call orders.cancel {same arguments} + confirm_id
    S-->>C: ok, result
```

- `confirm_id` is bound to the tool name plus an argument digest: changed arguments are refused. An expired, used or wrong id is refused.
- Over HTTP a trusted automation can run it in one step with `"confirmed": true`; for confirmed tools with scope `trade`/`admin` this shortcut is **off** by default (two steps are mandatory) and opens only with `BRIDGE_ALLOW_ONESTEP_CONFIRM=1`. Confirmed tools with scope `read` work as before. `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true` switches the shortcut off.
- **Over MCP it is always two steps**: the AI must take the preview step first, then the confirmation step.
- In the optional channel module `ctx.run_tool(...)` shows the preview to the user and asks for approval.

## Connect stacks to each other

```bash
BRIDGES='orders=http://orders-stack:8080|<orders token>,ai=local'
# On Komuta use the split form (one value per variable); it merges with BRIDGES and wins on the same name:
BRIDGE_ORDERS_URL=http://orders-stack:8080
BRIDGE_ORDERS_TOKEN=<orders token>
```

```python
from stack_kit import Bridges

bridges = Bridges.from_env()
print(await bridges.tools())                       # tools of every bridge
r = await bridges.call("orders.status", {"no": "1042"})
```

A remote manifest is cached for 60 s; if two bridges offer the same tool name you get an explicit `name_conflict` error.

## Bridge gate

`/bridge/*`, `/mcp`, `/hook/*` can be closed separately; a closed surface answers 404. By default all are open.

```bash
python -m stack_kit gate status
python -m stack_kit gate disable mcp
python -m stack_kit gate rotate          # new bridge token: shown once, only its digest is stored
```

Details: [API.md §8b](docs/API.md#8b-bridge-gate-bridgegate).

## CLI

```bash
.venv/bin/python -m stack_kit tools                       # local tools (STACK_MODULES + plugins/)
.venv/bin/python -m stack_kit call hello.greet '{"name":"Ada"}' --module examples.hello_stack
.venv/bin/python -m stack_kit tools --url http://127.0.0.1:8080      # remote (BRIDGE_TOKEN env)
.venv/bin/python -m stack_kit doctor                      # environment + plugin state, prints no secrets
.venv/bin/python -m stack_kit new-plugin name
```

## Settings

Full table: [API.md §13](docs/API.md#13-environment-variables). The most important ones of the core:

| Variable | Default | Note |
|---|---|---|
| `BRIDGE_TOKEN` | generated | Every protected endpoint. |
| `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` | `false` | Switches the HTTP `confirmed:true` shortcut off. |
| `BRIDGES` / `BRIDGE_<NAME>_URL` + `_TOKEN` | — | Other stacks. |
| `PLUGINS_DIR` | `plugins` | |
| `HTTP_HOST` / `HTTP_PORT` | `0.0.0.0` / `8080` | |

Settings of the optional modules (`HOOK_SECRET`, `WEBHOOKS_OUT*`, `TELEGRAM_BOT_TOKEN`, `ALLOWED_CHAT_IDS`) are in their own sections.

`run()` reads a `.env` file at startup (if present); a value in the environment wins. Example: [.env.example](.env.example).

## Optional modules

These modules sit next to the core: the kit carries them as ready-made schemas that a stack adds when it needs them.

### Events and webhooks

When a stack must report events outward or receive webhooks from outside:

```python
from stack_kit import emit, hook

@hook("tv", body_secret_field="secret")     # for sources that send the secret in the body
def tv(req):
    data = req.json()
    emit("signal.received", data)            # signed POST to WEBHOOKS_OUT
    return {"accepted": True}
```

- Inbound identity: `X-Signature: sha256=<hmac(HOOK_SECRET, body)>`, a bearer token, another stack's signature or (only on an allowed hook) a secret field in the body.
- Outbound: `X-Stack-Event`, `X-Stack-Timestamp`, `X-Stack-Signature: sha256=<hmac(secret, timestamp + "." + body)>`. On the receiving side use `verify_signature(...)` or [standalone Python/Node code](docs/RECIPES.md#5-verify-an-outgoing-webhook-signature).
- Settings: `HOOK_SECRET` (inbound HMAC), `WEBHOOKS_OUT` / `WEBHOOKS_OUT_URL[_N]` + `_SECRET[_N]` (several targets `_2` ... `_9`; 5 attempts, exponential backoff).

### Channel module (for stacks that need a chat channel)

Some stacks must talk to the user through a chat channel. The kit carries a ready-made channel implementation for that: **Telegram** (`stack_kit.telegram`). Telegram is an example, the kit itself is not tied to any channel: the same pattern applies to other channels (km-ai's WhatsApp, Microsoft Teams, Slack and e-mail channels are written the same way). It provides long polling, an allow-list, `@command`, automatic `/help` `/id` and button confirmations; no telegram library needed.

```python
from stack_kit import get_stack
from stack_kit.telegram import TelegramBot, command

@command("status", help="Look up status: /status 1042")
async def status(ctx):
    r = await ctx.run_tool("orders.status", {"no": ctx.args[0]})
    return str(r.get("result"))

bot = TelegramBot()                        # TELEGRAM_BOT_TOKEN, ALLOWED_CHAT_IDS
get_stack().background(bot.run)            # same process as the HTTP bridge
get_stack().on_shutdown(bot.aclose)
```

With an empty `ALLOWED_CHAT_IDS` the bot only answers `/id` and `/start`: learn your chat id, add it. It waits and carries on after network drops, 409 and 429; the token is never written to any log. Commands live in the `stack.commands` registry; km-ai's `ai_bot/commands.py` is an example of a channel-independent runner.

### Admin panel (`stack_ui`)

If the stack is to be managed from a browser, add the separate package **komuta-stack-ui** (`stack_ui`): sign-in (Komuta identity or password), settings, write-only secrets and the bridge gate (`/bridge`, `/mcp`, `/hook` on/off, token). The core stays independent of it, so a stack without a panel keeps its code as it is.

```python
from stack_kit import create_app
from stack_ui import mount_ui

app = create_app(stack)
mount_ui(app, stack, title="My stack", static_dir="ui", default_auth="password")
```

Install, a runnable example and auth modes: [komuta-stack-ui](https://github.com/mustafazahter/komuta-stack-ui).

## Add it to a stack repo (vendor)

Komuta builds from the stack repo's contents, so the kit is copied into every stack:

```bash
scripts/sync-kit.sh ../orders-stack            # updates ../orders-stack/stack_kit/
scripts/sync-kit.sh ../orders-stack --skills   # + skills-shared/* → ../orders-stack/.claude/skills/
```

The vendored folder holds `VENDORED.txt`; make changes in the kit and copy again.

## Developer skill pack (Claude Code)

- `.claude/skills/`: for this repo `extend-kit`, `new-plugin`, `add-tool`, `add-hook`, `add-bridge`, `emit-event`, `add-mcp-client`.
- `skills-shared/`: shared templates copied into stack repos: `add-tool`, `add-hook`, `add-bridge`, `emit-event`, `add-mcp-client`, `deploy-to-komuta`, `validate-stack`.
- [CLAUDE.md](CLAUDE.md) / [AGENTS.md](AGENTS.md): repo map, commands, never-do list.

## Tests

```bash
scripts/check.sh                 # creates .venv if missing, installs, runs pytest
```

Coverage: schema generation, plugin loading and broken plugins, auth (missing/wrong/right) and rate limit, the confirmation flow (expiry, reuse, different arguments), MCP handshake + batches + error codes, Bridges (remote ASGI + local + split env), CLI `doctor` never leaking secrets; for the optional modules hook HMAC, emit → signed webhook + retry and Telegram (fake API).

## FAQ

<details><summary><b>I forgot BRIDGE_TOKEN, why does the service ask for a different token at every start?</b></summary>

Without a token a new one is generated at every start and written to the log once. To make it permanent set the `BRIDGE_TOKEN` environment variable (on Komuta `secrets` + `valueFrom.secret`).
</details>

<details><summary><b>Can the AI (MCP) open a transaction for me?</b></summary>

For `confirm=True` tools it waits for your approval: over MCP the first call returns a preview; running it needs a second call with a single-use `_confirm_id`, which is bound to the arguments. The client is expected to take that step with your approval.
</details>

<details><summary><b>My project has nothing to do with Telegram or any other channel, does the kit still fit?</b></summary>

Yes. The core (tool registry, plugins, bridge, MCP, confirmation flow) is channel-independent; channels and webhooks are [optional modules](#optional-modules), and if you do not use them they stay out of your code and ask for no settings.
</details>

<details><summary><b>Can I write synchronous functions?</b></summary>

Yes. Synchronous tools run in a thread pool and do not block the server. Protect shared resources (such as a SQLite connection) accordingly.
</details>

<details><summary><b>What happens if a plugin is broken?</b></summary>

The app starts, the other plugins work. The error goes to the log and to the `plugin_errors` list of `GET /bridge/manifest`; `python -m stack_kit doctor` shows it too.
</details>

<details><summary><b>Why split variables like <code>BRIDGE_ORDERS_URL</code> + <code>BRIDGE_ORDERS_TOKEN</code>?</b></summary>

On Komuta each environment value comes from its own source: the service address from `valueFrom.service`, the token from `valueFrom.secret`. The kit merges the two parts into `name=url|token` itself. See Komuta's [environment variables](https://komuta.io/docs/services/services-environment-variables).
</details>

<details><summary><b>Can I run more than one replica?</b></summary>

Confirmation ids and the event buffer live in each replica's own memory, so run stacks that use the confirmation flow as a single replica.
</details>

<details><summary><b>A webhook source that sends its secret in the body: how is it verified?</b></summary>

Open the hook with `@hook("tv", body_secret_field="secret")`; the `secret` field in the body is compared with `HOOK_SECRET` in constant time and removed before the handler runs. Details: [Recipes §2](docs/RECIPES.md#2-receive-a-tradingview-alert) (optional webhook module).
</details>

## License

[MIT](LICENSE)
