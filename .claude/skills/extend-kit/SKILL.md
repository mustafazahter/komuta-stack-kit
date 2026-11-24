---
name: extend-kit
description: Add or change a feature in stack_kit itself (registry, HTTP bridge, MCP, webhooks, Bridges, Telegram, CLI) with tests, docs and a vendor sync to stack repos. Use when the change belongs in the shared kit, not in one stack's plugins.
---

# Add a feature to the kit

1. Read the contract: `../docs/superpowers/specs/2026-11-19-komuta-stack-design.md` §7. Make no change that breaks the protocol; an added field is compatible, removing a field or changing its meaning is not.
2. Write the code in the matching module under `stack_kit/`:
   - tool/stack/confirmation: `registry.py`, `confirm.py` · HTTP: `app.py` · MCP: `mcp.py`
   - event/webhook/signature: `events.py` · bridge client: `bridges.py` · Telegram: `telegram.py`
   - env/secret: `settings.py`, `redact.py` · CLI: `cli.py`
   Do not add a new dependency (only fastapi, uvicorn, httpx, pydantic). If you added a public name, add it to `__all__` in `stack_kit/__init__.py`.
3. Write a test (`tests/test_*.py`). Async test: `@pytest.mark.anyio`. HTTP: `fastapi.testclient.TestClient(create_app(stack, config=BridgeConfig(token=...), load_plugins=False))`. External HTTP: `httpx.MockTransport`.
4. Run:
   ```bash
   scripts/check.sh
   ```
5. Update the docs: `docs/API.md` (every parameter; record an ambiguous decision in §14), `docs/PROTOCOL.md` if the protocol changed, `docs/SECURITY.md` if there is a security impact. Update the Turkish copies in `docs/tr/` and `README.tr.md` too. In the README write only commands you ran and verified.
6. Distribute to the stack repos (for each one):
   ```bash
   scripts/sync-kit.sh ../mt5-trader
   ```
   Then run the tests in that repo.

Never: show a token/secret in logs, error messages or the manifest; loosen the `confirm` flow; add single-step confirmation to MCP.
