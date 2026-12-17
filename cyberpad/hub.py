"""Central state: turns raw characteristic bytes into the dashboard snapshot."""

import time
from collections import deque

from . import ftms
from .hrm import parse_heart_rate
from .journeys import Journeys
from .control import PadControl

HR_FRESH_S = 5     # a heart-rate reading older than this is not attached to treadmill samples
HR_STALE_S = 15    # ... and older than this is shown as not live
CADENCE_WINDOW_S = 30   # steps/min averaged over this much walking time (pad's elapsed clock)
CADENCE_MIN_S = 10      # ... and shown only once this much is in the window
from .uuids import CHARACTERISTICS, short

# Labels for live fields; source is 'ftms', 'vendor' or 'calculated'.
FIELD_LABELS = {
    "speed_kmh": "Speed", "avg_speed_kmh": "Avg speed", "distance_m": "Distance",
    "incline_pct": "Incline", "ramp_angle_deg": "Ramp angle", "elev_gain_pos_m": "Elevation gain",
    "elev_gain_neg_m": "Elevation loss", "pace_s": "Pace", "avg_pace_s": "Avg pace",
    "energy_total_kcal": "Calories", "energy_per_hour_kcal": "Calories / hour",
    "energy_per_min_kcal": "Calories / min", "heart_rate_bpm": "Pad heart rate", "met": "MET",
    "elapsed_s": "Time", "remaining_s": "Time left", "force_on_belt_n": "Force on belt",
    "power_w": "Power", "steps": "Steps", "pace_calc": "Pace", "hr_bpm": "Heart rate",
    "cadence_spm": "Cadence", "music_bpm": "Music",
}

INFO_CHARS = {"2a29": "manufacturer", "2a24": "model", "2a26": "firmware", "2a28": "software",
              "2a27": "hardware", "2a25": "serial"}


