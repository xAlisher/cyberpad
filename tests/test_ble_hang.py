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
