#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

if [ ! -t 1 ] && [ "$(uname -s)" = "Linux" ]; then
  for term in gnome-terminal x-terminal-emulator xfce4-terminal mate-terminal konsole; do
    if command -v "$term" >/dev/null 2>&1; then
      exec "$term" -- bash -c "'$(pwd)/build.sh'; echo ''; read -rp 'Press Enter to close...'"
    fi
  done
fi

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
