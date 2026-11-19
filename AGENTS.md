# AGENTS.md — komuta-stack-kit

Instructions for coding agents (Codex, Claude Code, Cursor, ...). Turkish details: [CLAUDE.md](CLAUDE.md).

## What this is

`stack_kit` is the shared bridge library of komuta-stack (bridge protocol v1): tool registry, plugin loader, FastAPI bridge (`/health`, `/bridge/manifest`, `/bridge/call/{name}`, `/bridge/events`, `/hook/{name}`, `/mcp`), confirmations, signed outgoing webhooks, a `Bridges` client and a Telegram long-polling bot. Stack repositories vendor the `stack_kit/` directory with `scripts/sync-kit.sh`.

## Map

| Path | Purpose |
|---|---|
| `stack_kit/registry.py` | `Stack`, `@tool`, `@hook`, `emit`, call + confirmation logic |
| `stack_kit/app.py` | `create_app`, `run`, `BridgeConfig`, auth, rate limit, body limits |
| `stack_kit/mcp.py` | MCP Streamable HTTP (JSON-RPC 2.0) |
| `stack_kit/events.py` | event ring buffer, webhook dispatcher, `sign`/`verify_signature` |
| `stack_kit/bridges.py` | `Bridges`, `BRIDGES` + `BRIDGE_<NAME>_URL/_TOKEN` parsing |
| `stack_kit/telegram.py` | `TelegramBot`, `@command`, inline confirmations |
| `stack_kit/settings.py`, `redact.py` | env helpers, `.env` loader, secret redaction |
| `stack_kit/ui/`, `stack_kit/ui_assets/` | admin UI: `mount_ui`, Komuta identity JWT, password sessions, CSRF, secret/settings stores, shared CSS/JS (docs/UI.md) |
| `stack_kit/cli.py` | `python -m stack_kit tools|call|doctor|new-plugin` |
| `tests/` | pytest suite |
| `docs/` | API, PROTOCOL, SECURITY, RECIPES |
| `.claude/skills/`, `skills-shared/` | Claude Code skills for this repo / templates for stack repos |

## Commands (verified)

```bash
scripts/check.sh                                                        # venv (Python 3.12) + install + pytest
.venv/bin/python -m pytest -q                                           # tests only
BRIDGE_TOKEN=dev-token-change-me-0123456789 .venv/bin/python examples/hello_stack.py   # serve on :8080
.venv/bin/python -m stack_kit doctor                                    # env/plugin check, never prints secrets
scripts/sync-kit.sh ../mt5-trader --skills                              # vendor into a stack repo
```

## Rules

- Runtime dependencies are fixed: fastapi, uvicorn, httpx, pydantic>=2. Do not add more.
- Every change needs tests; external HTTP is mocked (`httpx.MockTransport`, `httpx.ASGITransport`).
- Keep `docs/API.md` in sync with the public API; record ambiguous protocol decisions in its §14.
- Only document commands you actually ran.

## Never

- Commit secrets, tokens, chat ids or e-mail addresses.
- Show a token or secret in logs, error messages, the manifest or `doctor` output.
- Weaken `confirm=True`: no single-step confirmation on MCP, no reusable `confirm_id`.
- Remove fields from, or change the meaning of, protocol v1.
- Weaken the admin UI defaults (UI closed without identity), return stored secrets from an API, or add inline scripts/styles or external CDNs to UI pages.
- Run `git commit`/`git push` here; the owner reviews first.
