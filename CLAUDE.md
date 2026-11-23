# CLAUDE.md — komuta-stack-kit

Komuta stack'lerinin ortak geliştirici kiti ve köprü kütüphanesi (`stack_kit`, protokol v1): her projeye uyan çekirdek (araç kaydı, plugin, köprü, MCP, onay akışı); kanal ve webhook isteğe bağlı modüldür. Stack repoları bu paketi `scripts/sync-kit.sh` ile kopyalar (vendor). Tek doğruluk kaynağı: `../docs/superpowers/specs/2026-11-19-komuta-stack-design.md` §7.

## Harita

- `stack_kit/` paket (bağımlılık yalnız fastapi, uvicorn, httpx, pydantic>=2)
  - `registry.py` `Stack`, `@tool`/`@hook`/`emit`, çağrı + onay akışı · `confirm.py` tek kullanımlık `confirm_id`
  - `app.py` `create_app`/`run`/`BridgeConfig` (HTTP uçları, kimlik, hız ve gövde sınırı)
  - `mcp.py` `/mcp` JSON-RPC · `bridges.py` `Bridges` istemcisi · İSTEĞE BAĞLI: `events.py` olay tamponu, giden webhook, imzalar
  - `settings.py` env/.env · `redact.py` sır maskeleme · `cli.py` CLI
  - İSTEĞE BAĞLI kanal modülü: `telegram.py` uzun polling bot (örnek kanal uygulaması; çekirdek onu import etmez)
  - `gate.py` köprü kapısı (`BridgeGate`: /bridge, /mcp, /hook aç/kapat, kapı token'ı)
- `tests/` pytest (dış HTTP her zaman `httpx.MockTransport`/`ASGITransport`)
- `docs/` API, PROTOCOL, SECURITY, RECIPES (yönetim paneli ayrı repo: `../stack-ui`, `komuta-stack-ui`) · `examples/` çalışır örnekler
- `.claude/skills/` bu repo becerileri · `skills-shared/` stack repolarına kopyalanan beceri şablonları
- `scripts/check.sh` test · `scripts/sync-kit.sh` vendor

## Komutlar (hepsi doğrulandı)

- Kurulum + test: `scripts/check.sh` (ya da `uv venv --python 3.12 && uv pip install -e ".[dev]" && .venv/bin/python -m pytest`)
- Örnek sunucu: `BRIDGE_TOKEN=dev-token-change-me-0123456789 .venv/bin/python examples/hello_stack.py`
- CLI: `.venv/bin/python -m stack_kit tools | call <ad> '<json>' | doctor | new-plugin <ad> | gate status|enable|disable|rotate|revoke`
- Vendor: `scripts/sync-kit.sh <stack-repo> [--skills]`

## Kurallar

- Python 3.12. Kod tanımlayıcıları İngilizce, belgeler Türkçe (README.en.md İngilizce).
- Her değişiklik testli; `docs/API.md` güncel (sözleşmede belirsiz kararlar §14'e).
- README ve becerilere yalnız çalıştırıp doğruladığın komutu yaz.

## Asla yapma

- Sır, token, chat id, e-posta commit'leme (`.env` ignore'da; `.env.example` boş kalır).
- Token/secret'ı log, hata mesajı, manifest veya `doctor` çıktısında gösterme.
- `confirm=True` akışını gevşetme; MCP'ye tek adımlı onay ekleme; `confirm_id`'yi çok kullanımlık yapma.
- Yeni çalışma zamanı bağımlılığı ekleme (stack repoları kiti olduğu gibi kopyalıyor).
- Protokol v1'de alan kaldırma veya anlam değiştirme.
- Kit'e panel/HTML/CSS/JS, parola veya `cryptography` eklemek (panel `komuta-stack-ui` paketindedir; `stack_kit` ona bağımlı olmaz).
- Bu repoda git commit/push (kullanıcı kontrol edecek).
