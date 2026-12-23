"""Bluetooth link to the pad: find → connect → read → subscribe → wait → reconnect, forever.

READ-ONLY BY DESIGN. This module only ever calls read_gatt_char and start_notify. It never
writes, and it does not subscribe to the FTMS Control Point (0x2AD9). The pause/start buttons
live in control.py, the only file allowed to write, limited to those two commands
(tests/test_readonly.py enforces both).
"""

import asyncio
import contextlib
import logging
import os
import time

from bleak import BleakClient, BleakScanner

from .uuids import CHARACTERISTICS, SERVICES, short

log = logging.getLogger("cyberpad.ble")

NAME_HINTS = ("urtm", "urvo", "urevo", "cyberpad")
FTMS_SHORT = "1826"
SKIP_SUBSCRIBE = {"2ad9"}  # FTMS Control Point: never touched


# BlueZ refuses a scan or connect while another one is starting ("Operation already in
# progress"). The pad and heart-rate links take turns through this lock; once connected they
# run side by side as usual.
_radio_locks: dict = {}


class Hung(Exception):
    """A Bluetooth call blew past its own timeout (not an ordinary 'device not reachable')."""


async def ceiling(coro, seconds):
    try:
        return await asyncio.wait_for(coro, seconds)
    except asyncio.TimeoutError:
        raise Hung(f"no answer from Bluetooth in {seconds:.0f} s") from None
SCAN_CEILING_S = 25     # a 10 s scan that hasn't returned after this is hung (seen after laptop sleep)

# Backoff for a device that simply is not there. The pad and the strap are off
# most of the day, so without this each link sits in a 10 s scan / 2 s gap loop
# forever -- an ~83% active-scan duty cycle on the one radio. That starves other
# LE links on the same controller: on 2026-12-19 it was traced as the cause of
# the MX Master 3S dropping after a long idle and then refusing to reconnect,
# because an idle mouse stretches its connection interval and starts missing
# connection events. It is also self-harm -- the "Bluetooth is wedged (calls
# keep hanging)" restarts this project already logs are the same contention.
# hrv-daemon.py in tariqa-infra has always done this; the pad loop never did.
ABSENT_BACKOFF_START = 2.0    # seconds, after the first miss
ABSENT_BACKOFF_MAX   = 60.0   # worst case before the pad is noticed
ABSENT_BACKOFF_GROW  = 1.5


def radio():
    loop = asyncio.get_running_loop()
    return _radio_locks.setdefault(id(loop), asyncio.Lock())


async def _cancel_pending(client, device) -> None:
    """Undo a connect that timed out.

    A timed-out connect is NOT a no-op. By the time our ceiling fires, BlueZ has
    already handed LE Create Connection to the controller, and cancelling the
    Python coroutine does not cancel that. The attempt stays parked in the kernel
    as BT_CONNECT2 with a junk handle.

    This matters far beyond us: a controller allows only ONE outstanding LE
    connection attempt. An orphan holds that single slot forever, so every other
    LE device on the adapter becomes unreachable -- it can advertise all it likes
    and nothing is able to answer. On 2026-12-23 that was traced as the real cause
    of the MX Master 3S going dead for days: the strap is not worn most of the
    time, this connect hung, and the mouse could never be accepted again. A
    bluetoothd restart does not help, because the orphan lives in the kernel.

    Best effort, and deliberately loud when it fails: cancelling promptly is not
    proven to always work (a disconnect issued hours later did not clear one), so
    if the link is still there we say so rather than assume it went away.
    """
    with contextlib.suppress(Exception):
        await asyncio.wait_for(client.disconnect(), 10)
    addr = str(getattr(device, "address", device))
    with contextlib.suppress(Exception):
        await _btctl("disconnect", addr)
    with contextlib.suppress(Exception):
        if addr.lower() in (await _btctl("devices", "Connected")).lower():
            log.error("orphaned LE connect to %s survived cleanup -- it holds the adapter's "
                      "only LE connect slot, so other Bluetooth devices cannot reconnect "
                      "until the adapter is power-cycled (bluetoothctl power off / on)", addr)


