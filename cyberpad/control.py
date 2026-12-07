"""Pause / start — the ONLY code in this project that sends anything to the pad.

Limits, enforced here and by tests/test_readonly.py:
  * Only the FTMS Control Point (0x2AD9) is written, and only these three messages:
      0x00       Request Control   (FTMS requires it before any command)
      0x07       Start or Resume
      0x08 0x02  Stop or Pause, parameter 0x02 = Pause
  * No speed (0x02), incline (0x03) or any other op code can be sent: _send refuses them.
  * Nothing is written until the person presses a button on the dashboard. Until then the
    Control Point is not even subscribed, exactly as in read-only mode.
"""

import asyncio
import logging

log = logging.getLogger("cyberpad.control")

CONTROL_POINT = "00002ad9-0000-1000-8000-00805f9b34fb"
REQUEST_CONTROL = b"\x00"
START = b"\x07"
PAUSE = b"\x08\x02"
ALLOWED = (REQUEST_CONTROL, START, PAUSE)
ACTIONS = {"start": START, "pause": PAUSE}

RESULTS = {0x01: "ok", 0x02: "not supported by the pad", 0x03: "invalid parameter",
           0x04: "the pad refused", 0x05: "control not permitted"}


class ControlError(Exception):
    pass


class PadControl:
    def __init__(self):
        self.client = None
        self._subscribed = False
        self._has_control = False
        self._waiter = None
        self._lock = None

    # PadLink calls these when the pad connects / disconnects.
    def attach(self, client):
        self.client, self._subscribed, self._has_control = client, False, False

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
        if payload not in ALLOWED:  # the safety line: never anything but these three messages
            raise ControlError(f"refusing to send {payload.hex()}")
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

    async def command(self, action: str) -> str:
        if action not in ACTIONS:
            raise ControlError(f"unknown action {action!r}")
        if not self.client:
            raise ControlError("the pad is not connected")
        self._lock = self._lock or asyncio.Lock()
        async with self._lock:
            for attempt in (1, 2):
                if not self._has_control:
                    r = await self._send(REQUEST_CONTROL)
                    if r != 0x01:
                        raise ControlError(f"the pad did not give control: {RESULTS.get(r, hex(r))}")
                    self._has_control = True
                r = await self._send(ACTIONS[action])
                if r == 0x05 and attempt == 1:   # control lapsed: ask again once
                    self._has_control = False
                    continue
                if r != 0x01:
                    raise ControlError(RESULTS.get(r, f"result {r:#x}"))
                return "ok"
        raise ControlError("control not permitted")
