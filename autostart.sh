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
TRAY="$HOME/.config/systemd/user/cyberpad-indicator.service"   # "5.34 km" in the top bar
OLD_TRAY="$HOME/.config/autostart/cyberpad-indicator.desktop"   # earlier way of starting it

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
    # a dashboard started by hand would hold the port: stop it first (the service itself too,
    # so re-running this never leaves the port-killer racing a running service)
    systemctl --user stop cyberpad.service 2>/dev/null || true
    pid=$(ss -ltnp 2>/dev/null | grep ':8642 ' | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
    [ -n "$pid" ] && kill "$pid" && sleep 2
    systemctl --user daemon-reload
    systemctl --user enable --now cyberpad.service
    rm -f "$OLD_TRAY"; pkill -f "$DIR/indicator.py" || true
    cat > "$TRAY" <<TRAYEOF
[Unit]
Description=CyberPad today's distance in the top bar
After=graphical-session.target
PartOf=graphical-session.target

[Service]
ExecStart=/usr/bin/python3 $DIR/indicator.py
Restart=always
RestartSec=5

[Install]
WantedBy=graphical-session.target
TRAYEOF
    systemctl --user daemon-reload
    systemctl --user enable --now cyberpad-indicator.service
    echo "Autostart is on. The dashboard runs now and after every restart: http://127.0.0.1:8642/"
    ;;
  off)
    systemctl --user disable --now cyberpad.service 2>/dev/null || true
    systemctl --user disable --now cyberpad-indicator.service 2>/dev/null || true
    rm -f "$UNIT" "$TRAY" "$OLD_TRAY"
    systemctl --user daemon-reload
    echo "Autostart is off."
    ;;
  status)
    systemctl --user status cyberpad.service --no-pager | head -5
    systemctl --user status cyberpad-indicator.service --no-pager | head -3
    ;;
  *) echo "Usage: ./autostart.sh [on|off|status]"; exit 1 ;;
esac
