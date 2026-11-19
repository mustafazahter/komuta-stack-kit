#!/usr/bin/env bash
# Create .venv with Python 3.12 (if missing), install the kit with dev extras, run the tests.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[[ -d .venv ]] || uv venv --python 3.12
uv pip install -q -e ".[dev]"
.venv/bin/python -m pytest "$@"
