"""Safety guard. The app may send only pause, start, and small in-range speed/incline steps while the
belt moves, from exactly one place (control.py), and nothing else.
"""

import ast
import asyncio
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FORBIDDEN = {"write_gatt_char", "write_gatt_descriptor"}
CONTROL = ROOT / "cyberpad" / "control.py"


def _write_uses(tree):
    """(function name, method) for every reference to a BLE write method."""
    out = []
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))] + [tree]:
        for node in ast.walk(fn):
            if isinstance(node, ast.Attribute) and node.attr in FORBIDDEN:
                out.append((getattr(fn, "name", "<module>"), node.attr))
    return out


def test_no_ble_writes_outside_control():
    files = list((ROOT / "cyberpad").rglob("*.py")) + list((ROOT / "discovery").rglob("*.py"))
    assert files
    for path in files:
        if path == CONTROL:
            continue
        uses = _write_uses(ast.parse(path.read_text()))
        assert not uses, f"{path} uses {uses}"


def test_control_writes_only_in_send():
    uses = {u for u in _write_uses(ast.parse(CONTROL.read_text())) if u[0] != "<module>"}
    assert uses == {("_send", "write_gatt_char")}


def test_action_list():
    from cyberpad import control
    assert control.ACTIONS == ("start", "pause", "speed", "incline", "resume")
    assert control.CONTROL_POINT.startswith("00002ad9")


def test_control_point_not_subscribed_by_the_read_only_link():
    from cyberpad.ble import SKIP_SUBSCRIBE
    assert "2ad9" in SKIP_SUBSCRIBE


class FakeClient:
    def __init__(self, results=None):
        self.writes, self.cb, self.results = [], None, list(results or [])

    async def start_notify(self, uuid, cb):
        assert uuid.startswith("00002ad9")
        self.cb = cb

    async def write_gatt_char(self, uuid, data, response):
        assert uuid.startswith("00002ad9") and response
        self.writes.append(bytes(data))
        r = self.results.pop(0) if self.results else 0x01
        asyncio.get_running_loop().call_soon(self.cb, None, bytearray([0x80, data[0], r]))


def _run(ctl, action):
    return asyncio.run(ctl.command(action))


def test_pause_and_start_bytes():
    from cyberpad.control import PadControl
    c = PadControl(); fc = FakeClient(); c.attach(fc)
    assert _run(c, "pause") is None
    assert fc.writes == [b"\x00", b"\x08\x02"]
    c2 = PadControl(); fc2 = FakeClient(); c2.attach(fc2)
    _run(c2, "start")
    assert fc2.writes == [b"\x00", b"\x07"]


RANGES = {"speed": {"min_kmh": 1.0, "max_kmh": 6.0, "step_kmh": 0.1},
          "incline": {"min_pct": 0.0, "max_pct": 14.0, "step_pct": 1.0}}


def _ctl(speed=3.0, incline=2.0, results=None):
    from cyberpad.control import PadControl
    c = PadControl(lambda: {"speed": speed, "incline": incline, "ranges": RANGES})
    fc = FakeClient(results); c.attach(fc)
    return c, fc


def test_refuses_anything_else():
    from cyberpad.control import ControlError
    c, fc = _ctl()
    for bad in ("stop", "reset", ""):
        with pytest.raises(ControlError):
            _run(c, bad)
    for payload in (b"\x02\x8a\x02",     # speed 6.50 km/h: above the pad's max
                    b"\x02\x32\x00",     # speed 0.50 km/h: below min
                    b"\x03\x96\x00",     # incline 15.0 %: above this pad's 14
                    b"\x03\xf6\xff",     # incline -1.0 %
                    b"\x08\x01", b"\x01", b"\x04\x00\x00", b"\x02\x2c"):
        with pytest.raises(ControlError):
            asyncio.run(c._send(payload))
    assert fc.writes == []


def test_speed_and_incline_steps():
    import struct
    c, fc = _ctl(speed=3.0, incline=2.0)
    assert asyncio.run(c.command("speed", 0.5)) == 3.5
    assert fc.writes[-1] == b"\x02" + struct.pack("<H", 350)
    assert asyncio.run(c.command("speed", 0.1)) == 3.6            # builds on the last target, not the lagging 3.0
    assert asyncio.run(c.command("incline", 1)) == 3.0
    assert fc.writes[-1] == b"\x03" + struct.pack("<h", 30)


def test_speed_clamped_to_range_and_step():
    c, fc = _ctl(speed=5.8)
    assert asyncio.run(c.command("speed", 0.5)) == 6.0             # pad max
    c, fc = _ctl(speed=1.2)
    assert asyncio.run(c.command("speed", -0.5)) == 1.0            # pad min
    c, fc = _ctl(speed=3.0)
    assert asyncio.run(c.command("speed", 5)) == 4.0               # at most 1 km/h per press
    c, fc = _ctl(incline=0.0)
    assert asyncio.run(c.command("incline", 10)) == 2.0            # at most 2 % per press
    c, fc = _ctl(incline=0.0)
    assert asyncio.run(c.command("incline", -1)) == 0.0


def test_speed_and_incline_refused_when_belt_stopped():
    from cyberpad.control import ControlError
    for speed in (0.0, None):
        c, fc = _ctl(speed=speed)
        for a in ("speed", "incline"):
            with pytest.raises(ControlError, match="start walking"):
                _run_d(c, a, 0.1)
        assert fc.writes == []


