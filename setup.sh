#!/usr/bin/env bash
# Linux/macOS equivalent of setup.bat
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python scripts/setup.py "$@"
echo "Setup finished. Run ./start.sh"
