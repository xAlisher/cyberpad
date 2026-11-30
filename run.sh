#!/usr/bin/env bash
# Start the CyberPad dashboard. Sets up everything on first run, then opens the browser.
# Extra options are passed through, e.g.  ./run.sh --address AA:BB:CC:DD:EE:FF
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  echo "First run: setting up (one minute)…"
  if command -v uv >/dev/null 2>&1; then
    uv venv -q .venv && uv pip install -q --python .venv/bin/python -r requirements.txt
  else
    python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
  fi
fi

if ! systemctl is-active --quiet bluetooth 2>/dev/null; then
  echo "Note: the Bluetooth service is not running. Try:  sudo systemctl start bluetooth"
fi

PORT=8642
prev=""
for a in "$@"; do [ "$prev" = "--port" ] && PORT="$a"; prev="$a"; done
if curl -s -m 2 "http://127.0.0.1:$PORT/api/state" 2>/dev/null | grep -q '"conn"'; then
  echo "Dashboard is already running — opening it."
  xdg-open "http://127.0.0.1:$PORT/" >/dev/null 2>&1 || true
  exit 0
fi

if ss -ltn 2>/dev/null | grep -q ":$PORT "; then
  echo "Port $PORT is used by another program. Start on another port with:  ./run.sh --port 8643"
  exit 1
fi

exec .venv/bin/python -m cyberpad.server --port "$PORT" --open "$@"
