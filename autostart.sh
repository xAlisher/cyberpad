#!/usr/bin/env bash
# Start the CyberPad dashboard automatically when you log in (systemd user service).
#   ./autostart.sh          turn autostart on (and start it now)
#   ./autostart.sh off      turn it off
#   ./autostart.sh status   show whether it's running
# The dashboard then runs in the background; open http://127.0.0.1:8642/ or run ./run.sh.
set -euo pipefail
cd "$(dirname "$0")"
DIR="$(pwd)"
UNIT="$HOME/.config/systemd/user/cyberpad.service"

case "${1:-on}" in
  on)
    [ -x .venv/bin/python ] || { echo "Run ./run.sh once first (it sets things up)."; exit 1; }
    mkdir -p "$(dirname "$UNIT")"
    cat > "$UNIT" <<UNITEOF
[Unit]
Description=CyberPad dashboard (read-only walking pad monitor)
After=default.target

[Service]
WorkingDirectory=$DIR
ExecStart=$DIR/.venv/bin/python -u -m cyberpad.server --port 8642
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
UNITEOF
    # a dashboard started by hand would hold the port: stop it first
    pid=$(ss -ltnp 2>/dev/null | grep ':8642 ' | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
    [ -n "$pid" ] && kill "$pid" && sleep 2
    systemctl --user daemon-reload
    systemctl --user enable --now cyberpad.service
    echo "Autostart is on. The dashboard runs now and after every restart: http://127.0.0.1:8642/"
    ;;
  off)
    systemctl --user disable --now cyberpad.service 2>/dev/null || true
    rm -f "$UNIT"
    systemctl --user daemon-reload
    echo "Autostart is off."
    ;;
  status)
    systemctl --user status cyberpad.service --no-pager | head -5
    ;;
  *) echo "Usage: ./autostart.sh [on|off|status]"; exit 1 ;;
esac
