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
    assert control.ACTIONS == ("start", "pause", "speed", "incline")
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
