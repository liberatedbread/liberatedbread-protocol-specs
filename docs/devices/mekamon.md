# MekaMon (Reach Robotics)

> **Status**: Spec Available (untested)
> **Protocol**: BLE GATT
> **Manufacturer**: Reach Robotics
> **Manufacturer Status**: Shutdown

## Overview

Four-legged app-controlled battle robot (Berserker V1 2016, V2 2017) from Reach Robotics,
which shut down in September 2019 and pulled the apps. The robot is not cloud-dependent: it
speaks a vendor protocol the app calls "Hermes" over the Nordic UART service, with no
pairing, password or encryption found in the app's protocol code. Facts come from two
independent community projects; one reports partial tests on a real robot (firmware 1.10
and 2.13). This project has not driven a robot.

Machine-readable spec: `device-specs/devices/mekamon.yaml`. Where this page and the spec
disagree, the spec wins.

## Initial Setup

| Property | Value |
|----------|-------|
| Setup required | No |
| Method | `ble_direct` |
| Advertised name | Contains `MEKA_` (case-insensitive) |
| Passphrase protection | not_applicable (no network) |
| Confidence | medium (community protocol documents) |

Connect and subscribe to `6e400003-b5a3-f393-e0a9-e50e24dcca9e`, write
`ConnectionEstablished` (`[16]`) every 0.5 s until reply 145 arrives, query firmware
version (`11`), then enter the Play state with `[7, 1, 0]` before moving.

## Pairing

| Property | Value |
|----------|-------|
| Pairing required | No |
| Security mode | `none` |
| Bonding | `none` |

## Framing

`frame = COBS(payload) + checksum + 0x00`, where `checksum = (sum of COBS bytes) % 255 + 1`.
Payload is the message ID and arguments; multi-byte fields are big-endian except infrared
intervals (little-endian). Write to `6e400002-…` without response; replies are a byte stream
on `6e400003-…`.

## Commands

See `protocol_details.message_ids` in the spec for the full command/reply ID table.
Highlights: `GameState` (7), `Transform` (6, walking mode 3), `KinematicStance` (8),
`SetLegJointAngles` (58), `HeadColourSet` (46), `PlayAnimation` (220), battery stream (10),
odometry (227), infrared (250-252), firmware version (11), serial numbers (34-37).

Firmware differs: 1.10 rejects head-light and joint-angle commands and uses the older
Transform form without a mode byte; 2.13-2.18 reject some IDs (see the spec's
`protocol_details.firmware.rejected_by_firmware`).

## Firmware update: never send

IDs 18-30, 32 and 33 rewrite the robot's firmware and are documented only so they can be
recognised. Also never send 210, 211, 239 or 240. No firmware image is known.
