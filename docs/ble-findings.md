# UREVO CyberPad (URTM051) — Bluetooth findings

Captured with `discovery/discover.py` (read-only). Device serial number, system ID and Bluetooth addresses are redacted.


## GATT table

### Service fee0 (UNKNOWN / vendor)
`0000fee0-0000-1000-8000-00805f9b34fb`

| Characteristic | UUID | Properties | Handle |
|---|---|---|---|
| fee2 (UNKNOWN / vendor) | `0000fee2-0000-1000-8000-00805f9b34fb` | write-without-response,write | 37 |
| fee1 (UNKNOWN / vendor) | `0000fee1-0000-1000-8000-00805f9b34fb` | notify | 34 |

### Service 5833ff01-9b8b-5191-6142-22a4536ef123 (UNKNOWN / vendor)
`5833ff01-9b8b-5191-6142-22a4536ef123`

| Characteristic | UUID | Properties | Handle |
|---|---|---|---|
| 5833ff02-9b8b-5191-6142-22a4536ef123 (UNKNOWN / vendor) | `5833ff02-9b8b-5191-6142-22a4536ef123` | write | 69 |
| 5833ff03-9b8b-5191-6142-22a4536ef123 (UNKNOWN / vendor) | `5833ff03-9b8b-5191-6142-22a4536ef123` | notify | 71 |

### Service 1801 (Generic Attribute)
`00001801-0000-1000-8000-00805f9b34fb`

| Characteristic | UUID | Properties | Handle |
|---|---|---|---|
| 2a05 (Service Changed) | `00002a05-0000-1000-8000-00805f9b34fb` | indicate | 9 |

### Service 180a (Device Information)
`0000180a-0000-1000-8000-00805f9b34fb`

| Characteristic | UUID | Properties | Handle |
|---|---|---|---|
| 2a23 (System ID) | redacted | |
| 2a25 (Serial Number) | redacted | |
| 2a27 (Hardware Revision) | `00002a27-0000-1000-8000-00805f9b34fb` | read | 21 |
| 2a26 (Firmware Revision) | `00002a26-0000-1000-8000-00805f9b34fb` | read | 19 |
| 2a24 (Model Number) | `00002a24-0000-1000-8000-00805f9b34fb` | read | 15 |
| 2a28 (Software Revision) | `00002a28-0000-1000-8000-00805f9b34fb` | read | 23 |
| 2a29 (Manufacturer Name) | `00002a29-0000-1000-8000-00805f9b34fb` | read | 25 |

### Service fff0 (UNKNOWN / vendor)
`0000fff0-0000-1000-8000-00805f9b34fb`

| Characteristic | UUID | Properties | Handle |
|---|---|---|---|
| fff1 (UNKNOWN / vendor) | `0000fff1-0000-1000-8000-00805f9b34fb` | notify | 28 |
| fff2 (UNKNOWN / vendor) | `0000fff2-0000-1000-8000-00805f9b34fb` | write-without-response,write | 31 |

### Service 1826 (Fitness Machine (FTMS))
`00001826-0000-1000-8000-00805f9b34fb`

| Characteristic | UUID | Properties | Handle |
|---|---|---|---|
| 2ad5 (Supported Inclination Range) | `00002ad5-0000-1000-8000-00805f9b34fb` | read | 54 |
| 2ad4 (Supported Speed Range) | `00002ad4-0000-1000-8000-00805f9b34fb` | read | 51 |
| 2ad9 (Fitness Machine Control Point) | `00002ad9-0000-1000-8000-00805f9b34fb` | write,indicate | 60 |
| 2ad3 (Training Status) | `00002ad3-0000-1000-8000-00805f9b34fb` | read,notify | 47 |
| 2ada (Fitness Machine Status) | `00002ada-0000-1000-8000-00805f9b34fb` | notify | 64 |
| 2ad7 (Supported Heart Rate Range) | `00002ad7-0000-1000-8000-00805f9b34fb` | read | 57 |
| 2acc (Fitness Machine Feature) | `00002acc-0000-1000-8000-00805f9b34fb` | read | 40 |
| 2acd (Treadmill Data) | `00002acd-0000-1000-8000-00805f9b34fb` | notify | 43 |

