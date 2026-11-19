---
name: new-plugin
description: Scaffold a new plugin file from the stack_kit template and check that it loads. Use when someone wants to start a plugin in plugins/.
---

# Yeni plugin

```bash
.venv/bin/python -m stack_kit new-plugin <ad>          # plugins/<ad>.py (var olanı ezmez)
.venv/bin/python -m stack_kit tools                    # <ad>.hello ve <ad>.reset görünmeli
.venv/bin/python -m stack_kit call <ad>.hello '{"who": "Ada"}'
.venv/bin/python -m stack_kit doctor                   # plugin hatası varsa [FAIL] satırı
```

- `<ad>`: `[a-z][a-z0-9_]*`. Farklı klasör için `--plugins-dir <yol>` veya `PLUGINS_DIR`.
- Şablondaki `reset` aracı `confirm=True` örneğidir; para/durum değiştiren araçlarda bu bayrağı koru.
- Bu repoda `plugins/` `.gitignore` içindedir (deneme alanı). Kalıcı örnek için `examples/plugins/` kullan.
