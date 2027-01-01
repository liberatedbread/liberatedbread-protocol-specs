# Pure Electric scooter (current ZYD app)

> **Status**: Research (untested — no hardware run by this project)
> **Protocol**: BLE
> **Manufacturer**: Pure Electric Limited
> **Manufacturer Status**: Active

## Overview

Pure Electric's current scooters talk to the "Pure Electric" app
(`com.zydtech.Pure`) over BLE through a generic ZYD controller stack. The
machine-readable spec is
[`pure-electric-scooter.yaml`](https://github.com/…/device-specs/devices/pure-electric-scooter.yaml).
Gen 1 / Gen 2 scooters use a different, older app and protocol that this spec
does **not** cover.

## Protocol summary

- **Identity**: advertised name begins `ZYD_`, paired with the two service
  UUIDs (`require_name_and_service`).
- **Two channels**: a data service `0000f1f0` (`f1f1` TX / `f1f2` RX) and a
  command service `0000f2f0` (`f2f1` TX / `f2f2` RX). Plus Device Information
  (`180A`).
- **Framing (partial)**: header constants — monitor `0x55` (overridable),
  transfer `0xA5`, ESC `0x01` — with 16-byte info and 80-byte full frames and a
  200-byte MTU target. The telemetry field **names** are known (power, battery,
  speed, voltage, current, ESC/motor temperature, mileage, faults) but their
  byte offsets, scaling and checksum coverage were not recovered.

## How sure are we?

- **Reported**: the `ZYD_` name, the two service/characteristic pairs, and the
  framing header constants, from the ZYD BLE library in the current app.
- **Fuzzy / unknown**: every telemetry offset and scaling; all command-channel
  opcodes (lock/PIN, speed/assist, headlight, parameters); the firmware-update
  mechanism; and the exact current model names. No control is specified — a
  PIN-based lock exists but its default and operation were not recovered.

## References

- Pure Electric official app / connection guide