## Read values

| Characteristic | Hex | As text |
|---|---|---|
| 2a23 (System ID) | redacted | |
| 2a25 (Serial Number) | redacted | |
| 2a27 (Hardware Revision) | `56 30 30 32` | V002 |
| 2a26 (Firmware Revision) | `56 39 30 2e 30 38 2e 31 35` | V90.08.15 |
| 2a24 (Model Number) | `55 52 54 4d 30 35 31` | URTM051 |
| 2a28 (Software Revision) | `56 30 33 2e 30 31 2e 30 33` | V03.01.03 |
| 2a29 (Manufacturer Name) | `55 52 45 56 4f` | UREVO |
| 2ad5 (Supported Inclination Range) | `00 00 8c 00 0a 00` |  |
| 2ad4 (Supported Speed Range) | `64 00 58 02 0a 00` |  |
| 2ad3 (Training Status) | `01 01` |  |
| 2ad7 (Supported Heart Rate Range) | `28 f0 01` |  |
| 2acc (Fitness Machine Feature) | `5c 16 00 00 03 00 00 00` |  |

## Notifications

Listened 120s.

| Characteristic | Packets | Properties |
|---|---|---|
| fee1 (UNKNOWN / vendor) | 0 | notify |
| 5833ff03-9b8b-5191-6142-22a4536ef123 (UNKNOWN / vendor) | 0 | notify |
| 2a05 (Service Changed) | 0 | indicate |
| fff1 (UNKNOWN / vendor) | 0 | notify |
| 2ad9 (Fitness Machine Control Point) | 0 | write,indicate |
| 2ad3 (Training Status) | 2 | read,notify |
| 2ada (Fitness Machine Status) | 1 | notify |
| 2acd (Treadmill Data) | 130 | notify |

### Distinct samples: 2ad3 (Training Status)

```
14:02:39.164 010e
14:02:41.893 010d
```

### Distinct samples: 2ada (Fitness Machine Status)

```
14:02:41.893 04
```

### Distinct samples: 2acd (Treadmill Data)

```
14:02:39.193 9c25000000000000000000000000000000000000000000000000
14:02:40.063 9c25000000000000000000000000000000000000000000000000
14:02:40.933 9c25000000000000000000000000000000000000000000000000
14:02:42.853 9c25640000000000000000000000000000000000000100000000
14:02:43.724 9c25640000000000000000000000000000000000000200000000
14:02:44.625 9c25640000000000000000000000000000000000000200000000
14:02:45.524 9c25640000000000000000000000000000000000000300010000
14:02:46.425 9c25640000000000000000000000000000000000000400020000
14:02:47.354 9c25640000000000000000000000000000000000000500020000
14:02:48.254 9c25640000000000000000000000000000000000000600030000
14:02:49.155 9c25640000000000000000000000000000000000000700040000
14:02:50.084 9c25640000000000000000000000000000000000000800040000
14:02:50.985 9c25640000000000000000000000000000000000000900060000
14:02:51.914 9c25640000000000000000000000000000000000000a00070000
14:02:52.905 9c256e0000000000000000000000000000000000000b00070000
14:02:53.743 9c25820000000000000000000000000000000000000c00080000
14:02:54.705 9c25a00000000000000000000000000000000000000d00090000
14:02:55.546 9c25be0000000000000000000000000000000000000d000b0000
14:02:56.475 9c25c80000000000000000000000000000000000000e000c0000
14:02:57.375 9c25c80000000000000000000000000000000000000f000d0000
14:02:58.335 9c25c800000000000000000000000000000000000010000e0000
14:02:59.205 9c25c800000000000000000000000001000000000011000f0000
14:03:00.166 9c25c80000000000000000000000000100000000001200100000
14:03:01.065 9c25c80000000000000000000000000100000000001300120000
14:03:01.965 9c25c80000000000000000000000000100000000001400130000
14:03:02.896 9c25c80000000000000000000000000100000000001500140000
14:03:03.795 9c25c80000000000000000000000000100000000001600150000
14:03:04.726 9c25c80000000000000000000000000100000000001700160000
14:03:05.625 9c25c80000000000000000000000000100000000001800170000
14:03:06.526 9c25c80000000000000000000000000100000000001800190000
14:03:07.426 9c25c8000a0000000000000000000001000000000019001a0000
14:03:08.355 9c25c8000a000000000000000000000100000000001a001b0000
14:03:09.256 9c25c8000a000000000000000000000100000000001b001c0000
14:03:10.215 9c25c8000a000000000000000000000100000000001c001e0000
14:03:11.175 9c25c8000a000000000000000000000100000000001d00200000
14:03:12.075 9c25c8000a000000000000000000000100000000001e00210000
14:03:13.066 9c25c8000a000000000000000000000100000000001f00220000
14:03:13.905 9c25c8000a000000000000000000000100000000002000230000
14:03:14.806 9c25c8000a000000000000000000000100000000002100240000
14:03:15.675 9c25c8000a000000000000000000000100000000002200250000
```