@contextlib.asynccontextmanager
async def connected(device, **kw):
    client = BleakClient(device, **kw)
    async with radio():
        # hard ceiling: after a laptop sleep, BlueZ calls can hang without ever erroring
        try:
            await ceiling(client.connect(), kw.get("timeout", 20.0) + 15)
        except BaseException:
            # Must run inside the radio lock and before the exception escapes:
            # leaving the attempt parked blocks every LE device on this adapter.
            await _cancel_pending(client, device)
            raise
    try:
        yield client
    finally:
        with contextlib.suppress(Exception):
            await client.disconnect()


async def _btctl(*args) -> str:
    proc = await asyncio.create_subprocess_exec("bluetoothctl", *args, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.DEVNULL)
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=15)
    return out.decode("utf-8", "replace")


async def release_stale(matches) -> list[str]:
    """If this app crashed while connected, BlueZ keeps the link open with nobody using it, and
    the device stops advertising, so it can never be found again. On start, drop such leftover
    links to OUR devices (pad / heart-rate strap) so they advertise again. Only this computer's
    own connections are listed; a phone's connection is never affected. Not a GATT write."""
    released = []
    try:
        for line in (await _btctl("devices", "Connected")).splitlines():
            parts = line.split(" ", 2)
            if len(parts) == 3 and parts[0] == "Device" and matches(parts[2]):
                await _btctl("disconnect", parts[1])
                released.append(parts[2])
    except Exception as e:  # noqa: BLE001 — no bluetoothctl, timeout: just carry on
        log.info("could not check for leftover connections: %s", e)
    if released:
        log.warning("released leftover Bluetooth connection(s): %s", ", ".join(released))
        await asyncio.sleep(2)
    return released


_hangs = {"n": 0, "busy_since": None, "pad_up": False}
BUSY_LIMIT_S = 90   # BlueZ answering "InProgress" this long means a scan was left running


def note_hang(e) -> None:
    """Detects a wedged Bluetooth link and, under the autostart service, exits so systemd
    starts a fresh process (BlueZ drops a dead process's leftover scan). Two signs:
      * three hung Bluetooth calls in a row;
      * every call answering "Operation already in progress" for 90 s: a scan cut off by a
        ceiling never got stopped, and BlueZ refuses every new one until this process ends.
    Never while the pad is connected and streaming: then the link works, and restarting would
    drop it just because the heart-rate strap misbehaves. When started by hand, just keep
    retrying."""
    busy = "InProgress" in str(e)
    if busy:
        _hangs["busy_since"] = _hangs["busy_since"] or time.monotonic()
    else:
        _hangs["busy_since"] = None
    if isinstance(e, Hung):
        _hangs["n"] += 1
    elif not busy:
        _hangs["n"] = 0
    stuck = _hangs["busy_since"] and time.monotonic() - _hangs["busy_since"] >= BUSY_LIMIT_S
    if (_hangs["n"] >= 3 or stuck) and not _hangs["pad_up"] and os.environ.get("INVOCATION_ID"):
        log.error("Bluetooth is wedged (%s); restarting the dashboard process for a fresh link",
                  "scan left running" if stuck else "calls keep hanging")
        os._exit(3)


def is_pad_name(name: str) -> bool:
    return any(h in name.lower() for h in NAME_HINTS)


def looks_like_pad(device, adv) -> bool:
    name = (adv.local_name or device.name or "").lower()
    if any(h in name for h in NAME_HINTS):
        return True
    return any(short(u) == FTMS_SHORT for u in adv.service_uuids)


