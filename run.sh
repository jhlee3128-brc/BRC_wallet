#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo "============================================================"
echo "  BRC wallet — Personal Watch-Only Bitcoin Deck"
echo "  Binding strictly to Localhost: http://127.0.0.1:8000"
echo "============================================================"

# [1/4] Check and install OS prerequisites (Python 3.12, venv, zbar, curl, unzip)
echo "[1/4] Checking OS packages and Python environment..."
OS_TYPE="$(uname -s)"
if [ "$OS_TYPE" = "Linux" ]; then
  if ! command -v python3 >/dev/null 2>&1 || ! python3 -m venv --help >/dev/null 2>&1; then
    echo "[SETUP] Installing Python3, venv, pip, and libzbar0..."
    if command -v apt-get >/dev/null 2>&1; then
      sudo apt-get update && sudo apt-get install -y python3 python3-venv python3-pip libzbar0 curl unzip
    elif command -v dnf >/dev/null 2>&1; then
      sudo dnf install -y python3 python3-pip zbar curl unzip
    elif command -v pacman >/dev/null 2>&1; then
      sudo pacman -Sy --noconfirm python python-pip zbar curl unzip
    fi
  fi
elif [ "$OS_TYPE" = "Darwin" ]; then
  if ! command -v python3.12 >/dev/null 2>&1 && ! command -v python3 >/dev/null 2>&1; then
    if command -v brew >/dev/null 2>&1; then
      echo "[SETUP] Installing Python 3.12 and zbar via Homebrew..."
      brew install python@3.12 zbar
    else
      echo "[ERROR] Python 3 is required. Install Homebrew (https://brew.sh) or Python 3.12 from python.org."
      exit 1
    fi
  fi
fi

# [2/4] Ensure bundled fonts and .env file exist
echo "[2/4] Checking fonts and .env configuration..."
if [ ! -f "frontend/fonts/JetBrainsMono-Regular.woff2" ]; then
  echo "[SETUP] Downloading JetBrains Mono webfont..."
  mkdir -p frontend/fonts
  TMP_ZIP="/tmp/jbmono.zip"
  TMP_DIR="/tmp/jbmono_ext"
  curl -fL "https://github.com/JetBrains/JetBrainsMono/releases/download/v2.304/JetBrainsMono-2.304.zip" -o "$TMP_ZIP"
  rm -rf "$TMP_DIR" && mkdir -p "$TMP_DIR"
  unzip -q "$TMP_ZIP" -d "$TMP_DIR"
  for w in Regular Medium SemiBold Bold; do
    cp "$TMP_DIR/fonts/webfonts/JetBrainsMono-${w}.woff2" frontend/fonts/
  done
  rm -rf "$TMP_ZIP" "$TMP_DIR"
fi

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  cp ".env.example" ".env"
  echo "[INFO] Created .env from .env.example."
fi

# [3/4] Create virtual environment and install dependencies
echo "[3/4] Checking virtual environment and packages..."
if [ ! -x "./venv/bin/python" ]; then
  echo "[SETUP] Creating Python virtual environment..."
  if command -v python3.12 >/dev/null 2>&1; then
    python3.12 -m venv venv
  else
    python3 -m venv venv
  fi
  ./venv/bin/python -m pip install --upgrade pip
  ./venv/bin/pip install -r requirements.txt
fi

# [4/4] Launch BRC wallet
echo "[4/4] Starting BRC wallet..."
exec ./venv/bin/python app_launcher.py