## Summary

- FTMS service (0x1826) present: **yes**
- FTMS characteristics: 2ad5 (Supported Inclination Range), 2ad4 (Supported Speed Range), 2ad9 (Fitness Machine Control Point), 2ad3 (Training Status), 2ada (Fitness Machine Status), 2ad7 (Supported Heart Rate Range), 2acc (Fitness Machine Feature), 2acd (Treadmill Data)
- Unknown / vendor services: 0000fee0-0000-1000-8000-00805f9b34fb, 5833ff01-9b8b-5191-6142-22a4536ef123, 0000fff0-0000-1000-8000-00805f9b34fb
- Notifying characteristics: 8; total packets: 133
- Data silent: **no, data flowed**
- Sample log: `tests/fixtures/sample-walk.log`

## Findings (interpreted, run 2026-11-30 14:02, walking at 1–2 km/h)

- Pad advertises as **URTM051**, UREVO, FW V90.08.15, SW V03.01.03, HW V002.
- Standard **FTMS works without any unlock**: Treadmill Data (0x2ACD) notifies ~1×/s.
- Treadmill Data flags are always `0x259c`: speed, total distance, incline + ramp angle, elevation gain,
  energy (total / per hour / per minute), heart rate, elapsed time — plus **flag bit 13 (reserved in FTMS)**
  followed by 3 extra bytes. Those bytes increase ~1.3/s at 2 km/h (1 → 143 over 113 s), and the
  Feature characteristic sets "Step Count Supported" → interpreted as a **uint24 step count (vendor extension)**.
- Live in practice: speed (whole/0.1 km/h steps), distance (moves in 10 m steps), total kcal, elapsed time, steps.
- Always zero in this 2-min capture: incline (but see update below), ramp angle, elevation gain, energy/hour, energy/min, heart rate (no HR sensor connected).
- Training Status: Pre-Workout (0x0E) → Manual Mode / Quick Start (0x0D) on belt start.
  Machine Status: 0x04 "Started or resumed by the user".
- Supported speed 1.0–6.0 km/h, step 0.1. Supported incline 0–14 %, step 1 %.
  Supported HR 40–240 bpm.
- Vendor services `fee0`, `fff0`, `5833ff01-…` each expose a notify + a write channel. **All three stayed silent**
  while only subscribed — they likely answer only to vendor commands, which this app never sends (read-only rule).
- Link stayed up the whole 120 s; no unlock or keep-alive needed.

### Update (live dashboard test, 14:18)
- **Incline is real**: the pad reported 3.0 % once incline was raised on the pad, so the incline field is live.
- Forced a Bluetooth drop mid-walk: the dashboard reconnected in ~10 s and the belt was unaffected.