class PadLink:
    """Callbacks on `hub`: set_conn(state, **info), on_gatt(table), on_read(uuid, bytes), on_notify(uuid, bytes),
    on_disconnect()."""

    def __init__(self, hub, address: str | None = None):
        self.hub = hub
        self.address = address

    async def _find(self):
        async with radio():
            if self.address:
                return await ceiling(BleakScanner.find_device_by_address(self.address, timeout=10.0), SCAN_CEILING_S)
            return await ceiling(BleakScanner.find_device_by_filter(looks_like_pad, timeout=10.0), SCAN_CEILING_S)

    async def run(self):
        first = True
        async with radio():
            await release_stale(lambda n: is_pad_name(n) or (self.address or "?") in n)
        absent = ABSENT_BACKOFF_START
        while True:
            self.hub.set_conn("scanning" if first else "reconnecting")
            try:
                device = await self._find()
                if device is None:
                    await asyncio.sleep(absent)
                    absent = min(absent * ABSENT_BACKOFF_GROW, ABSENT_BACKOFF_MAX)
                    continue
                absent = ABSENT_BACKOFF_START   # it is here; be eager again
                await self._session(device)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 — any BLE error → retry
                log.warning("link error: %s %s", type(e).__name__, e)
                note_hang(e)
                self.hub.add_event("link", f"Connection problem: {e}")
            first = False
            self.hub.on_disconnect()
            await asyncio.sleep(3)

    async def _session(self, device):
        gone = asyncio.Event()
        name = device.name or device.address
        self.hub.set_conn("connecting", device=name, address=device.address)
        async with connected(device, timeout=20.0, disconnected_callback=lambda _c: gone.set()) as client:
            table = []
            for svc in client.services:
                for ch in svc.characteristics:
                    table.append({
                        "uuid": ch.uuid, "short": short(ch.uuid),
                        "name": CHARACTERISTICS.get(short(ch.uuid), "Unknown (vendor)"),
                        "service": SERVICES.get(short(svc.uuid), f"Vendor {short(svc.uuid)}"),
                        "props": list(ch.properties),
                    })
            self.hub.on_gatt(table)

            for svc in client.services:
                for ch in svc.characteristics:
                    if "read" in ch.properties:
                        try:
                            self.hub.on_read(ch.uuid, bytes(await client.read_gatt_char(ch)))
                        except Exception as e:  # noqa: BLE001
                            log.info("read %s failed: %s", ch.uuid, e)

            for svc in client.services:
                for ch in svc.characteristics:
                    if short(ch.uuid) in SKIP_SUBSCRIBE:
                        continue
                    if "notify" in ch.properties or "indicate" in ch.properties:
                        try:
                            await client.start_notify(ch, self._cb(ch.uuid))
                        except Exception as e:  # noqa: BLE001
                            log.info("subscribe %s failed: %s", ch.uuid, e)

            self.hub.set_conn("connected", device=name, address=device.address)
            _hangs["n"], _hangs["busy_since"] = 0, None
            self.hub.add_event("link", f"Connected to {name}")
            ctl = getattr(self.hub, "control", None)
            if ctl:
                ctl.attach(client)   # pause/start buttons; nothing is sent until one is pressed
            _hangs["pad_up"] = True
            try:
                await gone.wait()
            finally:
                _hangs["pad_up"] = False
                if ctl:
                    ctl.detach()
            self.hub.add_event("link", "Pad disconnected (asleep or out of range)")

    def _cb(self, uuid):
        def cb(_sender, data: bytearray):
            self.hub.on_notify(uuid, bytes(data))
        return cb


class ReplayLink:
    """Feeds a Phase-1 raw log through the same hub, for testing without the pad."""

    def __init__(self, hub, path: str, speedup: float = 1.0, loop: bool = True):
        self.hub, self.path, self.speedup, self.loop = hub, path, speedup, loop

    async def run(self):
        lines = [ln.split() for ln in open(self.path) if ln.strip()]
        while True:
            self.hub.set_conn("connecting", device="replay", address=self.path)
            seen = {}
            for p in lines:
                if len(p) >= 4 and p[1] in ("READ", "NOTIFY"):
                    seen.setdefault(p[2], "read" if p[1] == "READ" else "notify")
            self.hub.on_gatt([{"uuid": u, "short": short(u), "name": CHARACTERISTICS.get(short(u), "Unknown (vendor)"),
                               "service": "replay", "props": [k]} for u, k in seen.items()])
            self.hub.set_conn("replay", device="URTM051 (replay)", address=self.path)
            prev = None
            for p in lines:
                if len(p) < 4 or p[1] not in ("READ", "NOTIFY"):
                    continue
                h, m, s = p[0].split(":")
                t = int(h) * 3600 + int(m) * 60 + float(s)
                if prev is not None and p[1] == "NOTIFY":
                    await asyncio.sleep(max(0.0, (t - prev) / self.speedup))
                prev = t
                (self.hub.on_read if p[1] == "READ" else self.hub.on_notify)(p[2], bytes.fromhex(p[3]))
            self.hub.on_disconnect()
            if not self.loop:
                self.hub.set_conn("replay-ended")
                return
            await asyncio.sleep(2)


