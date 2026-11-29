#!/usr/bin/env bash
set -e

APP_DIR="/home/brc/projects/btc-watchonly"
URL="http://127.0.0.1:8000"
LOG_FILE="/tmp/cyber_watch_btc.log"
PID_FILE="/tmp/cyber_watch_btc.pid"

cd "$APP_DIR"

is_server_up() {
  ./venv/bin/python -c "
import urllib.request
urllib.request.urlopen('$URL/api/node/status', timeout=1.5)
" >/dev/null 2>&1
}

if ! is_server_up; then
  nohup ./venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 >"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  for _ in $(seq 1 30); do
    if is_server_up; then
      break
    fi
    sleep 0.25
  done
fi

xdg-open "$URL" >/dev/null 2>&1 &
