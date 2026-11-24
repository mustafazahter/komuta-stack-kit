# CLAUDE.md — komuta-stack-kit

Shared developer kit and bridge library of Komuta stacks (`stack_kit`, protocol v1): a core that fits every project (tool registry, plugins, bridge, MCP, confirmation flow); channels and webhooks are optional modules. Stack repos copy this package with `scripts/sync-kit.sh` (vendor). Single source of truth: `../docs/superpowers/specs/2026-11-19-komuta-stack-design.md` §7.

## Map

- `stack_kit/` package (dependencies only fastapi, uvicorn, httpx, pydantic>=2)
  - `registry.py` `Stack`, `@tool`/`@hook`/`emit`, call + confirmation flow · `confirm.py` single-use `confirm_id`
  - `app.py` `create_app`/`run`/`BridgeConfig` (HTTP endpoints, auth, rate and body limits)
  - `mcp.py` `/mcp` JSON-RPC · `bridges.py` `Bridges` client · OPTIONAL: `events.py` event buffer, outgoing webhook, signatures
  - `settings.py` env/.env · `redact.py` secret masking · `cli.py` CLI
  - OPTIONAL channel module: `telegram.py` long-polling bot (example channel implementation; the core does not import it)
  - `gate.py` bridge gate (`BridgeGate`: switch /bridge, /mcp, /hook on/off, gate token)
- `tests/` pytest (external HTTP is always `httpx.MockTransport`/`ASGITransport`)
- `docs/` API, PROTOCOL, SECURITY, RECIPES in English, Turkish copies in `docs/tr/` (the admin panel is a separate repo: `../stack-ui`, `komuta-stack-ui`) · `examples/` runnable examples
- `.claude/skills/` skills of this repo · `skills-shared/` skill templates copied into stack repos
- `scripts/check.sh` tests · `scripts/sync-kit.sh` vendor

## Commands (all verified)

- Install + test: `scripts/check.sh` (or `uv venv --python 3.12 && uv pip install -e ".[dev]" && .venv/bin/python -m pytest`)
- Example server: `BRIDGE_TOKEN=dev-token-change-me-0123456789 .venv/bin/python examples/hello_stack.py`
- CLI: `.venv/bin/python -m stack_kit tools | call <name> '<json>' | doctor | new-plugin <name> | gate status|enable|disable|rotate|revoke`
- Vendor: `scripts/sync-kit.sh <stack-repo> [--skills]`

## Rules

- Python 3.12. Code identifiers are English. Documentation is English-primary (`README.md`, `docs/`); Turkish translations live in `README.tr.md` and `docs/tr/`. Agent-facing files (CLAUDE.md, AGENTS.md, SKILL.md) are English only.
- Every change is tested; keep `docs/API.md` current (ambiguous contract decisions go to §14). When you change an English doc, update its Turkish copy too.
- In the README and skills write only commands you ran and verified.

## Never do

- Do not commit secrets, tokens, chat ids or e-mail addresses (`.env` is ignored; `.env.example` stays empty).
- Do not show a token/secret in logs, error messages, the manifest or `doctor` output.
- Do not loosen the `confirm=True` flow; do not add single-step confirmation to MCP; do not make `confirm_id` reusable.
- Do not add a new runtime dependency (stack repos copy the kit as is).
- Do not remove a field from, or change the meaning of, protocol v1.
- Do not add a panel/HTML/CSS/JS, passwords or `cryptography` to the kit (the panel lives in the `komuta-stack-ui` package; `stack_kit` never depends on it).
- Do not run git commit/push in this repo (the user will review).