def test_unknown_ranges_refuse():
    from cyberpad.control import ControlError, PadControl
    c = PadControl(lambda: {"speed": 3.0, "incline": 0.0, "ranges": {}}); fc = FakeClient(); c.attach(fc)
    with pytest.raises(ControlError):
        _run_d(c, "speed", 0.1)
    assert fc.writes == []


def _run_d(ctl, action, delta):
    return asyncio.run(ctl.command(action, delta))


def test_re_requests_control_once_when_lapsed_and_reports_refusal():
    from cyberpad.control import ControlError, PadControl
    c, fc = _ctl(results=[0x01, 0x05, 0x01, 0x01])
    _run(c, "pause")
    assert fc.writes == [b"\x00", b"\x08\x02", b"\x00", b"\x08\x02"]
    c, fc = _ctl(results=[0x01, 0x04])
    with pytest.raises(ControlError, match="refused"):
        _run(c, "start")


def test_not_connected():
    from cyberpad.control import ControlError, PadControl
    with pytest.raises(ControlError, match="not connected"):
        _run(PadControl(), "pause")


class Belt:
    """A pretend pad: answers commands and moves toward the targets it was sent."""
    def __init__(self, speed=0.0, incline=0.0):
        self.speed, self.incline = speed, incline

    def state(self):
        return {"speed": self.speed, "incline": self.incline, "ranges": RANGES}

    def client(self):
        belt = self

        class C(FakeClient):
            async def write_gatt_char(self, uuid, data, response):
                import struct
                data = bytes(data)
                if data == b"\x07":
                    belt.speed = 1.0                       # a reset pad starts slow
                elif data[0] == 0x02:
                    belt.speed = struct.unpack_from("<H", data, 1)[0] / 100
                elif data[0] == 0x03:
                    belt.incline = struct.unpack_from("<h", data, 1)[0] / 10
                await super().write_gatt_char(uuid, data, response)
        return C()


def test_resume_saved_on_stop_after_a_real_walk():
    from cyberpad.control import PadControl
    c = PadControl()
    t = 1000.0
    for i in range(90):                     # 90 s at 3.5 km/h, 6 %
        c.observe(3.5, 6.0, t + i)
    for i, sp in enumerate((3.0, 2.2, 1.4, 0.8)):   # pause: ramp-down readings aren't steady
        c.observe(sp, 6.0, t + 90 + i)
    c.observe(0.0, 6.0, t + 95)
    assert c.saved["speed"] == 3.5 and c.saved["incline"] == 6.0
    for i in range(20):                     # a short bout at 1 km/h after a pad reset...
        c.observe(1.0, 0.0, t + 200 + i)
    c.observe(0.0, 0.0, t + 221)
    assert c.saved["speed"] == 3.5          # ...doesn't overwrite what was saved


def test_resume_saved_to_file(tmp_path):
    from cyberpad.control import PadControl
    path = str(tmp_path / "resume.json")
    c = PadControl(); c.load(path)
    for i in range(70):
        c.observe(4.2, 3.0, 1000 + i)
    c.belt_stopped(1070)
    c2 = PadControl(); c2.load(path)
    assert c2.saved["speed"] == 4.2 and c2.saved["incline"] == 3.0


def test_resume_starts_then_steps_back_within_limits():
    import struct
    from cyberpad.control import PadControl, MAX_SPEED_STEP, MAX_INCLINE_STEP
    belt = Belt()
    c = PadControl(belt.state); fc = belt.client(); c.attach(fc)
    c.saved = {"speed": 3.5, "incline": 6.0, "t": 0}
    assert asyncio.run(c.resume(poll=0.001)) == {"speed": 3.5, "incline": 6.0}
    assert (belt.speed, belt.incline) == (3.5, 6.0)
    assert fc.writes[:2] == [b"\x00", b"\x07"]
    sp, inc, prev_sp, prev_inc = [], [], 1.0, 0.0
    for w in fc.writes[2:]:
        if w[0] == 0x02:
            v = struct.unpack_from("<H", w, 1)[0] / 100
            assert abs(v - prev_sp) <= MAX_SPEED_STEP + 1e-9; prev_sp = v; sp.append(v)
        elif w[0] == 0x03:
            v = struct.unpack_from("<h", w, 1)[0] / 10
            assert abs(v - prev_inc) <= MAX_INCLINE_STEP + 1e-9; prev_inc = v; inc.append(v)
    assert sp == [2.0, 3.0, 3.5] and inc == [2.0, 4.0, 6.0]
    first = [w[0] for w in fc.writes[2:]]
    assert first.index(0x03) < first.index(0x02)      # incline before speed


def test_resume_needs_something_saved():
    from cyberpad.control import ControlError, PadControl
    belt = Belt(); c = PadControl(belt.state); c.attach(belt.client())
    with pytest.raises(ControlError):
        asyncio.run(c.resume(poll=0.001))


def test_pause_pressed_here_saves_even_a_short_bout():
    from cyberpad.control import PadControl
    c = PadControl()
    for i in range(15):                     # app restarted mid-walk: only 15 s seen
        c.observe(3.5, 4.0, 1000 + i)
    c.belt_stopped(1015, on_purpose=True)
    assert c.saved["speed"] == 3.5 and c.saved["incline"] == 4.0
