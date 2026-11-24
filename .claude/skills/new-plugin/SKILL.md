---
name: new-plugin
description: Scaffold a new plugin file from the stack_kit template and check that it loads. Use when someone wants to start a plugin in plugins/.
---

# New plugin

```bash
.venv/bin/python -m stack_kit new-plugin <name>        # plugins/<name>.py (never overwrites an existing file)
.venv/bin/python -m stack_kit tools                    # <name>.hello and <name>.reset must show up
.venv/bin/python -m stack_kit call <name>.hello '{"who": "Ada"}'
.venv/bin/python -m stack_kit doctor                   # a [FAIL] line if a plugin has an error
```

- `<name>`: `[a-z][a-z0-9_]*`. For a different folder use `--plugins-dir <path>` or `PLUGINS_DIR`.
- The `reset` tool in the template is a `confirm=True` example; keep this flag on tools that move money or change state.
- In this repo `plugins/` is in `.gitignore` (scratch area). For a permanent example use `examples/plugins/`.
