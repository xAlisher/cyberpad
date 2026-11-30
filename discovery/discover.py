"""Phase 1 discovery for the UREVO CyberPad (READ-ONLY).

Scans, connects, dumps the GATT table, reads every readable characteristic and
subscribes to every notify/indicate characteristic for N seconds, logging raw hex.

SAFETY: this script never calls write_gatt_char. Subscribing (start_notify) only
enables notifications on the client side of the link; it sends no command to the
treadmill and cannot move the belt.
"""

import argparse
import asyncio
import datetime as dt
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from bleak import BleakClient, BleakScanner  # noqa: E402

from cyberpad.uuids import CHARACTERISTICS, FTMS_SERVICE, SERVICES, short  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
NAME_HINTS = ("urvo", "urevo", "cyberpad", "cyber pad", "walkingpad")


def now() -> str:
    return dt.datetime.now().strftime("%H:%M:%S.%f")[:-3]


def label(uuid: str, table: dict) -> str:
    s = short(uuid)
    n = table.get(s)
    return f"{s} ({n})" if n else f"{s} (UNKNOWN / vendor)"


async def scan(timeout: float):
    print(f"Scanning for {timeout:.0f}s ...")
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    rows = []
    for addr, (dev, adv) in found.items():
        name = adv.local_name or dev.name or ""
        rows.append((addr, name, adv.rssi, [short(u) for u in adv.service_uuids], adv))
    rows.sort(key=lambda r: r[2] if r[2] is not None else -999, reverse=True)
    return rows


