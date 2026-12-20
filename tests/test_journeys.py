from cyberpad.journeys import Journeys, order_short

SHORT = [
    {"city": "Paris", "flag": "", "from": "Louvre", "to": "Eiffel Tower", "km": 3.0},
    {"city": "Paris", "flag": "", "from": "A", "to": "B", "km": 1.0},
    {"city": "Rome", "flag": "", "from": "C", "to": "D", "km": 2.0},
    {"city": "Tokyo", "flag": "", "from": "E", "to": "F", "km": 4.0},
]
LONG = [{"name": "Marathon", "km": 42.195}, {"name": "Half marathon", "km": 21.0975}, {"name": "Camino", "km": 780}]


def test_order_starts_with_louvre_and_avoids_same_city_twice():
    o = order_short(SHORT)
    assert (o[0]["from"], o[0]["to"]) == ("Louvre", "Eiffel Tower")
    assert all(a["city"] != b["city"] for a, b in zip(o, o[1:]))
    assert sorted(r["from"] for r in o) == sorted(r["from"] for r in SHORT)


def test_order_is_stable():
    assert order_short(SHORT) == order_short(SHORT)


def test_today_progress_and_carry_over():
    j = Journeys(SHORT, LONG)
    t = j.today(lifetime_m=900, today_m=900)
    assert t["walk"]["from"] == "Louvre" and round(t["pct"]) == 30 and t["completed_today"] == []
    t = j.today(lifetime_m=3500, today_m=1000)           # Louvre walk finished today, 500 m into the next
    assert [w["from"] for w in t["completed_today"]] == ["Louvre"]
    assert t["walk"] is j.short[1] and t["done_m"] == 500 and t["number"] == 2


def test_target_kept_across_days():
    j = Journeys(SHORT, LONG)
    t = j.today(lifetime_m=2500, today_m=0)              # nothing walked yet today: same target as yesterday
    assert t["walk"]["from"] == "Louvre" and t["completed_today"] == [] and round(t["pct"]) == 83


def test_rounds_loop_after_catalogue():
    j = Journeys(SHORT, LONG)
    t = j.today(lifetime_m=10_000 + 100, today_m=200)     # catalogue = 10 km
    assert t["round"] == 2 and t["walk"]["from"] == "Louvre" and t["number"] == 5
    assert len(t["completed_today"]) == 1


def test_overall_ladder():
    j = Journeys(SHORT, LONG)
    o = j.overall(30_000)
    assert o["journey"]["name"] == "Marathon" and [d["name"] for d in o["done"]] == ["Half marathon"]
    assert 70 < o["pct"] < 72 and o["done_count"] == 1 and o["of"] == 3
    o = j.overall(1_600_000)                              # beyond the top rung: laps
    assert o["journey"]["name"] == "Camino" and o["laps"] == 2


def test_hub_announces_completed_walk(tmp_path):
    from cyberpad.hub import Hub
    from cyberpad.sessions import SessionLog
    hub = Hub(SessionLog(str(tmp_path / "s.db")))
    hub.journeys = Journeys(SHORT, LONG)
    t0 = 1_800_000_000
    hub.sessions.feed({"speed_kmh": 3.0, "elapsed_s": 1, "distance_m": 2900}, now=t0)
    hub.sessions._persist(t0)
    assert hub.snapshot()["just_completed"] is None          # first look: no celebration for old progress
    hub.sessions.feed({"speed_kmh": 3.0, "elapsed_s": 2, "distance_m": 3100}, now=t0 + 1)
    hub.sessions._persist(t0 + 1)
    s = hub.snapshot()
    assert s["just_completed"]["kind"] == "walk" and "Louvre" in s["just_completed"]["title"]
    assert s["events"][-1]["text"].startswith("🎉 Walk complete: ")
