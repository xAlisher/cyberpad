import datetime as dt

from cyberpad.sessions import IDLE_CLOSE_S, SessionLog


def walk(log, t0, seconds, start_el=0, speed=3.0, start_dist=0):
    for i in range(seconds + 1):
        el = start_el + i
        log.feed({"speed_kmh": speed, "elapsed_s": el, "distance_m": start_dist + el,
                  "energy_total_kcal": el // 20, "steps": el * 2, "incline_pct": 0.0}, now=t0 + i)
    return t0 + seconds


def noon():
    return dt.datetime.now().replace(hour=12, minute=0, second=0, microsecond=0).timestamp()


def test_session_opens_updates_and_closes(tmp_path):
    log = SessionLog(str(tmp_path / "s.db"))
    t = walk(log, noon(), 120)
    assert log.current and log.current["duration_s"] == 120
    log.close(t)
    s = log.summary(now=t)
    assert s["today"]["count"] == 1
    r = s["list"][0]
    assert (r["duration_s"], r["distance_m"], r["kcal"], r["steps"]) == (120, 120, 6, 240)


def test_idle_does_not_open_session(tmp_path):
    log = SessionLog(str(tmp_path / "s.db"))
    for i in range(30):
        log.feed({"speed_kmh": 0.0, "elapsed_s": 0}, now=noon() + i)
    assert log.current is None and log.summary()["list"] == []


def test_short_session_discarded(tmp_path):
    log = SessionLog(str(tmp_path / "s.db"))
    t = noon()
    for i in range(6):
        log.feed({"speed_kmh": 1.0, "elapsed_s": i, "distance_m": 0}, now=t + i)
    log.close(t + 6)
    assert log.summary(now=t)["list"] == []


def test_reset_counters_start_new_session(tmp_path):
    log = SessionLog(str(tmp_path / "s.db"))
    t = walk(log, noon(), 60)
    t = walk(log, t + 1, 40)  # pad elapsed restarts at 0
    log.close(t)
    assert log.summary(now=t)["today"]["count"] == 2


def test_resume_after_short_disconnect(tmp_path):
    log = SessionLog(str(tmp_path / "s.db"))
    t = walk(log, noon(), 60)
    log.close(t)  # link dropped
    t = walk(log, t + 30, 30, start_el=70, start_dist=70)  # pad kept counting
    log.close(t)
    s = log.summary(now=t)
    assert s["today"]["count"] == 1
    assert s["list"][0]["duration_s"] == 100


def test_idle_timeout_closes(tmp_path):
    log = SessionLog(str(tmp_path / "s.db"))
    t = walk(log, noon(), 60)
    for i in range(1, IDLE_CLOSE_S + 5):
        log.feed({"speed_kmh": 0.0, "elapsed_s": 60, "distance_m": 60}, now=t + i)
    assert log.current is None
    assert log.summary(now=t)["today"]["count"] == 1


def test_persists_across_restart(tmp_path):
    db = str(tmp_path / "s.db")
    log = SessionLog(db)
    t = walk(log, noon(), 50)  # never closed, e.g. a crash
    again = SessionLog(db)
    assert again.summary(now=t)["list"][0]["duration_s"] >= 45


def test_samples_recorded_per_second(tmp_path):
    log = SessionLog(str(tmp_path / "s.db"))
    t = walk(log, noon(), 30)
    log.close(t)
    sid = log.latest_id()
    pts = log.series(sid)
    assert len(pts) == 30  # one per new elapsed second (0 is the start value)
    assert pts[-1][1] == 30 and pts[-1][2] == 3.0 and pts[-1][5] == 60
    assert log.series(sid, since=pts[-5][0]) == pts[-4:]


def test_short_session_samples_discarded(tmp_path):
    log = SessionLog(str(tmp_path / "s.db"))
    for i in range(6):
        log.feed({"speed_kmh": 1.0, "elapsed_s": i, "distance_m": 0}, now=noon() + i)
    log.close(noon() + 6)
    assert log.db.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 0


def test_daily_totals_zero_filled(tmp_path):
    log = SessionLog(str(tmp_path / "s.db"))
    t = walk(log, noon(), 60)
    log.close(t)
    days = log.daily(7, now=t)
    assert len(days) == 7 and days[-1]["distance_m"] == 60 and days[-1]["walks"] == 1
    assert all(d["distance_m"] == 0 for d in days[:-1])


def test_resume_after_app_restart(tmp_path):
    db = str(tmp_path / "s.db")
    log = SessionLog(db)
    t = walk(log, noon(), 60)
    log.close(t)
    again = SessionLog(db)  # app restarted while the pad kept counting
    t = walk(again, t + 20, 20, start_el=75, start_dist=75)
    again.close(t)
    s = again.summary(now=t)
    assert s["today"]["count"] == 1 and s["list"][0]["duration_s"] == 95


def test_heart_rate_avg_max_and_samples(tmp_path):
    log = SessionLog(str(tmp_path / "s.db"))
    t0 = noon()
    for i in range(31):
        hr = None if i < 10 else 100 + (i % 3) * 10   # strap only from second 10
        log.feed({"speed_kmh": 3.0, "elapsed_s": i, "distance_m": i, "hr_bpm": hr}, now=t0 + i)
    log.close(t0 + 31)
    r = log.summary(now=t0)["list"][0]
    assert r["max_hr"] == 120 and 105 <= r["avg_hr"] <= 115
    pts = log.series(log.latest_id())
    assert pts[0][7] is None and pts[-1][7] == 100 + (30 % 3) * 10


def test_old_database_is_migrated(tmp_path):
    import sqlite3
    db = str(tmp_path / "old.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, start REAL NOT NULL, end REAL NOT NULL, "
              "duration_s INTEGER DEFAULT 0, distance_m INTEGER DEFAULT 0, kcal INTEGER DEFAULT 0, steps INTEGER, "
              "max_incline REAL, max_speed REAL, device TEXT)")
    c.execute("CREATE TABLE samples (session_id INTEGER NOT NULL, t REAL NOT NULL, elapsed_s INTEGER, speed_kmh REAL, "
              "incline_pct REAL, distance_m INTEGER, steps INTEGER, kcal INTEGER)")
    c.commit(); c.close()
    log = SessionLog(db)
    t = walk(log, noon(), 30)
    log.close(t)
    assert log.summary(now=t)["list"][0]["avg_hr"] is None


def test_hourly_splits_at_hour_boundary(tmp_path):
    log = SessionLog(str(tmp_path / "s.db"))
    t0 = dt.datetime.now().replace(hour=9, minute=58, second=0, microsecond=0).timestamp()
    for i in range(241):  # 09:58 → 10:02, 1 m/s, incline 2 % then 4 %
        log.feed({"speed_kmh": 3.6, "elapsed_s": i, "distance_m": i,
                  "incline_pct": 2.0 if i < 120 else 4.0, "hr_bpm": 100}, now=t0 + i)
    log.close(t0 + 241)
    h = {b["hour"]: b for b in log.hourly()["hours"]}
    assert h[9]["distance_m"] == 119 and h[10]["distance_m"] == 121
    assert h[9]["avg_incline"] == 2.0 and h[10]["avg_incline"] == 4.0
    assert h[9]["avg_hr"] == 100 and h[11]["distance_m"] == 0 and h[11]["avg_incline"] is None
    assert not h[9]["estimated"]


def test_hourly_spreads_walk_without_samples(tmp_path):
    log = SessionLog(str(tmp_path / "s.db"))
    start = dt.datetime.now().replace(hour=13, minute=30, second=0, microsecond=0).timestamp()
    log.db.execute("INSERT INTO sessions(start, end, duration_s, distance_m) VALUES (?,?,?,?)",
                   (start, start + 3600, 3600, 3000))
    log.db.commit()
    h = {b["hour"]: b for b in log.hourly()["hours"]}
    assert h[13]["distance_m"] == 1500 and h[14]["distance_m"] == 1500
    assert h[13]["estimated"] and h[14]["estimated"] and h[13]["avg_incline"] is None