class Hub:
    def __init__(self, sessions, on_change=None):
        self.sessions = sessions
        self.on_change = on_change or (lambda: None)
        self.conn = {"state": "starting", "device": None, "address": None, "since": time.time()}
        self.info, self.ranges, self.features = {}, {}, None
        self.live = {}          # key -> {value, unit, label, source, ever_nonzero}
        self.live_updated = None
        self.events = []
        self.raw = {}           # uuid -> row
        self.machine_running = None
        self.hr_conn = {"state": "off", "device": None, "address": None, "since": time.time()}
        self.hr_info = {}
        self._cad = deque()     # (elapsed_s, steps) for the cadence window
        self.control = PadControl(self._control_state)
        self.hr_updated = None
        self.journeys = Journeys()
        self._jmark = None          # (today walk number, overall done count) last seen
        self.just_completed = None  # {"kind", "title", "t"} for a short celebration in the UI

    # ---- link callbacks ------------------------------------------------------------
    def set_conn(self, state, **info):
        if state != self.conn["state"]:
            self.conn = {"state": state, "since": time.time(),
                         "device": info.get("device", self.conn.get("device")),
                         "address": info.get("address", self.conn.get("address"))}
            self.on_change()

    # ---- heart-rate link callbacks -----------------------------------------------------
    def set_hr_conn(self, state, **info):
        if state != self.hr_conn["state"]:
            self.hr_conn = {"state": state, "since": time.time(),
                            "device": info.get("device", self.hr_conn.get("device")),
                            "address": info.get("address", self.hr_conn.get("address"))}
            self.on_change()

    def on_hr_info(self, key, value):
        self.hr_info[key] = value
        self.on_change()

    def on_hr(self, data):
        try:
            r = parse_heart_rate(data)
        except Exception as e:  # noqa: BLE001
            self.add_event("parse", f"Could not decode heart rate ({data.hex()}): {e}", notify=False)
            return
        if r["contact"] is False or r["bpm"] == 0:
            self.live.pop("hr_bpm", None)   # strap off the wrist: show nothing rather than a fake 0
        else:
            self._set("hr_bpm", r["bpm"], "bpm", "whoop")
            self.hr_updated = time.time()
        self.on_change()

    def fresh_hr(self):
        if self.hr_updated and time.time() - self.hr_updated <= HR_FRESH_S and "hr_bpm" in self.live:
            return self.live["hr_bpm"]["value"]
        return None

    def on_gatt(self, table):
        for row in table:
            r = self.raw.setdefault(row["uuid"], {"hex": None, "t": None, "count": 0})
            r.update(row)
        self.on_change()

    def _raw(self, uuid, data):
        s = short(uuid)
        r = self.raw.setdefault(uuid, {"uuid": uuid, "short": s, "props": [], "service": "",
                                       "name": CHARACTERISTICS.get(s, "Unknown (vendor)"), "count": 0})
        r["hex"], r["t"] = data.hex(" "), time.time()
        r["count"] = r.get("count", 0) + 1
        return s

    def on_read(self, uuid, data):
        s = self._raw(uuid, data)
        try:
            if s in INFO_CHARS:
                self.info[INFO_CHARS[s]] = data.decode("utf-8", "replace").strip("\x00 ")
            elif s == "2acc":
                self.features = ftms.parse_machine_feature(data)
            elif s == "2ad4":
                self.ranges["speed"] = ftms.parse_speed_range(data)
            elif s == "2ad5":
                self.ranges["incline"] = ftms.parse_incline_range(data)
            elif s == "2ad7":
                self.ranges["heart_rate"] = ftms.parse_hr_range(data)
            elif s == "2ad3":
                st = ftms.parse_training_status(data)
                self.add_event("training", f"Training status: {st['status']}", notify=False)
        except Exception as e:  # noqa: BLE001
            self.add_event("parse", f"Could not decode {s}: {e}", notify=False)
        self.on_change()

    def on_notify(self, uuid, data):
        s = self._raw(uuid, data)
        try:
            if s == "2acd":
                self._treadmill(data)
            elif s == "2ad3":
                st = ftms.parse_training_status(data)
                self.add_event("training", f"Training status: {st['status']}" + (f" — {st['string']}" if st["string"] else ""), notify=False)
            elif s == "2ada":
                ms = ftms.parse_machine_status(data)
                self.add_event("machine", ms["text"], notify=False)
                if ms["code"] == 0x02 and "Stopped" in ms["text"]:
                    self.sessions.close()
        except Exception as e:  # noqa: BLE001
            self.add_event("parse", f"Could not decode {s} ({data.hex()}): {e}", notify=False)
        self.on_change()

    def on_disconnect(self):
        self.sessions.close()
        self.control.belt_stopped()
        self.on_change()

    # ---- parsing -------------------------------------------------------------------
    def _set(self, key, value, unit, source):
        cur = self.live.get(key, {"ever_nonzero": False})
        self.live[key] = {"value": value, "unit": unit, "label": FIELD_LABELS.get(key, key), "source": source,
                          "ever_nonzero": cur["ever_nonzero"] or bool(value)}

    def _treadmill(self, data):
        p = ftms.parse_treadmill_data(data)
        for k, v in p["fields"].items():
            self._set(k, v, p["units"][k], "ftms")
        for k in p["unavailable"]:
            self.live.pop(k, None)
        ext = ftms.apply_urevo_extension(p)
        for k, v in ext.items():
            self._set(k, v, "", "vendor")
        sp = p["fields"].get("speed_kmh")
        if sp:
            self._set("pace_calc", round(3600 / sp), "s/km", "calculated")
        elif sp is not None:
            self.live.pop("pace_calc", None)
        self._cadence(p["fields"].get("elapsed_s"), ext.get("steps"), sp)
        self.control.observe(sp, p["fields"].get("incline_pct"))
        self.live_updated = time.time()
        merged = dict(p["fields"], **ext)
        merged["hr_bpm"] = self.fresh_hr()
        self.sessions.feed(merged, device=self.conn.get("device") or "")

    def _cadence(self, el, steps, speed):
        """Steps per minute from the pad's step counter over the last 30 s of walking time.
        One step per beat, so the same number is the music tempo in BPM."""
        if el is None or steps is None:
            return
        w = self._cad
        if w and (el < w[-1][0] or steps < w[-1][1]):
            w.clear()                                   # new walk: counters reset
        w.append((el, steps))
        while el - w[0][0] > CADENCE_WINDOW_S:
            w.popleft()
        span = el - w[0][0]
        if not speed or span < CADENCE_MIN_S:
            if not speed:
                w.clear()
            self.live.pop("cadence_spm", None)
            self.live.pop("music_bpm", None)
            return
        spm = round((steps - w[0][1]) * 60 / span)
        self._set("cadence_spm", spm, "steps/min", "calculated")
        self._set("music_bpm", spm, "BPM", "calculated")
        self.live["music_bpm"]["note"] = f"also fits {round(spm / 2)} or {spm * 2} BPM songs" if spm else ""

    def _control_state(self):
        """What the pad reports right now; speed is None unless the reading is fresh."""
        fresh = self.live_updated and time.time() - self.live_updated < 3 and self.conn.get("state") == "connected"
        val = lambda k: (self.live.get(k) or {}).get("value") if fresh else None  # noqa: E731
        return {"speed": val("speed_kmh"), "incline": val("incline_pct"), "ranges": self.ranges}

    def add_event(self, kind, text, notify=True):
        if self.events and self.events[-1]["text"] == text and kind == "training":
            return
        self.events.append({"t": time.time(), "kind": kind, "text": text})
        self.events = self.events[-100:]
        if notify:
            self.on_change()

    def _celebrate(self, j):
        t, o = j.get("today"), j.get("overall")
        mark = (t["number"] if t else 0, o["done_count"] if o else 0)
        if self._jmark is not None and mark != self._jmark:
            if t and mark[0] > self._jmark[0] and t["completed_today"]:
                w = t["completed_today"][-1]
                self._announce("walk", f"{w['flag']} {w['from']} → {w['to']} ({w['km']:.1f} km)")
            if o and mark[1] > self._jmark[1]:
                done = o["done"][0] if o["done"] else None
                if done:
                    self._announce("journey", f"{done.get('emoji', '')} {done['name']} ({done['km']:g} km)")
        self._jmark = mark

    def _announce(self, kind, title):
        self.just_completed = {"kind": kind, "title": title, "t": time.time()}
        self.add_event("journey", ("🎉 Walk complete: " if kind == "walk" else "🏆 Journey complete: ") + title, notify=False)

    # ---- output --------------------------------------------------------------------
    def snapshot(self):
        summ = self.sessions.summary()
        jstate = self.journeys.state(summ["lifetime"]["distance_m"], summ["today"]["distance_m"])
        self._celebrate(jstate)
        hr = self.live.get("hr_bpm")
        if hr is not None:
            hr["stale"] = not self.hr_updated or time.time() - self.hr_updated > HR_STALE_S
        return {
            "hr_conn": self.hr_conn,
            "hr_info": self.hr_info,
            "conn": self.conn, "control": {"available": self.control.available,
                                                     "targets": {k: v[0] for k, v in self.control.targets.items()},
                                                     "saved": self.control.saved, "resuming": self.control.resuming},
            "info": self.info,
            "ranges": self.ranges,
            "features": self.features,
            "live": self.live,
            "live_updated": self.live_updated,
            "events": self.events[-50:],
            "raw": sorted(self.raw.values(), key=lambda r: (r.get("service", ""), r.get("short", ""))),
            "sessions": summ,
            "journeys": jstate,
            "just_completed": self.just_completed,
            "now": time.time(),
            "version": getattr(self, "version", ""),
        }
