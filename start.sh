#!/usr/bin/env sh
# Starts the app on macOS/Linux: uses .venv if it exists, then opens http://localhost:8000
cd "$(dirname "$0")"
[ -f .venv/bin/activate ] && . .venv/bin/activate
python server.py
