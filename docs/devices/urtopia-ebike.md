# Urtopia smart e-bike

> **Status**: Research (untested — no hardware run by this project)
> **Protocol**: BLE (cloud-assisted binding)
> **Manufacturer**: New Urtopia, Ltd
> **Manufacturer Status**: Active

## Overview

Urtopia's connected e-bikes (Carbon 1/1S/1P, Chord, Chord X, Fusion GT, Carbon
Fold 1) pair phone-direct over BLE, but initial binding is cloud-assisted. The
app carries several protocol paths selected by generation. The machine-readable
spec is
[`urtopia-ebike.yaml`](https://github.com/…/device-specs/devices/urtopia-ebike.yaml).

## Protocol summary

- **Identity (M2/M3)**: advertised name `URTOPIA-M2-` / `URTOPIA-M3-` and the
  vendor service `14d30000-d6f4-4ac2-b071-f6f4fcdc8f27`. A separate "TK" path
  uses the Nordic UART Service (a post-connect route, not a scan identity).
- **Dynamic characteristics**: the M2 path selects read/write/notify
  characteristics by their GATT properties at runtime, so the concrete UUIDs
  must be captured per generation.
- **Frame envelopes**: M2/M3 — `0x4B | cmd | len(u16 LE) | payload | crc8`
  (a "maxim" CRC-8 whose exact parameters are unconfirmed). TK —
  `0xAA | cmd | len(u32 LE) | payload | crc16 | 0xEE` with CRC-16/MODBUS.
- **Binding**: cloud-assisted — a device id is posted to `api.newurtopia.com`
  for a bind code, then a local hash proof.

## How sure are we?

- **Reported**: advertised names, the M2/M3 service, the two frame envelopes and
  the TK CRC-16/MODBUS, from the app's plain JavaScript bundle.
- **Fuzzy / unknown**: the concrete characteristic UUIDs per generation, all
  telemetry offsets and control opcodes (motor/assist, lock, geofence,
  anti-theft, firmware), the M2/M3 CRC-8 parameters, and whether an already-bound
  bike works offline after the cloud is gone. No control is specified.

## References

- Urtopia app download page
