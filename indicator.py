#!/usr/bin/env python3
"""Top-bar indicator: today's walking distance, e.g. "5.34 km", plus Pause / Resume.

Asks this computer's own CyberPad dashboard (127.0.0.1:8642) every 20 s (every 2 s while a
command runs). Pause and Resume go through the dashboard's /api/control, the same route and
the same safety limits as the dashboard's buttons; this file never talks to the pad itself. Runs with the system Python (it needs GTK / AppIndicator from
the OS, not the project's .venv). Started at login by ./autostart.sh on.
"""

import json
import os
import threading
import urllib.error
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


def post_control(action):
    req = urllib.request.Request(URL + "/api/control", data=json.dumps({"action": action}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-CyberPad": "1", "Origin": URL})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return {"error": json.load(e).get("error", str(e))}
        except Exception:
            return {"error": str(e)}
    except Exception as e:
        return {"error": f"dashboard not reachable ({e})"}


def fetch():
    """-> (today dict or None, state dict or {})"""
    try:
        today = (get("/api/daily?days=1") or [{}])[-1]
    except Exception:
        return None, {}
    try:
        state = get("/api/state")
    except Exception:
        state = {}
    return today, state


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
        self.msg = Gtk.MenuItem(label="")
        self.msg.set_sensitive(False)
        menu.append(self.msg)
        menu.append(Gtk.SeparatorMenuItem())
        self.pause = Gtk.MenuItem(label="❚❚  Pause")
        self.pause.connect("activate", lambda _: self.send("pause"))
        menu.append(self.pause)
        self.resume = Gtk.MenuItem(label="▶  Resume")
        self.resume.connect("activate", lambda _: self.send("resume"))
        menu.append(self.resume)
        menu.append(Gtk.SeparatorMenuItem())
        dash = Gtk.MenuItem(label="Open dashboard")
        dash.connect("activate", lambda _: Gtk.show_uri_on_window(None, URL + "/", Gtk.get_current_event_time()))
        menu.append(dash)
        menu.show_all()
        self.msg.hide()
        self.busy = False
        self.ind.set_menu(menu)
        self.refresh()
        GLib.timeout_add_seconds(POLL_S, self.refresh)

    def refresh(self):
        threading.Thread(target=lambda: GLib.idle_add(self.apply, *fetch()), daemon=True).start()
        return True

    def send(self, action):
        if self.busy:
            return
        self.busy = True
        self.say("Pausing…" if action == "pause" else "Resuming: starting the belt, then speed and incline…")
        self.pause.set_sensitive(False)
        self.resume.set_sensitive(False)

        def work():
            r = post_control(action)
            GLib.idle_add(self.done, action, r)
        threading.Thread(target=work, daemon=True).start()

    def done(self, action, r):
        self.busy = False
        if r.get("error"):
            self.say(("Pause" if action == "pause" else "Resume") + f" didn't work: {r['error']}")
        elif action == "resume":
            self.say(f"Resumed: {r['speed']:g} km/h, {r['incline']:g} %")
        else:
            self.say("Paused. Resume brings back this speed and incline.")
        self.refresh()
        return False

    def say(self, text):
        self.msg.set_label(text)
        self.msg.set_visible(bool(text))

    def apply(self, today, state):
        conn = (state.get("conn") or {}).get("state") == "connected"
        ctl = state.get("control") or {}
        walking = bool(((state.get("live") or {}).get("speed_kmh") or {}).get("value")) and conn
        saved = ctl.get("saved")
        if not self.busy:
            self.pause.set_sensitive(walking and bool(ctl.get("available")))
            self.resume.set_sensitive(conn and bool(ctl.get("available")) and bool(saved) and not ctl.get("resuming"))
        self.resume.set_label("▶  Resume" + (f"  ({saved['speed']:g} km/h · {saved['incline']:g} %)" if saved else "  (nothing saved yet)"))
        if not conn and not self.busy:
            self.pause.set_label("❚❚  Pause  (pad not connected)")
        else:
            self.pause.set_label("❚❚  Pause")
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
