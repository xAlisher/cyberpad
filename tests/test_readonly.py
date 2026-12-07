"""Safety guard. The app may send exactly two commands to the pad (pause, start), from exactly one
place (control.py), and nothing else: no speed, no incline, no other characteristic.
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


def test_only_pause_start_and_request_control_allowed():
    from cyberpad import control
    assert control.ALLOWED == (b"\x00", b"\x07", b"\x08\x02")
    assert set(control.ACTIONS) == {"start", "pause"}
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
    assert _run(c, "pause") == "ok"
    assert fc.writes == [b"\x00", b"\x08\x02"]
    c2 = PadControl(); fc2 = FakeClient(); c2.attach(fc2)
    _run(c2, "start")
    assert fc2.writes == [b"\x00", b"\x07"]


def test_refuses_anything_else():
    from cyberpad.control import ControlError, PadControl
    c = PadControl(); fc = FakeClient(); c.attach(fc)
    for bad in ("speed", "incline", "stop", ""):
        with pytest.raises(ControlError):
            _run(c, bad)
    for payload in (b"\x02\x2c\x01", b"\x03\x0a\x00", b"\x08\x01", b"\x01"):   # speed, incline, stop, reset
        with pytest.raises(ControlError):
            asyncio.run(c._send(payload))
    assert fc.writes == []


def test_re_requests_control_once_when_lapsed_and_reports_refusal():
    from cyberpad.control import ControlError, PadControl
    c = PadControl(); fc = FakeClient(results=[0x01, 0x05, 0x01, 0x01]); c.attach(fc)
    _run(c, "pause")
    assert fc.writes == [b"\x00", b"\x08\x02", b"\x00", b"\x08\x02"]
    c = PadControl(); fc = FakeClient(results=[0x01, 0x04]); c.attach(fc)
    with pytest.raises(ControlError, match="refused"):
        _run(c, "start")


def test_not_connected():
    from cyberpad.control import ControlError, PadControl
    with pytest.raises(ControlError, match="not connected"):
        _run(PadControl(), "pause")
