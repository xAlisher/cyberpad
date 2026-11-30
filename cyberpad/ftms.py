"""FTMS parsers (Bluetooth SIG Fitness Machine Service 1.0 + GATT Specification Supplement).

Verified against:
  - FTMS v1.0 spec PDF, Table 4.5 (Treadmill Data flags), Tables 4.3/4.4 (feature bits),
    Table 4.12/4.13 (Training Status), Table 4.26 (Fitness Machine Status).
  - GSS YAML org.bluetooth.characteristic.treadmill_data / supported_speed_range /
    supported_inclination_range / supported_heart_rate_range (field types + resolutions).

Pure functions only: bytes in, dict out. No I/O.
"""

import struct

NOT_AVAILABLE_S16 = 0x7FFF  # 'Data Not Available' for inclination / ramp angle


class _Reader:
    def __init__(self, data: bytes):
        self.d = bytes(data)
        self.i = 0

    def remaining(self) -> int:
        return len(self.d) - self.i

    def _take(self, n: int) -> bytes:
        if self.remaining() < n:
            raise ValueError(f"packet too short: need {n} bytes at offset {self.i}, have {self.remaining()}")
        b = self.d[self.i:self.i + n]
        self.i += n
        return b

    def u8(self):
        return self._take(1)[0]

    def u16(self):
        return struct.unpack("<H", self._take(2))[0]

    def s16(self):
        return struct.unpack("<h", self._take(2))[0]

    def u24(self):
        b = self._take(3)
        return b[0] | (b[1] << 8) | (b[2] << 16)

    def rest(self) -> bytes:
        return self._take(self.remaining())


# Treadmill Data (0x2ACD). Order and types per GSS treadmill_data.yaml.
# Each entry: flag bit, presence-when, [(key, reader, scale, unit)].
_TREADMILL_FIELDS = [
    (0, 0, [("speed_kmh", "u16", 0.01, "km/h")]),          # bit 0 'More Data': field present when 0
    (1, 1, [("avg_speed_kmh", "u16", 0.01, "km/h")]),
    (2, 1, [("distance_m", "u24", 1, "m")]),
    (3, 1, [("incline_pct", "s16", 0.1, "%"), ("ramp_angle_deg", "s16", 0.1, "°")]),
    (4, 1, [("elev_gain_pos_m", "u16", 0.1, "m"), ("elev_gain_neg_m", "u16", 0.1, "m")]),
    (5, 1, [("pace_s", "u16", 1, "s")]),                    # GSS: uint16 seconds (not uint8 km/min)
    (6, 1, [("avg_pace_s", "u16", 1, "s")]),
    (7, 1, [("energy_total_kcal", "u16", 1, "kcal"), ("energy_per_hour_kcal", "u16", 1, "kcal/h"),
            ("energy_per_min_kcal", "u8", 1, "kcal/min")]),
    (8, 1, [("heart_rate_bpm", "u8", 1, "bpm")]),
    (9, 1, [("met", "u8", 0.1, "MET")]),                   # resolution not stated in GSS; 0.1 assumed (unverified)
    (10, 1, [("elapsed_s", "u16", 1, "s")]),
    (11, 1, [("remaining_s", "u16", 1, "s")]),
    (12, 1, [("force_on_belt_n", "s16", 1, "N"), ("power_w", "s16", 1, "W")]),
]

# 'Data not available' sentinels per GSS (energy fields use 0xFFFF / 0xFF; incline uses 0x7FFF).
_SENTINELS = {
    "incline_pct": 0x7FFF, "ramp_angle_deg": 0x7FFF,
    "energy_total_kcal": 0xFFFF, "energy_per_hour_kcal": 0xFFFF, "energy_per_min_kcal": 0xFF,
}


def parse_treadmill_data(data: bytes) -> dict:
    """Parse a Treadmill Data notification.

    Returns {"flags": int, "fields": {key: value}, "units": {...}, "unavailable": [keys],
             "more_data": bool, "unknown_flag_bits": [bits], "extra_hex": str}
    Fields carrying 'data not available' sentinels are listed in 'unavailable', not in 'fields'.
    Bytes left after all spec-defined fields (vendor extension) are returned as hex in 'extra_hex'.
    """
    r = _Reader(data)
    flags = r.u16()
    fields, units, unavailable = {}, {}, []
    for bit, present_when, specs in _TREADMILL_FIELDS:
        if ((flags >> bit) & 1) != present_when:
            continue
        for key, kind, scale, unit in specs:
            raw = getattr(r, kind)()
            if _SENTINELS.get(key) == raw:
                unavailable.append(key)
                continue
            fields[key] = round(raw * scale, 3) if scale != 1 else raw
            units[key] = unit
    unknown_bits = [b for b in range(13, 16) if (flags >> b) & 1]
    return {
        "flags": flags,
        "more_data": bool(flags & 1),
        "fields": fields,
        "units": units,
        "unavailable": unavailable,
        "unknown_flag_bits": unknown_bits,
        "extra_hex": r.rest().hex(),
    }


