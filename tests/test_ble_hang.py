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
