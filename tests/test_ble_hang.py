import asyncio

import pytest

from cyberpad import ble


def test_ceiling_turns_hang_into_hung():
    async def forever():
        await asyncio.sleep(3600)
    with pytest.raises(ble.Hung):
        asyncio.run(ble.ceiling(forever(), 0.05))


def test_watchdog_exits_only_after_three_hangs_under_service(monkeypatch):
    exits = []
    monkeypatch.setattr(ble.os, "_exit", lambda c: exits.append(c))
    monkeypatch.setenv("INVOCATION_ID", "x")
    ble._hangs["n"] = 0
    ble.note_hang(ble.Hung()); ble.note_hang(ble.Hung())
    ble.note_hang(asyncio.TimeoutError())          # ordinary timeout (strap out of range) resets
    ble.note_hang(ble.Hung()); ble.note_hang(ble.Hung())
    assert exits == []
    ble.note_hang(ble.Hung())
    assert exits == [3]


def test_watchdog_never_exits_when_started_by_hand(monkeypatch):
    exits = []
    monkeypatch.setattr(ble.os, "_exit", lambda c: exits.append(c))
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    ble._hangs["n"] = 0
    for _ in range(5):
        ble.note_hang(ble.Hung())
    assert exits == []


def test_watchdog_exits_when_bluez_stays_busy(monkeypatch):
    # A scan cut off by a ceiling stays running in BlueZ; every later call says InProgress.
    exits, now = [], [1000.0]
    monkeypatch.setattr(ble.os, "_exit", lambda c: exits.append(c))
    monkeypatch.setattr(ble.time, "monotonic", lambda: now[0])
    monkeypatch.setenv("INVOCATION_ID", "x")
    ble._hangs.update(n=0, busy_since=None)
    busy = Exception("[org.bluez.Error.InProgress] Operation already in progress")
    ble.note_hang(busy)
    now[0] += 60; ble.note_hang(busy)
    ble.note_hang(asyncio.TimeoutError())      # something else happened: streak broken
    now[0] += 60; ble.note_hang(busy)
    now[0] += 60; ble.note_hang(busy)
    assert exits == []                         # brief overlaps are normal
    now[0] += 31; ble.note_hang(busy)
    assert exits == [3]


def test_watchdog_leaves_a_working_pad_link_alone(monkeypatch):
    # The strap hanging must not restart the process (and drop the pad) while the pad streams.
    exits = []
    monkeypatch.setattr(ble.os, "_exit", lambda c: exits.append(c))
    monkeypatch.setenv("INVOCATION_ID", "x")
    ble._hangs.update(n=0, busy_since=None, pad_up=True)
    for _ in range(5):
        ble.note_hang(ble.Hung())
    assert exits == []
    ble._hangs["pad_up"] = False
    ble.note_hang(ble.Hung())
    assert exits == [3]


# --- a timed-out connect must not leave an orphan in the kernel -------------
#
# The regression this guards: `ceiling` cancelling the Python coroutine does
# NOT cancel the LE Create Connection BlueZ already gave the controller. An
# orphan holds the adapter's only LE connect slot, and every other LE device
# then becomes unreachable. On 2026-12-23 that kept an MX Master 3S dead for
# days while a bluetoothd restart did nothing, because the orphan is in the
# kernel, not in bluetoothd.

class _StallingClient:
    """Its connect() never returns, exactly like the real hung call."""
    def __init__(self, device, **kw):
        self.device, self.disconnected = device, False

    async def connect(self):
        await asyncio.sleep(3600)

    async def disconnect(self):
        self.disconnected = True


def _patch_stalling(monkeypatch):
    made, btctl = [], []

    def factory(device, **kw):
        c = _StallingClient(device, **kw)
        made.append(c)
        return c

    async def fake_btctl(*args):
        btctl.append(args)
        return ""                      # nothing listed as connected -> no escalation log

    monkeypatch.setattr(ble, "BleakClient", factory)
    monkeypatch.setattr(ble, "_btctl", fake_btctl)
    return made, btctl


def test_timed_out_connect_cancels_the_pending_attempt(monkeypatch):
    made, btctl = _patch_stalling(monkeypatch)

    async def go():
        # timeout=-14.9 keeps the ceiling (timeout + 15) at a fast 0.1 s
        async with ble.connected("AA:BB:CC:DD:EE:FF", timeout=-14.9):
            pass

    with pytest.raises(ble.Hung):
        asyncio.run(go())

    assert made and made[0].disconnected, "client.disconnect() was not called on a hung connect"
    assert ("disconnect", "AA:BB:CC:DD:EE:FF") in btctl, "no bluetoothctl disconnect fallback"


def test_surviving_orphan_is_reported_loudly(monkeypatch, caplog):
    made, _ = _patch_stalling(monkeypatch)

    async def still_connected(*args):
        # bluetoothctl still lists it -> cleanup failed, and we must say so
        return "Device AA:BB:CC:DD:EE:FF WHOOP" if args[0] == "devices" else ""

    monkeypatch.setattr(ble, "_btctl", still_connected)

    async def go():
        async with ble.connected("AA:BB:CC:DD:EE:FF", timeout=-14.9):
            pass

    with caplog.at_level("ERROR"):
        with pytest.raises(ble.Hung):
            asyncio.run(go())
    assert any("only LE connect slot" in r.getMessage() for r in caplog.records), \
        "a surviving orphan must be logged as an error"


def test_normal_connect_is_not_disturbed(monkeypatch):
    """The happy path must still yield the client and disconnect once at the end."""
    class _Good(_StallingClient):
        async def connect(self):
            return True

    made = []
    monkeypatch.setattr(ble, "BleakClient", lambda d, **kw: made.append(_Good(d, **kw)) or made[-1])

    async def go():
        async with ble.connected("AA:BB:CC:DD:EE:FF", timeout=1.0) as c:
            assert c is made[0]
            assert not c.disconnected, "disconnected before the body ran"

    asyncio.run(go())
    assert made[0].disconnected, "client was not disconnected on normal exit"
