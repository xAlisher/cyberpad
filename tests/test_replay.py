"""Feeds the sanitized sample recording (a real 2-minute walk) through the hub, as the live app does."""

import pathlib

from cyberpad.hub import Hub
from cyberpad.sessions import SessionLog

LOG = pathlib.Path(__file__).parent / "fixtures" / "sample-walk.log"


def test_sample_walk_through_hub(tmp_path):
    hub = Hub(SessionLog(str(tmp_path / "s.db")))
    for line in LOG.read_text().splitlines():
        p = line.split()
        if len(p) >= 4 and p[1] in ("READ", "NOTIFY"):
            (hub.on_read if p[1] == "READ" else hub.on_notify)(p[2], bytes.fromhex(p[3]))
    hub.on_disconnect()  # end of recording: the walk is saved, as when the pad goes to sleep
    s = hub.snapshot()
    assert s["info"]["model"] == "URTM051" and s["info"]["manufacturer"] == "UREVO"
    assert s["info"]["serial"] == "SERIAL-REDACTED"
    assert s["ranges"]["speed"] == {"min_kmh": 1.0, "max_kmh": 6.0, "step_kmh": 0.1}
    live = {k: v["value"] for k, v in s["live"].items()}
    assert live["speed_kmh"] == 2.0 and live["steps"] > 100 and live["distance_m"] >= 50
    assert [e["text"] for e in s["events"]][-1] == "Started / resumed by user"
    assert s["sessions"]["list"] and s["sessions"]["list"][0]["distance_m"] >= 50
