#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo "============================================================"
echo "  BRC wallet — Personal Watch-Only Bitcoin Deck"
echo "  Binding strictly to Localhost: http://127.0.0.1:8000"
echo "============================================================"

exec ./venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
