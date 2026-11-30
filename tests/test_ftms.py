import struct

import pytest

from cyberpad import ftms

# --- Real packets captured from the CyberPad (URTM051) in Phase 1 -------------------------

IDLE = "9c25000000000000000000000000000000000000000000000000"
WALK_2KMH_60M = "9c25c8003c000000000000000000000400000000007400920000"
WALK_20M = "9c25c80014000000000000000000000200000000003700420000"


def test_captured_idle_packet():
    p = ftms.parse_treadmill_data(bytes.fromhex(IDLE))
    assert p["flags"] == 0x259C
    assert p["fields"]["speed_kmh"] == 0
    assert p["unknown_flag_bits"] == [13]
    assert p["extra_hex"] == "000000"


def test_captured_walking_packet():
    p = ftms.parse_treadmill_data(bytes.fromhex(WALK_2KMH_60M))
    f = p["fields"]
    assert f["speed_kmh"] == 2.0
    assert f["distance_m"] == 60
    assert f["incline_pct"] == 0
    assert f["ramp_angle_deg"] == 0
    assert f["elev_gain_pos_m"] == 0 and f["elev_gain_neg_m"] == 0
    assert f["energy_total_kcal"] == 4
    assert f["energy_per_hour_kcal"] == 0 and f["energy_per_min_kcal"] == 0
    assert f["heart_rate_bpm"] == 0
    assert f["elapsed_s"] == 116
    assert "pace_s" not in f and "avg_speed_kmh" not in f
    assert ftms.apply_urevo_extension(p) == {"steps": 146}


def test_captured_second_packet():
    p = ftms.parse_treadmill_data(bytes.fromhex(WALK_20M))
    assert p["fields"]["distance_m"] == 20
    assert p["fields"]["elapsed_s"] == 55
    assert ftms.apply_urevo_extension(p) == {"steps": 66}


# --- Synthetic packets built field-by-field from the spec (FTMS Table 4.5 + GSS) ---------

def test_all_fields_in_spec_order():
    flags = 0x1FFE  # bits 1..12 set, bit 0 clear (=> speed present)
    body = (
        struct.pack("<H", 1234)            # speed 12.34 km/h
        + struct.pack("<H", 1000)          # average speed 10.00
        + (70000).to_bytes(3, "little")    # total distance uint24
        + struct.pack("<hh", -25, 15)      # inclination -2.5 %, ramp angle 1.5 deg
        + struct.pack("<HH", 123, 4)       # elevation +12.3 m / -0.4 m
        + struct.pack("<H", 300)           # instantaneous pace, uint16 seconds
        + struct.pack("<H", 360)           # average pace
        + struct.pack("<HHB", 250, 600, 10)  # total kcal, kcal/h, kcal/min
        + struct.pack("<B", 142)           # heart rate
        + struct.pack("<B", 45)            # MET
        + struct.pack("<HH", 3600, 600)    # elapsed, remaining
        + struct.pack("<hh", -5, 150)      # force on belt, power
    )
    p = ftms.parse_treadmill_data(struct.pack("<H", flags) + body)
    assert p["fields"] == {
        "speed_kmh": 12.34, "avg_speed_kmh": 10.0, "distance_m": 70000,
        "incline_pct": -2.5, "ramp_angle_deg": 1.5,
        "elev_gain_pos_m": 12.3, "elev_gain_neg_m": 0.4,
        "pace_s": 300, "avg_pace_s": 360,
        "energy_total_kcal": 250, "energy_per_hour_kcal": 600, "energy_per_min_kcal": 10,
        "heart_rate_bpm": 142, "met": 4.5, "elapsed_s": 3600, "remaining_s": 600,
        "force_on_belt_n": -5, "power_w": 150,
    }
    assert p["extra_hex"] == "" and p["unknown_flag_bits"] == []


def test_more_data_bit_means_no_speed():
    p = ftms.parse_treadmill_data(struct.pack("<HH", 0x0401, 42))  # More Data + elapsed time
    assert "speed_kmh" not in p["fields"]
    assert p["fields"]["elapsed_s"] == 42
    assert p["more_data"] is True


def test_data_not_available_sentinels():
    pkt = struct.pack("<H", 0x0088) + struct.pack("<H", 100) + struct.pack("<hh", 0x7FFF, 0x7FFF) \
        + struct.pack("<HHB", 0xFFFF, 0xFFFF, 0xFF)
    p = ftms.parse_treadmill_data(pkt)
    assert p["fields"] == {"speed_kmh": 1.0}
    assert set(p["unavailable"]) == {"incline_pct", "ramp_angle_deg", "energy_total_kcal",
                                     "energy_per_hour_kcal", "energy_per_min_kcal"}


def test_truncated_packet_raises():
    with pytest.raises(ValueError):
        ftms.parse_treadmill_data(bytes.fromhex("9c25c800"))


def test_no_extension_without_bit13():
    p = ftms.parse_treadmill_data(struct.pack("<HH", 0x0000, 100))
    assert ftms.apply_urevo_extension(p) == {}


# --- Static characteristics, values read from the pad ------------------------------------

def test_feature_flags_from_pad():
    f = ftms.parse_machine_feature(bytes.fromhex("5c16000003000000"))
    assert f["machine"] == ["Total Distance", "Inclination", "Elevation Gain", "Step Count",
                            "Expended Energy", "Heart Rate Measurement", "Elapsed Time"]
    assert f["target"] == ["Speed Target", "Inclination Target"]


def test_ranges_from_pad():
    assert ftms.parse_speed_range(bytes.fromhex("640058020a00")) == {"min_kmh": 1.0, "max_kmh": 6.0, "step_kmh": 0.1}
    assert ftms.parse_incline_range(bytes.fromhex("00008c000a00")) == {"min_pct": 0.0, "max_pct": 14.0, "step_pct": 1.0}
    assert ftms.parse_incline_range(struct.pack("<hhH", -30, 150, 5))["min_pct"] == -3.0
    assert ftms.parse_hr_range(bytes.fromhex("28f001")) == {"min_bpm": 40, "max_bpm": 240, "step_bpm": 1}


def test_training_status_from_pad():
    assert ftms.parse_training_status(bytes.fromhex("0101"))["status"] == "Idle"
    assert ftms.parse_training_status(bytes.fromhex("010e"))["status"] == "Pre-Workout"
    assert ftms.parse_training_status(bytes.fromhex("010d"))["status"] == "Manual Mode (Quick Start)"
    assert ftms.parse_training_status(b"\x01\x0dHi")["string"] == "Hi"


def test_machine_status():
    assert ftms.parse_machine_status(bytes.fromhex("04"))["text"] == "Started / resumed by user"
    assert ftms.parse_machine_status(bytes.fromhex("0201"))["text"] == "Stopped by user"
    assert ftms.parse_machine_status(bytes.fromhex("0202"))["text"] == "Paused by user"
    assert "2.50 km/h" in ftms.parse_machine_status(bytes.fromhex("05fa00"))["text"]
    assert "-1.0 %" in ftms.parse_machine_status(bytes.fromhex("06f6ff"))["text"]
