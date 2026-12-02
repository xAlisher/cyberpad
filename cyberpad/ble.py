"""Bluetooth link to the pad: find → connect → read → subscribe → wait → reconnect, forever.

READ-ONLY BY DESIGN. This module only ever calls read_gatt_char and start_notify. It never
calls write_gatt_char, and it deliberately does not even subscribe to the FTMS Control Point
(0x2AD9), since that channel only carries replies to commands we never send.
(tests/test_readonly.py fails if a write call is ever added to the package.)
"""

import asyncio
import contextlib
import logging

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


def radio():
    loop = asyncio.get_running_loop()
    return _radio_locks.setdefault(id(loop), asyncio.Lock())


@contextlib.asynccontextmanager
async def connected(device, **kw):
    client = BleakClient(device, **kw)
    async with radio():
        await client.connect()
    try:
        yield client
    finally:
        with contextlib.suppress(Exception):
            await client.disconnect()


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
                return await BleakScanner.find_device_by_address(self.address, timeout=10.0)
            return await BleakScanner.find_device_by_filter(looks_like_pad, timeout=10.0)

    async def run(self):
        first = True
        while True:
            self.hub.set_conn("scanning" if first else "reconnecting")
            try:
                device = await self._find()
                if device is None:
                    await asyncio.sleep(2)
                    continue
                await self._session(device)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 — any BLE error → retry
                log.warning("link error: %s %s", type(e).__name__, e)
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
            self.hub.add_event("link", f"Connected to {name}")
            await gone.wait()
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
        while True:
            self.hub.set_hr_conn("scanning" if first else "reconnecting")
            try:
                async with radio():
                    if self.address:
                        device = await BleakScanner.find_device_by_address(self.address, timeout=10.0)
                    else:
                        device = await BleakScanner.find_device_by_filter(looks_like_hr, timeout=10.0)
                if device is None:
                    await asyncio.sleep(5)
                    continue
                await self._session(device)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("heart-rate link error: %s %s", type(e).__name__, e)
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
            self.hub.add_event("hr", f"Heart rate connected: {name}")
            await gone.wait()
            self.hub.add_event("hr", "Heart rate disconnected")
