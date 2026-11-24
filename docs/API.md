English · [Türkçe](tr/API.md)

# stack_kit API (v1.0.0)

This document describes the **public API** that stack repos depend on. Everything not listed here (names starting with an underscore, module-internal helpers) is an internal detail and may change without notice.

> For the protocol (HTTP/MCP endpoints, bodies, headers): [PROTOCOL.md](PROTOCOL.md). Security model: [SECURITY.md](SECURITY.md). Ready-made recipes: [RECIPES.md](RECIPES.md).

## Contents

1. [Import summary](#1-import-summary)
2. [Tools: `@tool`](#2-tools-tool)
3. [The `Stack` class](#3-the-stack-class)
4. [Plugin loader](#4-plugin-loader)
5. [HTTP application: `create_app`, `run`, `BridgeConfig`](#5-http-application)
6. [Inbound webhook: `@hook`, `HookRequest`](#6-inbound-webhook)
7. [Events and outgoing webhook: `emit`, signature helpers](#7-events-and-outgoing-webhook)
8. [Bridge client: `Bridges`](#8-bridge-client-bridges) · [Bridge gate](#8b-bridge-gate-bridgegate)
9. [Telegram: `stack_kit.telegram`](#9-telegram)
10. [Settings and secrets](#10-settings-and-secrets)
11. [Errors and error codes](#11-errors-and-error-codes)
12. [CLI](#12-cli)
13. [Environment variables table](#13-environment-variables)
14. [Design decisions (where the contract was ambiguous)](#14-design-decisions)

---

## 1. Import summary

```python
from stack_kit import (
    # registry
    tool, hook, emit, on_startup, on_shutdown, background, configure,
    Stack, Tool, Hook, Command, get_stack, set_default_stack, use_stack, load_plugins,
    # HTTP
    create_app, run, BridgeConfig, HookRequest, FailLimiter,
    # bridge client
    Bridges, Bridge, parse_bridges,
    # events / signatures
    sign, verify_signature, hook_signature, verify_hook_signature,
    EventLog, WebhookDispatcher, WebhookTarget, parse_webhooks_out,
    # confirmation
    ConfirmStore, CONFIRM_TTL,
    # errors
    ToolError, BridgeError, ErrorCode,
    # settings / secrets
    env_str, env_int, env_float, env_bool, env_list, secret, load_dotenv, redact, register_secret,
    PROTOCOL_VERSION, __version__,
)
from stack_kit.telegram import TelegramBot, CommandContext, command, split_message, TelegramAPIError
```

Dependencies are only `fastapi`, `uvicorn`, `httpx`, `pydantic>=2`. The package is self-contained; stack repos copy the `stack_kit/` folder as it is (`scripts/sync-kit.sh`).

## 2. Tools: `@tool`

```python
@tool(name, description=None, *, confirm=False, scope="read", preview=None, timeout=None)
```

| Parameter | Type | Meaning |
|---|---|---|
| `name` | `str` | `<stack>.<action>`; lower case, digits, `_`, parts separated by dots (`^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$`), at most 64 characters. Over MCP `.` → `_` (`mt5.buy` → `mt5_buy`); two names that collide after this conversion are refused at registration. |
| `description` | `str \| None` | Tool description. If missing the function's docstring is used. |
| `confirm` | `bool` | If `True` the tool takes two steps: first a preview + `confirm_id`, then execution. Every tool that moves money or changes state must be `True`. |
| `scope` | `"read" \| "trade" \| "admin"` | Informational class; shows up in the manifest and in MCP `annotations` (`readOnlyHint`, `destructiveHint`). |
| `preview` | `callable \| None` | Function (sync/async) that produces the confirmation preview. It takes the tool's arguments as keywords and returns a JSON-serialisable value. If missing the preview is `{"tool", "description", "args"}`. If it raises `ToolError` the call ends with that error. |
| `timeout` | `float \| None` | Time limit in seconds for this tool. If missing `Stack.tool_timeout` (`TOOL_TIMEOUT`, default 60). |

Function rules:

- Can be `def` or `async def`. **Synchronous tools run in a thread pool** (`asyncio.to_thread`); they do not block the event loop. Protect shared resources accordingly (e.g. `check_same_thread=False` + a lock for SQLite).
- Parameters are turned into a pydantic model from type hints; `input_schema` is this model's JSON schema (`additionalProperties: false`). Infinite/NaN numbers (`Infinity`, `NaN`) are refused with `invalid_args`. A parameter without a default is required. `Annotated[float, Field(gt=0, description="...")]` is supported.
- `*args`, `**kwargs`, positional-only parameters and parameter names starting with `_` are refused (`_confirm_id` is reserved for MCP).
- The return value is converted to JSON (`pydantic_core.to_jsonable_python`, objects that cannot be converted become `str`).
- For an error to show to the user use `raise ToolError("message", code="code")`. Any other exception becomes `internal_error`; its message and trace go only to the server log (registered secrets become `***` in the log too).

The module-level `tool`, `hook`, `emit`, `on_startup`, `on_shutdown`, `background` write to the **current stack** (`get_stack()`): the default global stack, the stack being loaded while a plugin loads, the stack making the call while a tool/hook/command runs.

## 3. The `Stack` class

```python
Stack(name=None, version=None, *, events=None, require_confirm_roundtrip=None,
      tool_timeout=None, event_buffer=None)
```

| Parameter | Default | Meaning |
|---|---|---|
| `name` | `STACK_NAME` or `"stack"` | `/health`, manifest, MCP `serverInfo.name`. |
| `version` | `STACK_VERSION` or `"0.0.0"` | Version text. |
| `events` | `[]` | Event names to list in the manifest (emitted names are added automatically too). |
| `require_confirm_roundtrip` | `None` → `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` (false) | If `True` the HTTP `confirmed:true` shortcut is switched off. |

`Stack.allow_onestep_confirm` (property; `None` → `BRIDGE_ALLOW_ONESTEP_CONFIRM`, default false): allows the `confirmed:true` shortcut on `confirm=True` tools with scope `trade`/`admin`. While off (the default) these tools ask for two steps by every route; confirmed tools with scope `read` are not affected. `require_confirm_roundtrip` always takes precedence.
| `tool_timeout` | `TOOL_TIMEOUT` or 60 | Seconds. `0` is unlimited. |
| `event_buffer` | `EVENTS_BUFFER` or 500 | Size of the in-memory event ring buffer. |

Attributes: `tools: dict[str, Tool]`, `hooks: dict[str, Hook]`, `commands: dict[str, Command]`, `events: list[str]`, `plugin_errors: list[dict]`, `loaded_plugins: list[str]`, `confirmations: ConfirmStore`, `event_log: EventLog`, `webhooks: WebhookDispatcher`.

Methods:

| Method | Description |
|---|---|
| `tool(...)` / `add_tool(func, name, ...)` | Tool registration (see §2). Invalid name/scope/duplicate → `ValueError`; unsupported signature → `TypeError`. |
| `hook(name, *, body_secret_field=None)` | Inbound webhook handler (see §6). Name: `^[a-z0-9][a-z0-9_-]{0,63}$`. |
| `command(name, help="")` | Telegram command (`^[a-z0-9_]{1,32}$`, a leading `/` is dropped). Shows up in the manifest's `commands` field. |
| `declare_event(name)` | Declares the event name in the manifest. |
| `emit(event, data=None) -> dict` | Event record + outgoing webhook queue (see §7). Safe from any thread. |
| `on_startup(fn)` / `on_shutdown(fn)` | Runs at application startup/shutdown (sync/async). Shutdown runs in reverse order; an error does not stop the shutdown. |
| `background(fn)` | `async def fn()` starts as a task at startup and is cancelled at shutdown. If it crashes it is logged (not restarted). |
| `await call(name, args=None, *, confirm_id=None, confirmed=False, allow_shortcut=None, idempotency_key=None) -> dict` | Runs the tool and returns the protocol v1 result dict; it does not raise for tool problems. `allow_shortcut=None` → `not require_confirm_roundtrip`; `False` → `confirmed` is ignored (this is how MCP calls it). `idempotency_key`: see "Timeout and idempotency" below. |
| `manifest() -> dict` | The body of `/bridge/manifest`. |
| `await startup()` / `await shutdown()` | Lifecycle (the `create_app` lifespan calls these; call them by hand when used without HTTP). |

Helpers: `get_stack()`, `set_default_stack(stack)`, `use_stack(stack)` (context manager), `configure(name=None, version=None, *, events=None) -> Stack` (sets the name/version of the current stack).

`call()` returns:

```python
{"ok": True, "result": ...}
{"ok": False, "error": {"code": "...", "message": "..."}}
{"ok": False, "needs_confirmation": True, "confirm_id": "cf_...", "preview": ..., "expires_in": 120}
```

### Timeout and idempotency

- If the time limit is exceeded the response is `{"ok": false, "error": {"code": "timeout", "message": "... outcome is unknown ...", "outcome_unknown": true}}`. **The outcome is unknown:** `async` tools are cancelled but may be left half done; **synchronous tools keep running in the thread and may complete the operation**. Check the state before retrying.
- On `trade`/`admin` tools an optional `idempotency_key` (1–200 characters): if the same key + the same tool + the same argument digest arrive again within **10 minutes** the tool does not run again:
  - if the earlier call finished the earlier result + `"idempotent_replay": true` is returned (the real result of a synchronous tool that timed out but finished in the background is recorded too);
  - if it is still running, `in_progress` (`outcome_unknown: true`);
  - if the key was used with a different tool/arguments, `idempotency_conflict`.
  - A confirmation preview or a refused `confirm_id` does not consume the key; repeating a successful call does not ask for a new confirmation (the same operation is not performed again).
  - On `read` tools the key is ignored. The record lives in memory (at most 1000 keys, wiped if the process restarts).

### Confirmation rules (`ConfirmStore`)

- `confirm_id` = `cf_` + 24 random characters; it is bound to the **tool name + the SHA-256 digest of the canonical JSON of the validated arguments** (the digest is taken over Python values, so values that look the same in JSON are not confused); valid for 120 s.
- **Single use:** every attempt to use it (successful or failed) deletes the id. So a `confirm_id` tried with wrong arguments no longer works with the right arguments either; a new preview is needed.
- Error codes: `confirm_unknown` (unknown/used), `confirm_expired`, `confirm_mismatch` (another tool or other arguments).
- Arguments are compared after validation: `{"lot": "0.1"}` and `{"lot": 0.1}` count as the same.
- At most 1000 pending ids are held in memory (the oldest drops).

## 4. Plugin loader

```python
load_plugins(stack=None, plugins_dir=None) -> list[str]
```

- Folder: `plugins_dir` → `PLUGINS_DIR` → `plugins`. If the folder does not exist, silently `[]`.
- `*.py` files are imported in name order; those starting with `_` are skipped.
- `@tool`, `@hook`, `@command`, `emit` inside a plugin write to the given stack.
- If a plugin fails (syntax, import, duplicate tool name, `SystemExit` included) the others keep loading; the error is logged and added to the `stack.plugin_errors` list as `{"plugin": "file.py", "error": "Type: message"}` (visible in the manifest). The tools/hooks/commands that plugin registered before the error are **rolled back**.
- Returns: the names of the plugins that loaded successfully.

## 5. HTTP application

```python
create_app(stack=None, *, config=None, load_plugins=True, plugins_dir=None) -> FastAPI
run(stack=None, *, host=None, port=None, dotenv=".env", **uvicorn_kwargs) -> None
```

`create_app`:

1. Installs log masking (`install_log_redaction`).
2. If `config` is not given, `BridgeConfig.from_env()`.
3. If `BRIDGE_TOKEN` is missing it generates `secrets.token_urlsafe(32)` and writes it to the log **once** as a WARNING (this is the single deliberate exception to the masking).
4. Loads plugins (a second `create_app` for the same stack does not reload).
5. Lifespan: at startup the webhook worker + `on_startup` + background tasks; at shutdown the reverse.
6. FastAPI `/docs`, `/redoc`, `/openapi.json` are closed (to keep the attack surface small).

`run`: reads the `.env` file (switched off with `dotenv=None`), sets up logging with `LOG_LEVEL` (INFO) and starts uvicorn with `HTTP_HOST` (0.0.0.0) / `HTTP_PORT` (8080).

### `BridgeConfig`

| Field | Environment variable | Default | Meaning |
|---|---|---|---|
| `token` | `BRIDGE_TOKEN` | generated | Bearer / `X-Bridge-Token`. |
| `hook_secret` | `HOOK_SECRET` | none | HMAC key of inbound webhooks. |
| `webhooks_out` | `WEBHOOKS_OUT` | `[]` | `url\|secret,url2\|secret2`. |
| `require_confirm_roundtrip` | `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` | `None` (=false) | Switches off the HTTP shortcut. |
| `max_body` | `BRIDGE_MAX_BODY` | 1 MiB | Body limit of `/bridge/call`, `/mcp`. |
| `hook_max_body` | `HOOK_MAX_BODY` | 256 KiB | Body limit of `/hook/*`. |
| `hook_timeout` | `HOOK_TIMEOUT` | 10 s | Hook handler time limit. |
| `hook_tolerance` | `HOOK_TOLERANCE` | 300 s | Replay window for `X-Stack-Timestamp` and `X-Timestamp`. |
| `hook_require_timestamp` | `HOOK_REQUIRE_TIMESTAMP` | `false` | `true` → hooks accept only a timestamped signature (`X-Timestamp`/`X-Stack-*`) or Bearer; the plain `X-Signature` and the body secret are closed. |
| `auth_fail_limit` | `AUTH_FAIL_LIMIT` | 10 | Authentication failures allowed within the window (per IP). `0` switches it off. Bridge/MCP and hooks use **separate counters**; a valid identity always passes. |
| `auth_fail_window` | `AUTH_FAIL_WINDOW` | 60 s | Rate-limit window. |
| `webhook_queue_size` | `WEBHOOKS_QUEUE_SIZE` | 1000 | Outgoing event queue. |
| `webhook_max_attempts` | `WEBHOOKS_MAX_ATTEMPTS` | 5 | Attempts per target. |
| `webhook_backoff` | `WEBHOOKS_BACKOFF` | 1.0 s | Exponential backoff base (1, 2, 4, 8 s; cap 30). |
| `mcp_max_batch` | `MCP_MAX_BATCH` | 100 | Item limit of a JSON-RPC batch (exceeding gives -32600, HTTP 400). |
| `mcp_max_response_bytes` | `MCP_MAX_RESPONSE_BYTES` | 1 MiB | MCP response size limit. |
| `allow_onestep_confirm` | `BRIDGE_ALLOW_ONESTEP_CONFIRM` | `None` (=false) | One-step shortcut on `trade`/`admin` confirmed tools. |
| `webhook_drain_timeout` | `WEBHOOKS_DRAIN_TIMEOUT` | 5 s | Wait at shutdown for queued/in-flight deliveries; the rest are dropped, counted and logged. |
| `token_generated` | — | `False` | `True` if the token was generated. |

`app.state.stack` and `app.state.config` are reachable from the application.

`FailLimiter(limit=10, window=60.0)`: `retry_after(key) -> int`, `fail(key)`. The key is the client IP; behind a reverse proxy all clients may appear to have the same IP (see SECURITY.md).

## 6. Inbound webhook

```python
@hook(name, *, body_secret_field=None)
def handler(req: HookRequest): ...        # or async def
```

Authentication order (any one is enough):

1. `X-Signature` (only if `HOOK_SECRET` exists). Two forms:
   - If an `X-Timestamp: <unix s>` header is present: `X-Signature: sha256=<hex(hmac_sha256(HOOK_SECRET, timestamp + "." + raw_body))>` and the time must be within ±`HOOK_TOLERANCE` (300 s) (the replay-protected form, recommended).
   - The v1 form: `sha256=<hex(hmac_sha256(HOOK_SECRET, raw_body))>` (no timestamp, a captured request can be replayed). Not accepted if `HOOK_REQUIRE_TIMESTAMP=true`.
2. `Authorization: Bearer <BRIDGE_TOKEN>` or `X-Bridge-Token`.
3. `X-Stack-Timestamp` + `X-Stack-Signature` (the outgoing webhook form of another stack_kit, key `HOOK_SECRET`, ±`HOOK_TOLERANCE` s).
4. Only on hooks given a `body_secret_field`: that field in the JSON body is compared with `HOOK_SECRET` in constant time and **removed** from the body before the handler. For sources that cannot set headers (TradingView). No replay protection; if `X-Timestamp` arrives and is outside the window it is refused; if `HOOK_REQUIRE_TIMESTAMP=true` this route is closed.

Replay attack: a request that arrives through the routes without a timestamp can be sent again if captured. Write hook handlers to be **idempotent** (e.g. filter repeats by alert/event id, call money-moving tools with `idempotency_key`).

If authentication fails, 401 (it does not say whether the hook exists); if it passes and the hook does not exist, 404. Body limit → 413, timeout → 504 (`outcome_unknown: true`; a synchronous handler may finish in the background), `ToolError` → 400 + code, invalid JSON (`req.json()` error) → 400 `bad_request`, any other exception → 500 `internal_error`. Successful response: `{"ok": true, "result": <return value>}`.

`HookRequest` attributes: `name`, `body: bytes` (raw), `headers: dict`, `query: dict`, `via` (`"signature" | "token" | "stack-signature" | "body-secret"`), `json()`, `text()`.

## 7. Events and outgoing webhook

```python
emit(event: str, data=None) -> dict   # {"id", "event", "ts", "stack", "data"}
```

- Event name: `^[a-z0-9][a-z0-9_.-]{0,99}$` (e.g. `order.opened`).
- Written to the in-memory ring buffer (`GET /bridge/events`), then queued for every `WEBHOOKS_OUT` target.
- If the queue is full the new event is **dropped** for webhooks (log + `stack.webhooks.stats["dropped"]`); it is still written to the ring buffer.
- A background worker sends a signed POST to every target; a network error, unexpected exceptions (e.g. an invalid URL), 408, 429, 5xx are retried (at most 5 attempts, 1-2-4-8 s); other 4xx are final failures. Counters: `stats = {"queued", "delivered", "failed", "dropped"}`.
- At shutdown it waits up to `WEBHOOKS_DRAIN_TIMEOUT` (5 s); deliveries that do not finish are added to the `dropped` counter and their number is logged.
- Can be called from synchronous tools (threads).

Signature helpers:

| Function | Description |
|---|---|
| `sign(secret, timestamp, body) -> "sha256=<hex>"` | `hmac_sha256(secret, f"{timestamp}." + body)`. |
| `verify_signature(secret, body, timestamp, signature, *, tolerance=300, now=None) -> bool` | Outgoing webhook verification. Never raises; a missing/malformed header, an old timestamp (`tolerance=0` switches the check off) or a wrong signature → `False`. Constant time. `body` must be raw bytes. |
| `hook_signature(secret, body) -> "sha256=<hex>"` | The expected `X-Signature` for `/hook/*`. |
| `verify_hook_signature(secret, body, header) -> bool` | Accepts `sha256=<hex>` or bare hex. |
| `parse_webhooks_out(value) -> list[WebhookTarget]` | A target without a secret → `ValueError`. `WebhookTarget.safe_url()` shows only scheme+host+port. |
| `webhooks_out_from_env(environ=None) -> list[WebhookTarget]` | `WEBHOOKS_OUT` + the split form (below). `BridgeConfig.from_env()` uses this. |

**Split form (for Komuta).** Komuta does not merge environment values (no interpolation) and gives secrets through a separate `valueFrom.secret`; so `url|secret` cannot be produced in a single variable. Instead:

```
WEBHOOKS_OUT_URL=https://n8n.example/webhook/stack      WEBHOOKS_OUT_SECRET=<secret>
WEBHOOKS_OUT_URL_2=...                                  WEBHOOKS_OUT_SECRET_2=...      (N = 2..9)
```

The targets are **appended to the end** of the `WEBHOOKS_OUT` list (order: `WEBHOOKS_OUT`, `_URL`, `_URL_2` … `_URL_9`). URL and secret must be given together; if one is missing, `ValueError` (the app does not start).

Example on the receiving side: [RECIPES.md → Signature verification](RECIPES.md#5-verify-an-outgoing-webhook-signature).

## 8. Bridge client: `Bridges`

```python
Bridges(bridges=None, *, stack=None, timeout=30.0, transport=None, manifest_ttl=60.0, negative_ttl=15.0)
Bridges.from_env(var="BRIDGES", **kwargs)
parse_bridges("mt5=http://mt5-trader:8080|<token>,me=local") -> list[Bridge]
bridges_from_env(environ=None) -> list[Bridge]
```

**Split form (for Komuta).** `valueFrom.service` gives only a URL/host, the token is a separate secret and Komuta does not merge values; so `BRIDGES="name=url|token"` cannot be produced from the manifest. For this reason the kit also reads:

```
BRIDGE_<NAME>_URL=http://mt5-trader:8080     BRIDGE_<NAME>_TOKEN=<token>
BRIDGE_<NAME>_URL=local                      (local registry; no token needed)
```

- `<NAME>` is upper case, digits and `_`; the bridge name is lower-cased (`BRIDGE_MT5_URL` → `mt5`, `BRIDGE_N8N_FLOWS_URL` → `n8n_flows`).
- Can be used together with `BRIDGES`; the two merge, **the split form wins on the same name**.
- The URL must start with `http://`/`https://` (or be `local`); if the token is missing, `BridgeError` (names the bridge, does not reveal a value).
- `BRIDGE_TOKEN` and `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` do not end in `_URL`, so they do not count as bridges.
- `Bridges.from_env()` (default `var="BRIDGES"`) reads both forms; if another `var` is given only that variable is parsed.

| Method | Description |
|---|---|
| `await tools(*, refresh=False) -> list[dict]` | The tools of all reachable bridges; a `bridge` field is added to every entry. Unreachable bridges are skipped and reported as `bridges.errors[name] = {code, message}` (`unreachable`, `timeout`, `remote_error`). If two bridges offer the same tool name, `BridgeError(code="name_conflict")`. |
| `await call(name, args=None, *, confirm_id=None, confirmed=False, idempotency_key=None) -> dict` | Runs the tool on the bridge that owns it; returns the protocol v1 result. Network problems are results, not exceptions: `timeout`, `unreachable`, `remote_error`. If the tool's owner is known from the local registry or a fresh cache the other bridges are **not waited for**; if unknown the manifests are collected (refreshed once if not found), then `not_found`. `BridgeError` only on a name collision (the fast path checks collisions only among known manifests; the full check is in `tools()`). |
| `await manifest(bridge, *, refresh=False)` | The manifest of one bridge (60 s cache). |
| `invalidate()` | Clears the cache. |
| `await aclose()` / `async with` | Closes the HTTP client. |

- A failed manifest fetch is cached for `negative_ttl` (15 s, `0` switches it off); a dead bridge does not slow down every call. `invalidate()` clears both caches.
- The `name=local` bridge uses the stack in the same process (`stack` or `get_stack()`); there is no network, the confirmation rules are the same.
- Tokens do not appear in `repr()`, error messages or logs.
- Note: the `call(..., confirm=...)` form in the contract text was implemented as `confirm_id=` / `confirmed=` for clarity.

## 8b. Bridge gate: `BridgeGate`

```python
from stack_kit import BridgeGate, create_app

app = create_app(stack, gates=BridgeGate(default={"bridge": True, "mcp": False, "hook": True}))
gate = app.state.gate
```

`BridgeGate(default=None, *, path=None, use_env=True)` — opens/closes the `/bridge/*`, `/mcp`, `/hook/*` surfaces separately. A closed surface answers **404** (the same body as an unknown route; before the authentication check).

| Item | Meaning |
|---|---|
| `default` | `{"bridge", "mcp", "hook"}` → bool; a missing key is `True`. `create_app(gates=None)` → `BridgeGate()`: all open (backward compatible). |
| Initial value | env (`BRIDGE_ENABLED`, `MCP_ENABLED`, `HOOKS_ENABLED`) → persistent state (`DATA_DIR/bridge-gate.json`, mode 600) → `default`. `status()["sources"]`: `env` / `saved` / `default`. |
| `enabled(surface)`, `any_enabled()`, `set(surface, enabled, *, actor)` | read / change state (persistent, audit record) |
| `rotate_token(*, actor) -> str` | A new 48-character bridge token; it appears **only once, in the return value**, and `sha256(salt:token)` is stored in the file. The old gate token becomes invalid. The env `BRIDGE_TOKEN` stays valid separately. |
| `revoke_token`, `verify_token(token)` (constant time), `has_panel_token` | |
| `rotate_hook_secret(*, actor) -> str`, `revoke_hook_secret`, `hook_secret` | the inbound webhook HMAC key (valid together with the env `HOOK_SECRET`). Because HMAC needs the key itself it is stored in the file (600) and is never returned in any output. |
| `status()`, `audit(limit)` | contain no secrets |

Behaviour: if no surface is open and there is no env token, a random `BRIDGE_TOKEN` is **not generated**; once a gate token exists, a per-process generated (log-written) token becomes invalid. A change made in another process (CLI) is detected from the file's modification time and applied **without a restart**.

CLI (verified):

```bash
python -m stack_kit gate status
python -m stack_kit gate disable mcp            # bridge | mcp | hook | all
python -m stack_kit gate enable all
python -m stack_kit gate rotate                 # new bridge token (printed once)
python -m stack_kit gate rotate hook-secret
python -m stack_kit gate revoke token           # token | hook-secret
```

Management from the panel is through the optional package **komuta-stack-ui** (`/ui/api/bridge`).

## 9. Telegram

```python
TelegramBot(token=None, *, allowed_chat_ids=None, stack=None, api_base="https://api.telegram.org",
            poll_timeout=30, confirm_timeout=120.0, transport=None, backoff_base=1.0,
            backoff_max=60.0, set_commands=True, conflict_delay=5.0)
```

| Parameter | Meaning |
|---|---|
| `token` | Default `TELEGRAM_BOT_TOKEN`; registered to be masked. |
| `allowed_chat_ids` | Default `ALLOWED_CHAT_IDS` (comma-separated integers; group ids are negative). If empty only `/id` and `/start` answer. |
| `stack` | The stack the commands are read from (default the current stack). |
| `poll_timeout` | `getUpdates` long-polling duration (s). |
| `confirm_timeout` | `ask_confirm` wait time (s); `False` when it elapses. |
| `transport` | `httpx.MockTransport` for tests. |
| `backoff_base`, `backoff_max` | Exponential wait on network/server errors. |
| `set_commands` | Publish the command menu with `setMyCommands` at startup (an error is ignored). |
| `conflict_delay` | Minimum wait after a 409 (another instance is polling / a webhook is set). |

Methods: `command(name, help="")` (registers with the stack), `on_message(fn)` (non-command text, only from allowed chats), `await send(chat_id, text, **kwargs)` (splits into 4096-character parts; extra parameters go to the last part), `await ask_confirm(chat_id, text, *, timeout=None, yes=..., no=..., user_id=None) -> bool` (if `user_id` is given only that user can press the button), `await run_tool(chat_id, name, args=None, *, via=None, user_id=None) -> dict` (`via`: `Stack` or `Bridges`; if `needs_confirmation` arrives it asks for confirmation with buttons, if refused `{"ok": false, "error": {"code": "cancelled"}}`), `await api(method, **params)`, `await process_update(update)`, `await run()`, `await stop()`, `await aclose()`, `help_text()`, `is_allowed(chat_id)`.

`CommandContext`: `bot`, `chat_id`, `user_id`, `text`, `command` (`None` if not a command), `args` (split on whitespace), `arg_text` (the raw text after the command), `message`, `await reply(text)`, `await confirm(text)`, `await run_tool(name, args, via=None)`. `confirm` and `run_tool` bind the confirmation to **the user who sent the command**: in a group chat, if someone else presses, the button does not work and they see the alert `Bu onay sana ait değil` ("This confirmation is not yours"). If the handler returns a `str` it is sent as the reply.

Behaviour:

- Commands run only on new messages (`message`); edited messages (`edited_message`) are ignored and `getUpdates` does not ask for them (an edit cannot re-run a command).
- The `/al@BotName ...` form is supported. The built-in `/help` and `/id` (and `/start`) are replaced if a command with the same name is registered.
- Handlers run as tasks (the polling loop is not blocked while waiting for a button).
- `ToolError` → `<message>`; any other exception → a generic error text (detail only in the log, token masked).
- A confirmation button can be pressed only from the same chat and from an allowed chat; a press from another chat is refused.
- Errors: network drop → exponential wait; 409 → `conflict_delay`; 429 → `retry_after`; 401/404 → a "token rejected" log and the bot stops.
- The token is never written to any log: httpx/httpcore INFO logs are silenced, log records are masked, `repr(bot)` contains no token.
- The module-level `command(name, help)` registers with the current stack.
- To run the bot in the same process as the HTTP bridge: `stack.background(bot.run)` and `stack.on_shutdown(bot.aclose)` (see `examples/telegram_bot.py`).

`split_message(text, limit=4096) -> list[str]`: splits first at a line break, then at a space, and as a last resort hard.

## 10. Settings and secrets

| Function | Behaviour |
|---|---|
| `env_str(name, default=None)` | Empty/missing → `default`; the value is trimmed. |
| `env_int(name, default)` / `env_float` | If invalid, a `ValueError` containing the name. |
| `env_bool(name, default=False)` | `1/true/yes/on/y/evet` and `0/false/no/off/n/hayır`; any other value is a `ValueError`. |
| `env_list(name, default=None, *, sep=",")` | Split, trimmed, empties dropped. |
| `secret(name, default=None)` | `env_str` + masking registration. |
| `load_dotenv(path=".env", *, override=False) -> dict` | A dependency-free parser: `#` comments, `export` prefix, single/double quotes (`\n` in double quotes), ` # comment` in an unquoted value. Existing environment variables win (except with `override=True`). If the file does not exist, `{}`. |
| `register_secret(value)` | Adds values longer than 6 characters to the masking list. |
| `redact(text)` | Turns registered secrets into `***`. |

## 11. Errors and error codes

`ToolError(message, code="tool_error")`, `BridgeError(message, code="bad_request")`, `ErrorCode` constants:

| Code | HTTP | When |
|---|---|---|
| `unauthorized` | 401 | Token/signature missing or wrong. |
| `rate_limited` | 429 | Too many authentication failures (`Retry-After` header). |
| `payload_too_large` | 413 | Body limit. |
| `bad_request` | 400 | Body is not JSON / wrong shape. |
| `not_found` | 404 | No such tool, hook or path. |
| `invalid_args` | 422 | The arguments do not fit the schema (the message contains field names, not the value entered). |
| `confirm_unknown` / `confirm_expired` / `confirm_mismatch` | 409 | Confirmation id problems. |
| `tool_error` or a custom code | 400 | `ToolError`. |
| `timeout` | 504 | Tool/hook time limit (`outcome_unknown: true` in the error object); a remote timeout in Bridges. |
| `in_progress` | 409 | A call with the same `idempotency_key` is still running (`outcome_unknown: true`). |
| `idempotency_conflict` | 409 | `idempotency_key` was used with another tool/arguments. |
| `internal_error` | 500 | Unexpected exception (detail only in the log). |
| `unreachable`, `remote_error`, `name_conflict` | — | Only the `Bridges` client. |
| `cancelled` | — | The user refused in `TelegramBot.run_tool`. |
| `method_not_allowed` | 405 | `GET/DELETE /mcp`. |

## 12. CLI

```
python -m stack_kit [--env-file .env] tools      [--module M]... [--plugins-dir D] [--url URL] [--json]
python -m stack_kit [--env-file .env] call NAME [ARGS_JSON] [--confirmed] [--confirm-id ID] [--module M]... [--url URL]
python -m stack_kit [--env-file .env] doctor     [--module M]... [--plugins-dir D]
python -m stack_kit new-plugin NAME [--plugins-dir D]
```

- Local mode: first imports the `--module` modules (or `STACK_MODULES`, comma-separated), then loads the plugins.
- `--url`: a remote bridge; the token comes from the `BRIDGE_TOKEN` environment variable (or `--token`, but that is visible in the process list).
- `call` exit code: success or `needs_confirmation` → 0; error → 1; invalid ARGS → 2.
- `doctor`: Python/dependency versions, only "set, N chars" for secrets, only scheme+host and "token set" for `WEBHOOKS_OUT`/`BRIDGES` (split forms included), plugin state and errors. If there is a problem the exit code is 1. **A secret value is never printed** (verified by a test).
- `new-plugin NAME`: creates the `plugins/NAME.py` template (does not overwrite an existing file).
- If the package is installed the same commands also work under the name `stack-kit`.

## 13. Environment variables

| Variable | Default | Used by |
|---|---|---|
| `BRIDGE_TOKEN` | generated | HTTP, MCP, hook, CLI `--url` |
| `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` | `false` | confirmation |
| `HOOK_SECRET` | — | hook |
| `WEBHOOKS_OUT` | — | emit |
| `BRIDGES` | — | `Bridges.from_env` |
| `BRIDGE_<NAME>_URL` + `BRIDGE_<NAME>_TOKEN` | — | `Bridges.from_env` (split form, merges with `BRIDGES`, the split form wins) |
| `WEBHOOKS_OUT_URL[_N]` + `WEBHOOKS_OUT_SECRET[_N]` | — | emit (N = 2..9; appended to `WEBHOOKS_OUT`) |
| `PLUGINS_DIR` | `plugins` | plugin loader, CLI |
| `BRIDGE_ENABLED`, `MCP_ENABLED`, `HOOKS_ENABLED` | — (open) | bridge gate initial value |
| `DATA_DIR` | `data` | `bridge-gate.json` |
| `HTTP_HOST` / `HTTP_PORT` | `0.0.0.0` / `8080` | `run()` |
| `STACK_NAME` / `STACK_VERSION` | `stack` / `0.0.0` | `Stack()` |
| `STACK_MODULES` | — | CLI |
| `TOOL_TIMEOUT` | `60` | tools |
| `EVENTS_BUFFER` | `500` | event buffer |
| `BRIDGE_MAX_BODY`, `HOOK_MAX_BODY`, `HOOK_TIMEOUT`, `HOOK_TOLERANCE` | 1048576, 262144, 10, 300 | HTTP |
| `HOOK_REQUIRE_TIMESTAMP` | `false` | require hook replay protection |
| `WEBHOOKS_DRAIN_TIMEOUT` | `5` | delivery wait at shutdown |
| `AUTH_FAIL_LIMIT`, `AUTH_FAIL_WINDOW` | 10, 60 | rate limit |
| `WEBHOOKS_QUEUE_SIZE`, `WEBHOOKS_MAX_ATTEMPTS`, `WEBHOOKS_BACKOFF` | 1000, 5, 1.0 | outgoing webhook |
| `TELEGRAM_BOT_TOKEN`, `ALLOWED_CHAT_IDS` | — | Telegram |
| `LOG_LEVEL` | `INFO` | `run()` |

## 14. Design decisions

Where the contract (design document §7) left things open, the safest and simplest reading was chosen:

1. **The manifest is protected.** The sentence in §7 is contradictory; the explanation in parentheses ("the manifest is protected too; only `/health` is open") was applied.
2. **HTTP status codes** are meaningful in addition to the body (table in §11). The body is always of the form `{ok, ...}`; clients must look at the body. `needs_confirmation` returns 200.
3. **A failed confirmation attempt burns the `confirm_id`.** It prevents guessing/trial attacks and reuse with wrong arguments.
4. **Over MCP `needs_confirmation`** comes back as `isError: false` + text starting with "NOT executed"; the text says how to make the second call. There is no `confirmed` shortcut over MCP; an extra argument is refused because it is not in the schema.
5. **MCP is stateless:** JSON responses only, no session id, no SSE; `GET /mcp` and `DELETE /mcp` give 405. Supported versions are `2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05`; if the requested version is unsupported the newest is offered. An invalid `MCP-Protocol-Version` header gives 400. Batch requests are supported (as the task definition requires; although the 2025-06-18 specification removed batches, it is harmless for older clients). An unknown tool is JSON-RPC `-32602`, a tool error is `isError: true`.
6. **Extra manifest fields:** `commands` items are `{name, help}` objects; the `hooks` and `plugin_errors` fields were also added (extra fields do not break the contract).
7. **Extra hook authentication routes:** `X-Stack-Signature` for stack→stack, `body_secret_field` only on hooks that explicitly ask for it for TradingView. A token in the query string is **not accepted** (it leaks into logs).
8. **Synchronous tools** run in a thread; the event loop is not blocked.
9. **The rate limit** counts only authentication failures (10/60 s per IP) and applies only when the identity **cannot be verified**: a valid token/signature passes even during a block. Bridge/MCP and hooks use separate counters (wrong webhook signatures do not lock out bridge callers).
10. **A generated token is written to the log once** (as the contract requires); this record is not masked and appears in no other record.
11. **Telegram `/id` and `/start`** answer chats that are not on the allow-list too (they only tell the chat its own id); everything else is silently ignored.
12. **The `Bridges.call`** signature is `confirm_id=` / `confirmed=`; network errors are results, not exceptions, so AI loops handle them uniformly. A name collision is a configuration error, so it is an exception.
13. **If the queue is full a new event is dropped** (older events are kept); it is tracked with a counter.
14. **Split environment variables** (`BRIDGE_<NAME>_URL/_TOKEN`, `WEBHOOKS_OUT_URL/_SECRET[_N]`) were added because Komuta has no interpolation (a contract addition). The split form wins on a collision; a half definition (URL present, token/secret missing) is not silently skipped, it fails at startup.
15. **A timeout result is unknown** (`outcome_unknown: true`); `idempotency_key` (10 min) was added for money-moving tools. Because it is a top-level body field existing clients are not affected. It does not exist over MCP yet.
16. **Telegram confirmation is bound to the user** and `edited_message` does not run commands.
17. **Hook `X-Timestamp`** is optional; the v1 form stays valid. A timestamped signature cannot be turned into a v1 signature by removing the header (the signed text is different), so falling back is safe.
18. **Infinite/NaN numbers** are refused in tool arguments (they break JSON responses and create ambiguity in the confirmation digest).
19. **The bridge gate** answers 404 on a closed surface (not 401, the existence is not leaked) and runs before the authentication check; the default is all open, so existing installations do not change. The admin panel is not in the core (a separate package `komuta-stack-ui`).
20. **The one-step confirmation shortcut is off by default on `trade`/`admin` tools** (a penetration-test finding: if a trading stack forgets the setting, a money tool must not run in one step). Backward compatibility: automations that called these tools in one step with `confirmed:true` now get `needs_confirmation`; `BRIDGE_ALLOW_ONESTEP_CONFIRM=1` brings the old behaviour back.
21. **MCP batch and response size are limited** (100 items, 1 MiB; adjustable via env).
