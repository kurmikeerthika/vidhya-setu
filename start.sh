#!/usr/bin/env bash
# Linux/macOS equivalent of start.bat
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || { echo "Run ./setup.sh first."; exit 1; }
exec .venv/bin/python scripts/run.py "$@"
