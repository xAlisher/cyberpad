#!/usr/bin/env python3
"""Top-bar indicator: today's walking distance, e.g. "5.34 km".

Asks this computer's own CyberPad dashboard (127.0.0.1:8642) every 20 s; never talks to
the pad or anything else. Runs with the system Python (it needs GTK / AppIndicator from
the OS, not the project's .venv). Started at login by ./autostart.sh on.
"""

import json
import os
import threading
import urllib.request

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import AyatanaAppIndicator3 as AppIndicator, GLib, Gtk  # noqa: E402

URL = "http://127.0.0.1:8642"
POLL_S = 20
ICON_DIR = os.path.expanduser("~/.local/share/cyberpad/icons")
# A small footprint pair, in the top bar's light ink.
SVG = ('<svg width="22" height="22" viewBox="0 0 22 22" xmlns="http://www.w3.org/2000/svg">'
       '<g fill="{c}"><ellipse cx="7" cy="7.5" rx="2.6" ry="4"/><ellipse cx="7" cy="14.3" rx="2" ry="1.7"/>'
       '<ellipse cx="15" cy="10" rx="2.6" ry="4"/><ellipse cx="15" cy="16.8" rx="2" ry="1.7"/></g></svg>')
ICONS = {"cyberpad-idle": "#bbbbbb", "cyberpad-walking": "#2ecc71", "cyberpad-off": "#777777"}


def ensure_icons():
    os.makedirs(ICON_DIR, exist_ok=True)
    for name, color in ICONS.items():
        with open(os.path.join(ICON_DIR, name + ".svg"), "w") as f:
            f.write(SVG.format(c=color))


def get(path):
    with urllib.request.urlopen(URL + path, timeout=5) as r:
        return json.load(r)


def fetch():
    """-> (today dict or None, walking now?)"""
    try:
        today = (get("/api/daily?days=1") or [{}])[-1]
    except Exception:
        return None, False
    try:
        live = get("/api/state").get("live") or {}
        walking = bool((live.get("speed_kmh") or {}).get("value"))
    except Exception:
        walking = False
    return today, walking


class Indicator:
    def __init__(self):
        ensure_icons()
        self.ind = AppIndicator.Indicator.new("cyberpad-indicator", "cyberpad-off",
                                              AppIndicator.IndicatorCategory.APPLICATION_STATUS)
        self.ind.set_icon_theme_path(ICON_DIR)
        self.ind.set_status(AppIndicator.IndicatorStatus.ACTIVE)
        self.ind.set_label("… km", "00.00 km")
        menu = Gtk.Menu()
        self.info = Gtk.MenuItem(label="…")
        self.info.set_sensitive(False)
        menu.append(self.info)
        menu.append(Gtk.SeparatorMenuItem())
        dash = Gtk.MenuItem(label="Open dashboard")
        dash.connect("activate", lambda _: Gtk.show_uri_on_window(None, URL + "/", Gtk.get_current_event_time()))
        menu.append(dash)
        menu.show_all()
        self.ind.set_menu(menu)
        self.refresh()
        GLib.timeout_add_seconds(POLL_S, self.refresh)

    def refresh(self):
        threading.Thread(target=lambda: GLib.idle_add(self.apply, *fetch()), daemon=True).start()
        return True

    def apply(self, today, walking):
        if today is None:
            self.ind.set_icon_full("cyberpad-off", "CyberPad dashboard not running")
            self.ind.set_label("– km", "00.00 km")
            self.info.set_label("Dashboard not running")
            return False
        km = (today.get("distance_m") or 0) / 1000
        mins = round((today.get("duration_s") or 0) / 60)
        self.ind.set_icon_full("cyberpad-walking" if walking else "cyberpad-idle", "CyberPad today")
        self.ind.set_label(f"{km:.2f} km", "00.00 km")
        self.info.set_label(f"Today: {km:.2f} km · {mins} min · {today.get('steps') or 0:,} steps"
                            f" · {today.get('kcal') or 0} kcal" + (" · walking now" if walking else ""))
        return False


if __name__ == "__main__":
    Indicator()
    Gtk.main()
