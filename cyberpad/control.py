"""Pause / start / speed / incline — the ONLY code in this project that sends anything to the pad.

Limits, enforced here (in _check, right before the write) and by tests/test_readonly.py:
  * Only the FTMS Control Point (0x2AD9) is written, and only these messages:
      0x00            Request Control   (FTMS requires it before any command)
      0x07            Start or Resume
      0x08 0x02       Pause             (0x08 with parameter 0x02)
      0x02 <uint16>   Target speed      in 0.01 km/h, inside the pad's own range (1.0–6.0)
      0x03 <sint16>   Target incline    in 0.1 %, inside the pad's own range (0–14)
  * Speed and incline only while the belt is moving (a target speed on a stopped belt could
    start it), and only in small steps: at most 1.0 km/h or 2 % away from where it is now.
  * Nothing is written until the person presses a button (dashboard or top bar). Until then
    the Control Point is not even subscribed, exactly as in read-only mode.
  * Resume = Start, then the same small incline/speed steps, one at a time, back to the speed
    and incline held before the last stop. It sends nothing the buttons couldn't send.
"""

import asyncio
import json
import logging
import os
import struct
import time

log = logging.getLogger("cyberpad.control")

CONTROL_POINT = "00002ad9-0000-1000-8000-00805f9b34fb"
REQUEST_CONTROL = b"\x00"
START = b"\x07"
PAUSE = b"\x08\x02"
OP_SPEED, OP_INCLINE = 0x02, 0x03
ACTIONS = ("start", "pause", "speed", "incline", "resume")

# Absolute ceilings, whatever the pad reports (this pad: 1–6 km/h, 0–14 %).
HARD_SPEED = (1.0, 6.0)
HARD_INCLINE = (0.0, 15.0)
MAX_SPEED_STEP = 1.0     # km/h away from the current speed, per command
MAX_INCLINE_STEP = 2.0   # % away from the current incline, per command
TARGET_MEMORY_S = 4.0    # quick taps build on the last target, not the lagging reading
STEADY_S = 3.0           # a speed/incline held this long counts as "where I was walking"
MIN_BOUT_S = 60.0        # a stop after less walking than this doesn't replace the saved state

RESULTS = {0x01: "ok", 0x02: "not supported by the pad", 0x03: "invalid value",
           0x04: "the pad refused", 0x05: "control not permitted"}


class ControlError(Exception):
    pass


def _limits(ranges: dict):
    sp, inc = (ranges or {}).get("speed"), (ranges or {}).get("incline")
    speed = (max(HARD_SPEED[0], sp["min_kmh"]), min(HARD_SPEED[1], sp["max_kmh"]), sp.get("step_kmh") or 0.1) if sp else None
    incline = (max(HARD_INCLINE[0], inc["min_pct"]), min(HARD_INCLINE[1], inc["max_pct"]), inc.get("step_pct") or 1.0) if inc else None
    return speed, incline


def _check(payload: bytes, ranges: dict) -> None:
    """The safety line. Raises unless payload is one of the allowed messages, in range."""
    if payload in (REQUEST_CONTROL, START, PAUSE):
        return
    speed, incline = _limits(ranges)
    if len(payload) == 3 and payload[0] == OP_SPEED and speed:
        v = struct.unpack_from("<H", payload, 1)[0] / 100
        if speed[0] - 1e-9 <= v <= speed[1] + 1e-9:
            return
    if len(payload) == 3 and payload[0] == OP_INCLINE and incline:
        v = struct.unpack_from("<h", payload, 1)[0] / 10
        if incline[0] - 1e-9 <= v <= incline[1] + 1e-9:
            return
    raise ControlError(f"refusing to send {payload.hex()}")


