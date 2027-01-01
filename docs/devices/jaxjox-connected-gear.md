# JAXJOX Connected Strength Gear

> **Status**: Spec Available (untested)
> **Protocol**: BLE GATT
> **Manufacturer**: JAXJOX (DumbbellConnect hardware OEM Chileaf)
> **Manufacturer Status**: Shutdown

## Overview

JAXJOX made BLE-connected strength devices: the DumbbellConnect adjustable dumbbell pair,
KettlebellConnect and KettlebellConnect 2.0, a FoamRollerConnect, a push-up device and a
scale. The app is account/subscription-centric and delisted, and the backend is presumed
dead; the hardware still works without the app. Facts come from the app's static analysis
and a community replacement with hardware-verified DumbbellConnect exchanges. This project
has not used a unit.

Machine-readable spec: `device-specs/devices/jaxjox-connected-gear.yaml`. Where this page
and the spec disagree, the spec wins.

## Initial Setup

| Property | Value |
|----------|-------|
| Setup required | No |
| Method | `ble_direct` |
| Advertised name prefixes | `DB200`, `KB200`, `KB42`, `PB220`, `FR100`, `JJ Scale`, `JJ HRM`, `CL8xx` |
| Passphrase protection | not_applicable (no network) |
| Confidence | medium (community protocol document, hardware-verified dumbbell) |

Connect without bonding and enable notifications on
`aae28f01-71b5-42a1-8c3c-f9cf6ac969d0`; write commands to
`aae28f02-71b5-42a1-8c3c-f9cf6ac969d0`. Names ending in `U` are DFU mode.

## Pairing

| Property | Value |
|----------|-------|
| Pairing required | No |
| Security mode | `none` |
| Bonding | `none` |

The dumbbell rejects OS-level bonding (`AUTH_REJECTED`) by design; GATT works without it.

## Framing

`FF <length> <opcode> <payload> <checksum>`. Length is the total frame length (payload + 4).
Checksum is `((-sum of every byte before it) XOR 0x3A) & 0xFF`. Multi-byte payload fields are
big-endian.

## Commands (DumbbellConnect)

| Opcode | Command | Payload |
|--------|---------|---------|
| `0x08` | Sync timestamp | 4-byte BE epoch millis |
| `0xC0` | Set user account | length-prefixed ASCII username |
| `0xD1` | Query status | empty |
| `0xD6` | Set weight | 1-byte step index 0-7 (8-50 lbs) |
| `0x27` | **Never send** | knocks the dumbbell offline for a while |

Replies and the ~1 Hz `0xD2` state broadcast arrive on the notify characteristic.

## Safety

Set-weight moves physical weight plates. Keep hands clear. Never send opcode `0x27`
(`FF 04 27 EC`); the device disconnects and refuses reconnection until it self-recovers.
