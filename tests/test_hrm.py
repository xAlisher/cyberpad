import struct

from cyberpad.hrm import parse_heart_rate


def test_captured_whoop_packets():
    # Captured from a WHOOP (Broadcast Heart Rate) on 2026-11-30: flags 0x00, uint8 bpm.
    assert parse_heart_rate(bytes.fromhex("0061")) == {"bpm": 97, "contact": None, "energy_kj": None, "rr_ms": []}
    assert parse_heart_rate(bytes.fromhex("005f"))["bpm"] == 95


def test_uint16_value_contact_energy_rr():
    pkt = bytes([0x01 | 0x02 | 0x04 | 0x08 | 0x10]) + struct.pack("<HHHH", 301, 1234, 1024, 512)
    r = parse_heart_rate(pkt)
    assert r == {"bpm": 301, "contact": True, "energy_kj": 1234, "rr_ms": [1000, 500]}


def test_contact_supported_but_lost():
    assert parse_heart_rate(bytes([0x04, 70]))["contact"] is False
