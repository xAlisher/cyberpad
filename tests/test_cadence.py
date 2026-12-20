from cyberpad.hub import Hub
from cyberpad.sessions import SessionLog


def _feed(hub, el, steps, speed=3.0):
    hub._cadence(el, steps, speed)
    return hub.live.get("cadence_spm", {}).get("value")


def test_cadence_and_music_tempo(tmp_path):
    hub = Hub(SessionLog(str(tmp_path / "s.db")))
    assert _feed(hub, 0, 0) is None
    for t in range(1, 9):
        assert _feed(hub, t, t * 2) is None          # under 10 s of data: not shown yet
    for t in range(9, 61):
        v = _feed(hub, t, t * 2)                     # 2 steps per second = 120 steps/min
    assert v == 120
    assert hub.live["music_bpm"]["value"] == 120 and "60 or 240" in hub.live["music_bpm"]["note"]
    assert hub.live["cadence_spm"]["source"] == "calculated"


def test_cadence_resets_and_hides_when_stopped(tmp_path):
    hub = Hub(SessionLog(str(tmp_path / "s.db")))
    for t in range(0, 20):
        _feed(hub, t, t * 2)
    assert _feed(hub, 20, 40, speed=0) is None and "music_bpm" not in hub.live
    for t in range(0, 15):                            # new walk: counters restart, slower cadence
        v = _feed(hub, t, int(t * 1.5))
    assert v == 90


def test_cadence_from_recorded_walk():
    import pathlib
    from cyberpad.ble import ReplayLink  # noqa: F401  (replay path is covered in test_replay)
    from cyberpad import ftms
    import re
    hub = Hub.__new__(Hub)
    hub.live, hub._cad = {}, __import__("collections").deque()
    for line in pathlib.Path(__file__).with_name("fixtures").joinpath("sample-walk.log").read_text().splitlines():
        m = re.search(r"2acd\S*\s+([0-9a-f]{20,})", line)
        if m:
            p = ftms.parse_treadmill_data(bytes.fromhex(m.group(1)))
            hub._cadence(p["fields"].get("elapsed_s"), ftms.apply_urevo_extension(p).get("steps"), p["fields"].get("speed_kmh"))
    assert 65 <= hub.live["cadence_spm"]["value"] <= 85     # 2 km/h stroll
