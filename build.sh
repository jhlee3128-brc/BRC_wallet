#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"
ROOT_DIR="$(pwd)"
APP_NAME="BRC wallet"
OS_NAME="$(uname -s)"

if [ ! -t 1 ] && [ "$OS_NAME" = "Linux" ]; then
  for term in gnome-terminal x-terminal-emulator xfce4-terminal mate-terminal konsole; do
    if command -v "$term" >/dev/null 2>&1; then
      exec "$term" -- bash -c "'$ROOT_DIR/build.sh'; echo ''; read -rp 'Press Enter to close...'"
    fi
  done
fi

echo "============================================================"
echo "  ${APP_NAME} — Single Executable Builder (${OS_NAME})"
echo "============================================================"

if [ ! -x "./venv/bin/python" ]; then
  echo "[ERROR] Virtual environment not found. Run ./run.sh first."
  exit 1
fi

./venv/bin/pip install -q pyinstaller
./venv/bin/pyinstaller --clean -y brc-wallet.spec

if [ "$OS_NAME" = "Darwin" ]; then
  APP_BUNDLE="$ROOT_DIR/dist/${APP_NAME}.app"
  # Remove loose raw Unix binary so users only launch/alias the .app bundle with icon
  if [ -d "$APP_BUNDLE" ] && [ -f "$ROOT_DIR/dist/${APP_NAME}" ]; then
    rm -f "$ROOT_DIR/dist/${APP_NAME}"
  fi

  # Refresh macOS Finder & LaunchServices icon cache
  touch "$APP_BUNDLE"
  LSREG="/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
  if [ -x "$LSREG" ]; then
    "$LSREG" -f "$APP_BUNDLE" >/dev/null 2>&1 || true
  fi

  # Create Desktop Finder alias (inherits the .app bundle's .icns icon automatically)
  if command -v osascript >/dev/null 2>&1; then
    rm -f "$HOME/Desktop/${APP_NAME}"
    osascript -e "tell application \"Finder\" to make new alias file at desktop to POSIX file \"$APP_BUNDLE\"" >/dev/null 2>&1 || true
  fi

  echo "[DONE] Built macOS app: dist/${APP_NAME}.app"
  echo "[DONE] Desktop alias created: ~/Desktop/${APP_NAME}"
elif [ "$OS_NAME" = "Linux" ]; then
  APP_BIN="$ROOT_DIR/dist/${APP_NAME}"
  ICON_SRC_512="$ROOT_DIR/icons/brc-wallet-512.png"
  ICON_SRC_192="$ROOT_DIR/icons/brc-wallet-192.png"

  # Install icons into XDG hicolor theme
  mkdir -p "$HOME/.local/share/icons/hicolor/512x512/apps" "$HOME/.local/share/icons/hicolor/192x192/apps"
  [ -f "$ICON_SRC_512" ] && cp -f "$ICON_SRC_512" "$HOME/.local/share/icons/hicolor/512x512/apps/brc-wallet.png"
  [ -f "$ICON_SRC_192" ] && cp -f "$ICON_SRC_192" "$HOME/.local/share/icons/hicolor/192x192/apps/brc-wallet.png"
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
  fi

  # Create .desktop launcher (required on Linux for shortcut & dock icons)
  DESKTOP_ENTRY="[Desktop Entry]
Version=1.0
Type=Application
Name=${APP_NAME}
Comment=Personal Watch-Only Bitcoin Wallet
Exec=\"${APP_BIN}\"
Path=${ROOT_DIR}
Icon=${ICON_SRC_512}
Terminal=false
Categories=Finance;Utility;
StartupWMClass=BRCWallet"

  APPS_DIR="$HOME/.local/share/applications"
  mkdir -p "$APPS_DIR"
  printf '%s\n' "$DESKTOP_ENTRY" > "$APPS_DIR/brc-wallet.desktop"
  chmod +x "$APPS_DIR/brc-wallet.desktop"
  printf '%s\n' "$DESKTOP_ENTRY" > "$ROOT_DIR/dist/${APP_NAME}.desktop"
  chmod +x "$ROOT_DIR/dist/${APP_NAME}.desktop"

  DESKTOP_DIR=""
  if command -v xdg-user-dir >/dev/null 2>&1; then
    DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
  fi
  if [ -z "$DESKTOP_DIR" ] && [ -d "$HOME/Desktop" ]; then
    DESKTOP_DIR="$HOME/Desktop"
  fi
  if [ -n "$DESKTOP_DIR" ] && [ -d "$DESKTOP_DIR" ]; then
    DESKTOP_FILE="$DESKTOP_DIR/${APP_NAME}.desktop"
    printf '%s\n' "$DESKTOP_ENTRY" > "$DESKTOP_FILE"
    chmod +x "$DESKTOP_FILE"
    if command -v gio >/dev/null 2>&1; then
      gio set "$DESKTOP_FILE" metadata::trusted true >/dev/null 2>&1 || true
    fi
    echo "[DONE] Desktop shortcut created: $DESKTOP_FILE"
  fi

  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
  fi

  echo "[DONE] Built executable: dist/${APP_NAME}"
  echo "[DONE] App menu shortcut created: $APPS_DIR/brc-wallet.desktop"
else
  echo "[DONE] Built executable: dist/${APP_NAME}"
fi
