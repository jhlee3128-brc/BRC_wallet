#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo "============================================================"
echo "  BRC wallet — Optional Single Executable Builder"
echo "============================================================"

if [ ! -x "./venv/bin/python" ]; then
  echo "[ERROR] Virtual environment not found. Run ./run.sh first."
  exit 1
fi

./venv/bin/pip install pyinstaller
./venv/bin/pyinstaller --clean -y brc-wallet.spec

echo "[DONE] Built executable: dist/brc-wallet"