def apply_urevo_extension(parsed: dict) -> dict:
    """UREVO CyberPad (URTM051) vendor extension, observed in Phase 1 — NOT part of FTMS.

    The pad sets reserved flag bit 13 and appends 3 bytes after the spec fields. They count up
    ~1.3/s at 2 km/h and the Feature characteristic sets 'Step Count Supported', so they are read
    as a little-endian uint24 step count. Returns {"steps": n} or {}.
    """
    extra = bytes.fromhex(parsed.get("extra_hex", ""))
    if 13 in parsed.get("unknown_flag_bits", []) and len(extra) >= 3:
        return {"steps": extra[0] | (extra[1] << 8) | (extra[2] << 16)}
    return {}


MACHINE_FEATURES = [
    "Average Speed", "Cadence", "Total Distance", "Inclination", "Elevation Gain", "Pace",
    "Step Count", "Resistance Level", "Stride Count", "Expended Energy", "Heart Rate Measurement",
    "Metabolic Equivalent", "Elapsed Time", "Remaining Time", "Power Measurement",
    "Force on Belt and Power Output", "User Data Retention",
]
TARGET_FEATURES = [
    "Speed Target", "Inclination Target", "Resistance Target", "Power Target", "Heart Rate Target",
    "Targeted Expended Energy", "Targeted Step Number", "Targeted Stride Number", "Targeted Distance",
    "Targeted Training Time", "Targeted Time in 2 HR Zones", "Targeted Time in 3 HR Zones",
    "Targeted Time in 5 HR Zones", "Indoor Bike Simulation", "Wheel Circumference", "Spin Down Control",
    "Targeted Cadence",
]


def _bits(value: int, names: list) -> list:
    out = []
    for i in range(32):
        if (value >> i) & 1:
            out.append(names[i] if i < len(names) else f"Reserved bit {i}")
    return out


def parse_machine_feature(data: bytes) -> dict:
    r = _Reader(data)
    mf, tf = struct.unpack("<II", r._take(8))
    return {"machine": _bits(mf, MACHINE_FEATURES), "target": _bits(tf, TARGET_FEATURES),
            "machine_raw": mf, "target_raw": tf}


def parse_speed_range(data: bytes) -> dict:
    lo, hi, step = struct.unpack("<HHH", bytes(data)[:6])
    return {"min_kmh": lo / 100, "max_kmh": hi / 100, "step_kmh": step / 100}


def parse_incline_range(data: bytes) -> dict:
    lo, hi, step = struct.unpack("<hhH", bytes(data)[:6])
    return {"min_pct": lo / 10, "max_pct": hi / 10, "step_pct": step / 10}


def parse_hr_range(data: bytes) -> dict:
    lo, hi, step = bytes(data)[:3]
    return {"min_bpm": lo, "max_bpm": hi, "step_bpm": step}


TRAINING_STATUS = {
    0x00: "Other", 0x01: "Idle", 0x02: "Warming Up", 0x03: "Low Intensity Interval",
    0x04: "High Intensity Interval", 0x05: "Recovery Interval", 0x06: "Isometric",
    0x07: "Heart Rate Control", 0x08: "Fitness Test", 0x09: "Speed Too Low",
    0x0A: "Speed Too High", 0x0B: "Cool Down", 0x0C: "Watt Control",
    0x0D: "Manual Mode (Quick Start)", 0x0E: "Pre-Workout", 0x0F: "Post-Workout",
}


def parse_training_status(data: bytes) -> dict:
    d = bytes(data)
    flags, status = d[0], d[1]
    text = d[2:].decode("utf-8", "replace") if (flags & 1) and len(d) > 2 else ""
    return {"code": status, "status": TRAINING_STATUS.get(status, f"Reserved 0x{status:02x}"), "string": text}


def parse_machine_status(data: bytes) -> dict:
    d = bytes(data)
    op, p = d[0], d[1:]
    if op == 0x01:
        return {"code": op, "text": "Reset"}
    if op == 0x02:
        what = {1: "Stopped", 2: "Paused"}.get(p[0], f"0x{p[0]:02x}") if p else "Stopped/Paused"
        return {"code": op, "text": f"{what} by user"}
    if op == 0x03:
        return {"code": op, "text": "Stopped by safety key"}
    if op == 0x04:
        return {"code": op, "text": "Started / resumed by user"}
    if op == 0x05 and len(p) >= 2:
        return {"code": op, "text": f"Target speed → {struct.unpack('<H', p[:2])[0] / 100:.2f} km/h"}
    if op == 0x06 and len(p) >= 2:
        return {"code": op, "text": f"Target incline → {struct.unpack('<h', p[:2])[0] / 10:.1f} %"}
    if op == 0xFF:
        return {"code": op, "text": "Control permission lost"}
    names = {0x07: "Target resistance changed", 0x08: "Target power changed", 0x09: "Target heart rate changed",
             0x0A: "Targeted energy changed", 0x0B: "Targeted steps changed", 0x0C: "Targeted strides changed",
             0x0D: "Targeted distance changed", 0x0E: "Targeted time changed"}
    return {"code": op, "text": f"{names.get(op, f'Status 0x{op:02x}')} ({p.hex() or 'no parameter'})"}