def pick(rows):
    for r in rows:
        if any(h in r[1].lower() for h in NAME_HINTS):
            return r
    for r in rows:
        if "1826" in r[3]:
            return r
    return None


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--address", help="Connect to this MAC address instead of auto-picking")
    ap.add_argument("--scan", type=float, default=10.0, help="Scan seconds")
    ap.add_argument("--listen", type=float, default=60.0, help="Seconds to listen to notifications")
    ap.add_argument("--wait", type=float, default=0, help="Keep re-scanning up to this many seconds until the pad appears")
    args = ap.parse_args()

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    raw_path = os.path.join(HERE, f"raw-{stamp}.log")
    raw = open(raw_path, "w")

    def log(line: str):
        raw.write(line + "\n")
        raw.flush()

    report = ["# CyberPad discovery report", "", f"Run: {dt.datetime.now().isoformat(timespec='seconds')}", ""]

    rows = await scan(args.scan)
    deadline = time.monotonic() + args.wait
    while not args.address and not pick(rows) and time.monotonic() < deadline:
        print("Treadmill not visible yet; scanning again ...")
        rows = await scan(args.scan)
    report += ["## Nearby BLE devices", "", "| Address | Name | RSSI | Advertised services |", "|---|---|---|---|"]
    print(f"\n{'ADDRESS':<18} {'RSSI':>5}  NAME / SERVICES")
    for addr, name, rssi, svcs, adv in rows:
        print(f"{addr:<18} {rssi!s:>5}  {name or '-'}  {' '.join(svcs)}")
        report.append(f"| {addr} | {name or '-'} | {rssi} | {', '.join(svcs) or '-'} |")
        if adv.manufacturer_data and any(h in name.lower() for h in NAME_HINTS):
            for k, v in adv.manufacturer_data.items():
                report.append(f"|  | manufacturer data 0x{k:04x} | | {v.hex()} |")
    report.append("")

    if args.address:
        target = args.address
        tname = next((r[1] for r in rows if r[0].lower() == target.lower()), "?")
    else:
        p = pick(rows)
        if not p:
            msg = "No treadmill found (no URVO/UREVO/CyberPad name, nothing advertising 0x1826)."
            print("\n" + msg + " Is the pad on, and the phone app closed?")
            report += ["## Result", "", msg]
            open(os.path.join(HERE, "report.md"), "w").write("\n".join(report) + "\n")
            return 1
        target, tname = p[0], p[1]
    print(f"\nTarget: {tname} [{target}] — connecting ...")
    report += [f"## Target: {tname} [{target}]", ""]

    def on_disconnect(_c):
        print(f"{now()} DISCONNECTED by device/stack")
        log(f"{now()} DISCONNECTED")

    async with BleakClient(target, timeout=20.0, disconnected_callback=on_disconnect) as client:
        print("Connected.")
        log(f"{now()} CONNECTED {target}")
        services = client.services
        ftms_present = False
        ftms_chars, vendor_services, notify_chars, read_values = [], [], [], {}

        report += ["## GATT table", ""]
        for svc in services:
            s_label = label(svc.uuid, SERVICES)
            report += [f"### Service {s_label}", f"`{svc.uuid}`", "", "| Characteristic | UUID | Properties | Handle |", "|---|---|---|---|"]
            if svc.uuid.lower() == FTMS_SERVICE:
                ftms_present = True
            if short(svc.uuid) not in SERVICES:
                vendor_services.append(svc.uuid)
            print(f"\nService {s_label}")
            for ch in svc.characteristics:
                props = ",".join(ch.properties)
                c_label = label(ch.uuid, CHARACTERISTICS)
                print(f"  {c_label:<55} [{props}] h={ch.handle}")
                report.append(f"| {c_label} | `{ch.uuid}` | {props} | {ch.handle} |")
                if svc.uuid.lower() == FTMS_SERVICE:
                    ftms_chars.append(c_label)
                if "notify" in ch.properties or "indicate" in ch.properties:
                    notify_chars.append(ch)
            report.append("")

        # Read every readable characteristic
        report += ["## Read values", "", "| Characteristic | Hex | As text |", "|---|---|---|"]
        print("\nReading readable characteristics ...")
        for svc in services:
            for ch in svc.characteristics:
                if "read" not in ch.properties:
                    continue
                c_label = label(ch.uuid, CHARACTERISTICS)
                try:
                    val = bytes(await client.read_gatt_char(ch))
                    txt = val.decode("utf-8", "replace") if val and all(32 <= b < 127 for b in val) else ""
                    read_values[ch.uuid] = val
                    print(f"  {c_label:<55} {val.hex(' ')}  {txt}")
                    log(f"{now()} READ {ch.uuid} {val.hex()}")
                    report.append(f"| {c_label} | `{val.hex(' ')}` | {txt} |")
                except Exception as e:  # noqa: BLE001
                    print(f"  {c_label:<55} read failed: {e}")
                    report.append(f"| {c_label} | read failed: {e} | |")
        report.append("")

        # Subscribe to all notify/indicate characteristics
        counts = {ch.uuid: 0 for ch in notify_chars}
        samples = {ch.uuid: [] for ch in notify_chars}

        def make_cb(uuid):
            def cb(_sender, data: bytearray):
                counts[uuid] += 1
                h = bytes(data).hex()
                if len(samples[uuid]) < 8 or h != samples[uuid][-1][1]:
                    if len(samples[uuid]) < 40:
                        samples[uuid].append((now(), h))
                log(f"{now()} NOTIFY {uuid} {h}")
                print(f"  {now()} {short(uuid)} {bytes(data).hex(' ')}")
            return cb

        print(f"\nSubscribing to {len(notify_chars)} characteristic(s); listening {args.listen:.0f}s. Walk now.")
        subscribed = []
        for ch in notify_chars:
            try:
                await client.start_notify(ch, make_cb(ch.uuid))
                subscribed.append(ch)
            except Exception as e:  # noqa: BLE001
                print(f"  could not subscribe {short(ch.uuid)}: {e}")
                log(f"{now()} SUBSCRIBE_FAIL {ch.uuid} {e}")
        t0 = time.monotonic()
        while time.monotonic() - t0 < args.listen and client.is_connected:
            await asyncio.sleep(0.5)
        print(f"{now()} listen ended after {time.monotonic() - t0:.0f}s, connected={client.is_connected}")
        log(f"{now()} LISTEN_END {time.monotonic() - t0:.0f}s connected={client.is_connected}")
        for ch in subscribed:
            try:
                await client.stop_notify(ch)
            except Exception:  # noqa: BLE001
                pass

    report += ["## Notifications", "", f"Listened {args.listen:.0f}s.", "", "| Characteristic | Packets | Properties |", "|---|---|---|"]
    for ch in notify_chars:
        report.append(f"| {label(ch.uuid, CHARACTERISTICS)} | {counts[ch.uuid]} | {','.join(ch.properties)} |")
    report.append("")
    for ch in notify_chars:
        if samples[ch.uuid]:
            report += [f"### Distinct samples: {label(ch.uuid, CHARACTERISTICS)}", "", "```"]
            report += [f"{t} {h}" for t, h in samples[ch.uuid]]
            report += ["```", ""]

    silent = all(c == 0 for c in counts.values())
    summary = [
        "## Summary",
        "",
        f"- FTMS service (0x1826) present: **{'yes' if ftms_present else 'no'}**",
        f"- FTMS characteristics: {', '.join(ftms_chars) or 'none'}",
        f"- Unknown / vendor services: {', '.join(vendor_services) or 'none'}",
        f"- Notifying characteristics: {len(notify_chars)}; total packets: {sum(counts.values())}",
        f"- Data silent: **{'YES — a vendor unlock may be required' if silent else 'no, data flowed'}**",
        f"- Raw log: `{os.path.basename(raw_path)}`",
    ]
    report += summary
    open(os.path.join(HERE, "report.md"), "w").write("\n".join(report) + "\n")
    raw.close()
    print("\n" + "\n".join(summary))
    print(f"\nSaved {os.path.join(HERE, 'report.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
