"""Heart Rate Measurement (0x2A37) parser — Bluetooth SIG Heart Rate Service.

Verified against GSS org.bluetooth.characteristic.heart_rate_measurement.yaml:
  flags uint8: bit0 value format (0=uint8, 1=uint16), bit1 sensor contact detected,
  bit2 sensor contact supported, bit3 energy expended present (uint16 kJ),
  bit4 RR-intervals present (uint16[n], 1/1024 s).
"""

import struct


def parse_heart_rate(data: bytes) -> dict:
    d = bytes(data)
    flags = d[0]
    i = 1
    if flags & 0x01:
        bpm = struct.unpack_from("<H", d, i)[0]
        i += 2
    else:
        bpm = d[i]
        i += 1
    contact = None
    if flags & 0x04:  # contact supported → bit1 is meaningful
        contact = bool(flags & 0x02)
    energy_kj = None
    if flags & 0x08:
        energy_kj = struct.unpack_from("<H", d, i)[0]
        i += 2
    rr_ms = []
    if flags & 0x10:
        while i + 2 <= len(d):
            rr_ms.append(round(struct.unpack_from("<H", d, i)[0] * 1000 / 1024))
            i += 2
    return {"bpm": bpm, "contact": contact, "energy_kj": energy_kj, "rr_ms": rr_ms}