class PadControl:
    def __init__(self, state=None):
        # state() -> {"speed": km/h or None, "incline": % or None, "ranges": {...}}
        self.state = state or (lambda: {"speed": None, "incline": None, "ranges": {}})
        self.client = None
        self._subscribed = False
        self._has_control = False
        self._waiter = None
        self._lock = None
        self.targets = {}        # "speed"/"incline" -> (value, time sent)
        # Resume memory: the steady speed/incline of the walk, saved when the belt stops.
        self.saved_path = None
        self.saved = None        # {"speed", "incline", "t"}
        self.resuming = False
        self._cand = None        # (speed, incline, since) reading being timed for steadiness
        self._steady = None      # (speed, incline) held >= STEADY_S during this bout
        self._bout = None        # time the belt started moving

    # ---- resume memory ----------------------------------------------------------------
    def load(self, path):
        self.saved_path = path
        try:
            with open(path) as f:
                d = json.load(f)
            self.saved = {"speed": float(d["speed"]), "incline": float(d.get("incline") or 0), "t": d.get("t")}
        except (OSError, ValueError, KeyError, TypeError):
            self.saved = None

    def _save(self, speed, incline, now):
        self.saved = {"speed": speed, "incline": incline or 0.0, "t": now}
        if self.saved_path:
            tmp = self.saved_path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.saved, f)
            os.replace(tmp, self.saved_path)

    def observe(self, speed, incline, now=None):
        """Called with every pad reading. Remembers the steady walking state; when the belt
        stops (pause, remote, pad timeout) after a real walk, saves it for Resume."""
        now = time.time() if now is None else now
        if self.resuming:
            return                       # our own ramp-up is not a choice to remember
        if speed:
            self._bout = self._bout or now
            reading = (speed, incline or 0.0)
            if self._cand is None or self._cand[:2] != reading:
                self._cand = (*reading, now)
            elif now - self._cand[2] >= STEADY_S:
                self._steady = reading
            return
        self.belt_stopped(now)

    def belt_stopped(self, now=None, on_purpose=False):
        """on_purpose: Pause pressed here. Then whatever was steady is saved, however short
        (this app may have restarted mid-walk). A stop we didn't ask for (remote, pad timeout)
        must follow a real walk, so a short test bout after a reset can't replace it."""
        now = time.time() if now is None else now
        if self._steady and self._bout and (on_purpose or now - self._bout >= MIN_BOUT_S):
            self._save(*self._steady, now)
        self._cand = self._steady = self._bout = None

    # PadLink calls these when the pad connects / disconnects.
    def attach(self, client):
        self.client, self._subscribed, self._has_control, self.targets = client, False, False, {}

    def detach(self):
        self.client, self._subscribed, self._has_control = None, False, False

    @property
    def available(self) -> bool:
        return self.client is not None

    def _on_indication(self, _sender, data: bytearray):
        d = bytes(data)
        if self._waiter and not self._waiter.done() and len(d) >= 3 and d[0] == 0x80:
            self._waiter.set_result(d)

    async def _send(self, payload: bytes) -> int:
        _check(payload, self.state().get("ranges"))
        if not self._subscribed:
            # FTMS answers on indications; they must be on before the first write.
            await self.client.start_notify(CONTROL_POINT, self._on_indication)
            self._subscribed = True
        self._waiter = asyncio.get_running_loop().create_future()
        await self.client.write_gatt_char(CONTROL_POINT, payload, response=True)
        try:
            resp = await asyncio.wait_for(self._waiter, 3.0)
        except asyncio.TimeoutError:
            raise ControlError("the pad did not answer") from None
        if resp[1] != payload[0]:
            raise ControlError(f"unexpected answer {resp.hex()}")
        return resp[2]

    def _reference(self, kind, current):
        t = self.targets.get(kind)
        return t[0] if t and time.time() - t[1] < TARGET_MEMORY_S else current

    def build(self, action: str, delta: float | None = None, to: float | None = None):
        """-> (payload, new target or None). Applies the step and moving-belt rules."""
        if action == "start":
            return START, None
        if action == "pause":
            return PAUSE, None
        if action not in ("speed", "incline"):
            raise ControlError(f"unknown action {action!r}")
        st = self.state()
        speed_lim, incline_lim = _limits(st.get("ranges"))
        if not st.get("speed"):
            raise ControlError("start walking first: speed and incline change only while the belt moves")
        if to is not None:            # "go to this value": a delta from where we are heading
            now = st["speed"] if action == "speed" else (st.get("incline") or 0.0)
            delta = float(to) - self._reference(action, now)
        try:
            delta = float(delta)
        except (TypeError, ValueError):
            raise ControlError("no change given") from None
        if action == "speed":
            lo, hi, step = speed_lim or (None, None, None)
            if lo is None:
                raise ControlError("the pad's speed range is unknown")
            now = st["speed"]
            ref = self._reference("speed", now)
            target = round(round(min(hi, max(lo, ref + delta)) / step) * step, 2)
            if abs(target - now) > MAX_SPEED_STEP + 1e-9:
                target = round(now + MAX_SPEED_STEP * (1 if target > now else -1), 2)
            return bytes([OP_SPEED]) + struct.pack("<H", round(target * 100)), target
        lo, hi, step = incline_lim or (None, None, None)
        if lo is None:
            raise ControlError("the pad's incline range is unknown")
        now = st.get("incline") or 0.0
        ref = self._reference("incline", now)
        target = round(round(min(hi, max(lo, ref + delta)) / step) * step, 1)
        if abs(target - now) > MAX_INCLINE_STEP + 1e-9:
            target = round(now + MAX_INCLINE_STEP * (1 if target > now else -1), 1)
        return bytes([OP_INCLINE]) + struct.pack("<h", round(target * 10)), target

    async def command(self, action: str, delta: float | None = None, to: float | None = None):
        """-> new target value (speed/incline) or None."""
        if action == "resume":
            return await self.resume()
        if action not in ACTIONS:
            raise ControlError(f"unknown action {action!r}")
        if not self.client:
            raise ControlError("the pad is not connected")
        self._lock = self._lock or asyncio.Lock()
        async with self._lock:
            payload, target = self.build(action, delta, to)
            for attempt in (1, 2):
                if not self._has_control:
                    r = await self._send(REQUEST_CONTROL)
                    if r != 0x01:
                        raise ControlError(f"the pad did not give control: {RESULTS.get(r, hex(r))}")
                    self._has_control = True
                r = await self._send(payload)
                if r == 0x05 and attempt == 1:   # control lapsed: ask again once
                    self._has_control = False
                    continue
                if r != 0x01:
                    raise ControlError(RESULTS.get(r, f"result {r:#x}"))
                if target is not None:
                    self.targets[action] = (target, time.time())
                return target
        raise ControlError("control not permitted")

    async def _wait(self, cond, seconds, poll=0.5):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if cond(self.state()):
                return True
            await asyncio.sleep(poll)
        return cond(self.state())

    async def resume(self, poll=0.5):
        """Start (if stopped), then step speed and incline back to the saved values.
        -> {"speed", "incline"} reached targets."""
        if not self.saved:
            raise ControlError("nothing saved yet: walk for a minute and pause first")
        if self.resuming:
            raise ControlError("already resuming")
        if not self.client:
            raise ControlError("the pad is not connected")
        want_sp, want_inc = self.saved["speed"], self.saved["incline"]
        self.resuming = True
        try:
            if not self.state().get("speed"):
                await self.command("start")
                if not await self._wait(lambda st: st.get("speed"), 20, poll):
                    raise ControlError("the belt did not start")
            # Incline first: a reset pad comes back flat, and the incline motor is the slow part.
            for kind, want, tol in (("incline", want_inc, 0.5), ("speed", want_sp, 0.05)):
                for _ in range(12):
                    st = self.state()
                    if not st.get("speed"):
                        raise ControlError("the belt stopped while resuming")
                    now = st["speed"] if kind == "speed" else (st.get("incline") or 0.0)
                    if abs(now - want) <= tol:
                        break
                    target = await self.command(kind, to=want)
                    key = "speed" if kind == "speed" else "incline"
                    # wait for the pad to get there (incline motors are slow)
                    await self._wait(lambda st: abs((st.get(key) or 0.0) - target) <= tol, 8 if kind == "speed" else 15, poll)
        finally:
            self.resuming = False
            self._cand = None
        return {"speed": want_sp, "incline": want_inc}