HR_SERVICE = "180d"
HR_MEASUREMENT = "2a37"
BATTERY = "2a19"


def looks_like_hr(device, adv) -> bool:
    name = (adv.local_name or device.name or "").lower()
    return name.startswith("whoop") or any(short(u) == HR_SERVICE for u in adv.service_uuids)


class HeartRateLink:
    """Read-only link to a standard BLE heart-rate sensor (e.g. WHOOP with 'Broadcast Heart Rate' on).

    Subscribes ONLY to Heart Rate Measurement (0x2A37) and Battery Level (0x2A19); reads Device
    Information. Vendor channels on the strap are never touched.
    Hub callbacks: set_hr_conn(state, **info), on_hr(bytes), on_hr_info(key, value).
    """

    def __init__(self, hub, address: str | None = None):
        self.hub = hub
        self.address = address

    async def run(self):
        first = True
        async with radio():
            await release_stale(lambda n: n.lower().startswith("whoop"))
        absent = ABSENT_BACKOFF_START
        while True:
            self.hub.set_hr_conn("scanning" if first else "reconnecting")
            try:
                async with radio():
                    if self.address:
                        device = await ceiling(BleakScanner.find_device_by_address(self.address, timeout=10.0), SCAN_CEILING_S)
                    else:
                        device = await ceiling(BleakScanner.find_device_by_filter(looks_like_hr, timeout=10.0), SCAN_CEILING_S)
                if device is None:
                    await asyncio.sleep(absent)
                    absent = min(absent * ABSENT_BACKOFF_GROW, ABSENT_BACKOFF_MAX)
                    continue
                absent = ABSENT_BACKOFF_START
                await self._session(device)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("heart-rate link error: %s %s", type(e).__name__, e)
                note_hang(e)
            first = False
            await asyncio.sleep(5)

    async def _session(self, device):
        gone = asyncio.Event()
        name = device.name or device.address
        self.hub.set_hr_conn("connecting", device=name, address=device.address)
        async with connected(device, timeout=30.0, disconnected_callback=lambda _c: gone.set()) as client:
            hrm = battery = None
            for svc in client.services:
                for ch in svc.characteristics:
                    s = short(ch.uuid)
                    if s in ("2a29", "2a24", "2a26") and "read" in ch.properties:
                        try:
                            val = bytes(await client.read_gatt_char(ch)).decode("utf-8", "replace").strip("\x00 ")
                            self.hub.on_hr_info({"2a29": "manufacturer", "2a24": "model", "2a26": "firmware"}[s], val)
                        except Exception:  # noqa: BLE001
                            pass
                    elif s == HR_MEASUREMENT:
                        hrm = ch
                    elif s == BATTERY:
                        battery = ch
            if hrm is None:
                raise RuntimeError(f"{name} has no heart-rate measurement")
            if battery is not None:
                try:
                    self.hub.on_hr_info("battery", bytes(await client.read_gatt_char(battery))[0])
                    if "notify" in battery.properties:
                        await client.start_notify(battery, lambda _s, d: self.hub.on_hr_info("battery", bytes(d)[0]))
                except Exception:  # noqa: BLE001
                    pass
            await client.start_notify(hrm, lambda _s, d: self.hub.on_hr(bytes(d)))
            self.hub.set_hr_conn("connected", device=name, address=device.address)
            _hangs["n"], _hangs["busy_since"] = 0, None
            self.hub.add_event("hr", f"Heart rate connected: {name}")
            await gone.wait()
            self.hub.add_event("hr", "Heart rate disconnected")
