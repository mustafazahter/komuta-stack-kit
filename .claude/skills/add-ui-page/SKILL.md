---
name: add-ui-page
description: Add or change a page, component or helper of the shared admin UI in this kit (stack_kit/ui, stack_kit/ui_assets) with tests and docs/UI.md. Use when the shared design language or the /ui infrastructure itself must change.
---

# Kit arayüzüne sayfa/bileşen ekle

- Python: `stack_kit/ui/__init__.py` (`mount_ui`, kimlik, CSRF, router'lar), `identity.py` (Komuta JWT), `stores.py` (sır/ayar depoları).
- Tasarım: `stack_kit/ui_assets/komuta-ui.css` (belirteçler + bileşenler), `komuta-ui.js` (`window.KUI`), `icons.svg`, `example/index.html` + `example.js`, `example/components.html` (galeri).

1. Yeni bileşen: CSS'e belirteç kullanarak ekleyin (sabit renk yazmayın; açık ve koyu temada çalışmalı), galeriye (`example/components.html`) bir örnek koyun, `docs/UI.md` §6 tablosuna yazın.
2. Satır içi script/style yok (CSP); dış istek yok; vurgu platin/çelik mavisi; altın/kahve/turuncu/bej/mor yok; dokunma hedefi ≥ 44 px; `:focus-visible` halkası.
3. Test ve elle bakış:
   ```bash
   .venv/bin/python -m pytest -q tests/test_ui.py
   UI_AUTH=password UI_PASSWORD=change-me-please BRIDGE_TOKEN=dev-token-change-me-0123456789 \
   DATA_DIR=/tmp/ui-demo-data .venv/bin/python examples/ui_stack.py
   ```
   `http://127.0.0.1:8080/ui/` ve `/ui/components.html`: açık + koyu tema, 375 px genişlik.
4. Tüm testler: `scripts/check.sh`. Ardından stack repolarına `scripts/sync-kit.sh <repo> [--skills]` (arayüz dosyaları da kopyalanır; stack'te farklılaşmış bir skill ezilmez, kit sürümü `SKILL.md.kit-new` olarak yanına bırakılır).
5. `mount_ui` parametre eklerken geriye uyumlu kalın (anahtar kelime, varsayılanlı); `docs/UI.md` §3 tablosunu güncelleyin.
