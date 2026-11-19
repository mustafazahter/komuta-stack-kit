---
name: extend-kit
description: Add or change a feature in stack_kit itself (registry, HTTP bridge, MCP, webhooks, Bridges, Telegram, CLI) with tests, docs and a vendor sync to stack repos. Use when the change belongs in the shared kit, not in one stack's plugins.
---

# Kit'e özellik ekle

1. Sözleşmeyi oku: `../docs/superpowers/specs/2026-11-19-komuta-stack-design.md` §7. Protokolü bozan değişiklik yapma; ek alan uyumludur, alan kaldırmak/anlam değiştirmek değildir.
2. Kodu `stack_kit/` içinde ilgili modüle yaz:
   - araç/stack/onay: `registry.py`, `confirm.py` · HTTP: `app.py` · MCP: `mcp.py`
   - olay/webhook/imza: `events.py` · köprü istemcisi: `bridges.py` · Telegram: `telegram.py`
   - ortam/sır: `settings.py`, `redact.py` · CLI: `cli.py`
   Yeni bağımlılık ekleme (yalnız fastapi, uvicorn, httpx, pydantic). Genel ad eklediysen `stack_kit/__init__.py` `__all__`'a ekle.
3. Test yaz (`tests/test_*.py`). Async test: `@pytest.mark.anyio`. HTTP: `fastapi.testclient.TestClient(create_app(stack, config=BridgeConfig(token=...), load_plugins=False))`. Dış HTTP: `httpx.MockTransport`.
4. Çalıştır:
   ```bash
   scripts/check.sh
   ```
5. Belgeleri güncelle: `docs/API.md` (her parametre; belirsiz kararı §14'e yaz), protokol değiştiyse `docs/PROTOCOL.md`, güvenlik etkisi varsa `docs/SECURITY.md`. README'ye yalnız çalıştırıp doğruladığın komutu yaz.
6. Stack repolarına dağıt (her biri için):
   ```bash
   scripts/sync-kit.sh ../mt5-trader
   ```
   Sonra o repoda testleri çalıştır.

Asla: token/secret'ı log, hata mesajı veya manifestte gösterme; `confirm` akışını gevşetme; MCP'ye tek adımlı onay ekleme.
