# Kamigami (Dash Robotics)

> **Status**: Spec Available (untested)
> **Protocol**: BLE GATT
> **Manufacturer**: Dash Robotics (retail line distributed by Mattel)
> **Manufacturer Status**: Shutdown

## Overview

Build-it-yourself origami-style hexapod robot sold from a 2015 Kickstarter and a 2017
Mattel retail line. Dash Robotics folded around 2019 and the apps were delisted, but the
robot was never cloud-dependent: it speaks a small opcode-and-payload BLE protocol with no
pairing or account. The facts come from the clean-room controller
[open-kamigami](https://github.com/rkj/open-kamigami) and a static sweep of the vendor app.
This project has not driven a robot.

Machine-readable spec: `device-specs/devices/kamigami.yaml`. Where this page and the spec
disagree, the spec wins.

## Initial Setup

| Property | Value |
|----------|-------|
| Setup required | No |
| Method | `ble_direct` |
| Advertised signal | Manufacturer data company ID `0xC002`; also control service UUID or a `kamigami` name |
| Passphrase protection | not_applicable (no network) |
| Confidence | medium (open controller, not tested here) |

Connect, confirm the control service `708a96f0-f200-4e2f-96f0-9bc43c3a31c8` is present,
and enable notifications on `708a96f2-f200-4e2f-96f0-9bc43c3a31c8`. Queue GATT operations,
rate-limit drive writes, and send stop-drive on release or focus loss.

## Pairing

| Property | Value |
|----------|-------|
| Pairing required | No |
| Security mode | `none` |
| Bonding | `none` |

No pairing, password or bond was observed in the app or the open controller.

## Commands

Write opcode-prefixed packets to `708a96f1-f200-4e2f-96f0-9bc43c3a31c8`; replies and events
arrive on `708a96f2-f200-4e2f-96f0-9bc43c3a31c8`. There is no header, length or checksum.

| Opcode | Command | Payload |
|--------|---------|---------|
| `0x00` | Power down | none |
| `0x01` | Eye colour | `00 R G B 00 00` |
| `0x02 00` | Direct drive | `left right 00 00` (signed, scaled by 63) |
| `0x02 01` | Stabilized drive | `left right yaw_lo yaw_hi` |
| `0x02 00 00 00 00 00` | Stop drive | — |
| `0x03` | Infrared | `id command` (attack `0x03`) |
| `0x20 40` / `0x20 41` | Request IMU / IMU2 config | — |
| `0x21` | Update frequency | `imu motor` |
| `0x40` | Configure IMU | `accel rotation filtered` |
| `0x41` | Configure IMU2 | 17-byte buffer |
| `0x44` | Update robot UUID/USN | UUID bytes |
| `0x0e` | Update command count | eight zero bytes |

## Factory reset

No reset procedure is recorded in the sources.

## Firmware update

The TI OAD service `f000ffc0-0451-4000-b000-000000000000` is present (robot MCU is a TI
CC25xx). No image or recovery route is known; leave it alone.
