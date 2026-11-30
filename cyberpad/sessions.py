"""Local session log (SQLite). A 'session' is one walk as the pad counts it.

The pad's distance / calories / elapsed time / steps are cumulative from when the belt was started,
so a session row simply tracks the latest of those values. The row is written every few seconds,
so a crash or the pad falling asleep loses at most a few seconds.

Session boundaries:
  - opens when the belt moves (speed > 0);
  - closes when the pad's elapsed time jumps backwards (counters reset), when the pad reports
    "stopped by user", when the link drops, or after IDLE_CLOSE_S without the clock moving;
  - a just-closed session is re-opened if the pad keeps counting from where it left off within
    RESUME_WINDOW_S (e.g. a short Bluetooth drop or a pause).
Very short sessions (< MIN_KEEP_S and no distance) are discarded.
"""

import datetime as dt
import sqlite3
import time

IDLE_CLOSE_S = 300
RESUME_WINDOW_S = 600
MIN_KEEP_S = 20
PERSIST_EVERY_S = 5


class SessionLog:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                start REAL NOT NULL, end REAL NOT NULL,
                duration_s INTEGER DEFAULT 0, distance_m INTEGER DEFAULT 0,
                kcal INTEGER DEFAULT 0, steps INTEGER, max_incline REAL, max_speed REAL,
                device TEXT)"""
        )
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS samples (
                session_id INTEGER NOT NULL, t REAL NOT NULL, elapsed_s INTEGER,
                speed_kmh REAL, incline_pct REAL, distance_m INTEGER, steps INTEGER, kcal INTEGER)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS samples_sid ON samples(session_id, t)")
        for table, col, typ in (("samples", "hr_bpm", "INTEGER"), ("sessions", "avg_hr", "INTEGER"),
                                ("sessions", "max_hr", "INTEGER")):
            if col not in [r[1] for r in self.db.execute(f"PRAGMA table_info({table})")]:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        self.db.commit()
        self.current = None       # dict for the open session
        self.last_closed = None   # dict for resume detection (also survives an app restart)
        cols = ["id", "start", "end", "duration_s", "distance_m", "kcal", "steps", "max_incline", "max_speed", "device"]
        row = self.db.execute(f"SELECT {','.join(cols)} FROM sessions ORDER BY end DESC LIMIT 1").fetchone()
        if row:
            self.last_closed = dict(zip(cols, row))
        self._last_persist = 0.0
        self._clock_moved_at = 0.0

    # ---- feeding -----------------------------------------------------------------
    def feed(self, f: dict, device: str = "", now: float | None = None) -> None:
        now = time.time() if now is None else now
        el = f.get("elapsed_s")
        speed = f.get("speed_kmh") or 0

        if self.current and el is not None and el + 2 < self.current["duration_s"]:
            self.close(now)  # pad counters reset

        if self.current is None:
            if speed <= 0:
                return
            lc = self.last_closed
            if lc and el is not None and el >= lc["duration_s"] and now - lc["end"] < RESUME_WINDOW_S:
                self.current, self.last_closed = lc, None
                self._ensure_row(lc)
            else:
                self.current = {"id": None, "start": now - (el or 0), "end": now, "duration_s": 0,
                                "distance_m": 0, "kcal": 0, "steps": None, "max_incline": None,
                                "max_speed": 0.0, "device": device}
            self._clock_moved_at = now

        c = self.current
        if el is not None and el != c["duration_s"]:
            self._clock_moved_at = now
            c["duration_s"] = el
            self._ensure_row(c)
            self.db.execute(
                "INSERT INTO samples (session_id, t, elapsed_s, speed_kmh, incline_pct, distance_m, steps, kcal, hr_bpm) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (c["id"], now, el, speed, f.get("incline_pct"), f.get("distance_m"), f.get("steps"),
                 f.get("energy_total_kcal"), f.get("hr_bpm")))
        c["end"] = now
        if f.get("distance_m") is not None:
            c["distance_m"] = f["distance_m"]
        if f.get("energy_total_kcal") is not None:
            c["kcal"] = f["energy_total_kcal"]
        if f.get("steps") is not None:
            c["steps"] = f["steps"]
        if f.get("incline_pct") is not None:
            c["max_incline"] = max(c["max_incline"] or f["incline_pct"], f["incline_pct"])
        c["max_speed"] = max(c["max_speed"] or 0, speed)

        if now - self._clock_moved_at > IDLE_CLOSE_S:
            self.close(now)
        elif now - self._last_persist >= PERSIST_EVERY_S:
            self._persist(now)

    def close(self, now: float | None = None) -> None:
        if not self.current:
            return
        c = self.current
        self.current = None
        if c["duration_s"] < MIN_KEEP_S and not c["distance_m"]:
            if c["id"] is not None:
                self.db.execute("DELETE FROM sessions WHERE id=?", (c["id"],))
                self.db.execute("DELETE FROM samples WHERE session_id=?", (c["id"],))
                self.db.commit()
            return
        self._persist(now or time.time(), c)
        self.last_closed = c

    # ---- storage -----------------------------------------------------------------
    def _ensure_row(self, c: dict):
        if c["id"] is None:
            cur = self.db.execute("INSERT INTO sessions(start, end, device) VALUES (?,?,?)",
                                  (c["start"], c["end"], c["device"]))
            c["id"] = cur.lastrowid

    def _persist(self, now: float, c: dict | None = None):
        c = c or self.current
        if not c:
            return
        self._ensure_row(c)
        avg_hr, max_hr = self.db.execute(
            "SELECT ROUND(AVG(hr_bpm)), MAX(hr_bpm) FROM samples WHERE session_id=? AND hr_bpm IS NOT NULL",
            (c["id"],)).fetchone()
        self.db.execute("UPDATE sessions SET avg_hr=?, max_hr=? WHERE id=?",
                        (int(avg_hr) if avg_hr is not None else None, max_hr, c["id"]))
        self.db.execute(
            "UPDATE sessions SET start=?, end=?, duration_s=?, distance_m=?, kcal=?, steps=?, "
            "max_incline=?, max_speed=? WHERE id=?",
            (c["start"], c["end"], c["duration_s"], c["distance_m"], c["kcal"], c["steps"],
             c["max_incline"], c["max_speed"], c["id"]))
        self.db.commit()
        self._last_persist = now

    # ---- queries -----------------------------------------------------------------
    def summary(self, limit: int = 30, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        if self.current and time.time() - self._last_persist >= 1:
            self._persist(time.time())  # keep the list in step with the live tiles
        midnight = dt.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        cols = ["id", "start", "end", "duration_s", "distance_m", "kcal", "steps", "max_incline", "max_speed",
                "avg_hr", "max_hr"]
        rows = [dict(zip(cols, r)) for r in self.db.execute(
            f"SELECT {','.join(cols)} FROM sessions ORDER BY start DESC LIMIT ?", (limit,))]
        t = self.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(duration_s),0), COALESCE(SUM(distance_m),0), "
            "COALESCE(SUM(kcal),0), SUM(steps) FROM sessions WHERE start >= ?", (midnight,)).fetchone()
        life = self.db.execute("SELECT COALESCE(SUM(distance_m),0), COUNT(*) FROM sessions").fetchone()
        return {
            "lifetime": {"distance_m": life[0], "count": life[1]},
            "today": {"count": t[0], "duration_s": t[1], "distance_m": t[2], "kcal": t[3], "steps": t[4]},
            "list": rows,
            "current_id": self.current["id"] if self.current else None,
        }

    def latest_id(self):
        if self.current and self.current["id"] is not None:
            return self.current["id"]
        r = self.db.execute("SELECT id FROM sessions ORDER BY start DESC LIMIT 1").fetchone()
        return r[0] if r else None

    def series(self, session_id: int, since: float = 0) -> list:
        """Per-second samples of one walk: [t, elapsed_s, speed_kmh, incline_pct, distance_m, steps, kcal, hr_bpm]."""
        return [list(r) for r in self.db.execute(
            "SELECT t, elapsed_s, speed_kmh, incline_pct, distance_m, steps, kcal, hr_bpm FROM samples "
            "WHERE session_id=? AND t>? ORDER BY t", (session_id, since))]

    def daily(self, days: int = 14, now: float | None = None) -> list:
        """Totals per local calendar day for the last `days` days (oldest first), zero-filled."""
        now = time.time() if now is None else now
        today = dt.date.fromtimestamp(now)
        first = today - dt.timedelta(days=days - 1)
        start = dt.datetime.combine(first, dt.time()).timestamp()
        got = {r[0]: r[1:] for r in self.db.execute(
            "SELECT date(start,'unixepoch','localtime') d, SUM(distance_m), SUM(duration_s), SUM(kcal), SUM(steps), COUNT(*) "
            "FROM sessions WHERE start >= ? GROUP BY d", (start,))}
        out = []
        for i in range(days):
            d = (first + dt.timedelta(days=i)).isoformat()
            dist, dur, kcal, steps, n = got.get(d, (0, 0, 0, None, 0))
            out.append({"day": d, "distance_m": dist or 0, "duration_s": dur or 0, "kcal": kcal or 0,
                        "steps": steps, "walks": n})
        return out

    def hourly(self, day: str | None = None) -> dict:
        """Per-hour buckets for one local day (YYYY-MM-DD, default today).

        distance_m: sum of positive distance steps between consecutive per-second samples, put in
                    the hour the step happened. Distance a walk covered before per-second samples
                    existed (e.g. walks logged before graphs were added) is spread evenly over that
                    stretch of time; if that stretch crosses an hour boundary the hours are marked
                    `estimated`.
        walk_s:     seconds with the belt moving (one sample = one second of the pad's clock).
        avg_incline / avg_hr: averages over moving seconds that have a value (None if none).
        """
        d = dt.date.fromisoformat(day) if day else dt.date.today()
        d0 = dt.datetime.combine(d, dt.time()).timestamp()
        d1 = dt.datetime.combine(d + dt.timedelta(days=1), dt.time()).timestamp()
        hours = [{"hour": h, "distance_m": 0.0, "walk_s": 0.0, "estimated": False,
                  "_inc": [0.0, 0], "_hr": [0.0, 0]} for h in range(24)]

        def hour_of(t):
            return dt.datetime.fromtimestamp(t).hour if d0 <= t < d1 else None

        def spread(dist, a, b):
            """Spread `dist` metres (and walking time) evenly over [a, b), clipped to the day."""
            if b <= a:
                h = hour_of(a)
                if h is not None:
                    hours[h]["distance_m"] += dist
                return
            touched = []
            t = a
            while t < b:
                nxt = min(b, (dt.datetime.fromtimestamp(t).replace(minute=0, second=0, microsecond=0)
                              + dt.timedelta(hours=1)).timestamp())
                h = hour_of(t)
                if h is not None:
                    frac = (nxt - t) / (b - a)
                    hours[h]["distance_m"] += dist * frac
                    hours[h]["walk_s"] += nxt - t
                    touched.append(h)
                t = nxt
            if len(touched) > 1 or (touched and (a < d0 or b > d1)):
                for h in touched:
                    hours[h]["estimated"] = True

        for sid, start, end, dist in self.db.execute(
                "SELECT id, start, end, distance_m FROM sessions WHERE end >= ? AND start < ?", (d0, d1)).fetchall():
            pts = self.db.execute(
                "SELECT t, distance_m, incline_pct, speed_kmh, hr_bpm FROM samples WHERE session_id=? ORDER BY t",
                (sid,)).fetchall()
            if not pts:
                spread(dist or 0, start, end)
                continue
            if pts[0][1]:
                spread(pts[0][1], start, pts[0][0])  # walked before per-second samples existed
            prev = pts[0][1] or 0
            for t, dm, inc, spd, hr in pts:
                h = hour_of(t)
                step = max(0, (dm or 0) - prev)
                prev = dm if dm is not None else prev
                if h is None:
                    continue
                b = hours[h]
                b["distance_m"] += step
                if spd and spd > 0:
                    b["walk_s"] += 1
                    if inc is not None:
                        b["_inc"][0] += inc
                        b["_inc"][1] += 1
                    if hr is not None:
                        b["_hr"][0] += hr
                        b["_hr"][1] += 1

        out = []
        for b in hours:
            inc, hr = b.pop("_inc"), b.pop("_hr")
            b["distance_m"] = round(b["distance_m"])
            b["walk_s"] = round(b["walk_s"])
            b["avg_incline"] = round(inc[0] / inc[1], 1) if inc[1] else None
            b["avg_hr"] = round(hr[0] / hr[1]) if hr[1] else None
            out.append(b)
        return {"day": d.isoformat(), "hours": out}
