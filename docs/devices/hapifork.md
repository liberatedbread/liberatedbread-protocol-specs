# HAPIfork (Hapilabs)

> **Status**: Spec Available (untested)
> **Protocol**: BLE GATT
> **Manufacturer**: Hapilabs
> **Manufacturer Status**: Shutdown

## Overview

Bluetooth fork that times bites ("fork servings") and vibrates or lights an LED when the
wearer eats too fast. Hapilabs vanished after about 2015 and the app was removed from Google
Play. The fork's core haptic feedback is autonomous — it works with no phone at all — and
BLE only syncs statistics and changes settings over a plain Nordic UART link. Facts come
from a community app source; this project has not tried them on a fork.

Machine-readable spec: `device-specs/devices/hapifork.yaml`. Where this page and the spec
disagree, the spec wins.

## Initial Setup

| Property | Value |
|----------|-------|
| Setup required | No |
| Method | `ble_direct` |
| Advertised name | Contains `hapifork` (any case) |
| Passphrase protection | not_applicable (no network) |
| Confidence | low (community app facts) |

## Pairing

| Property | Value |
|----------|-------|
| Pairing required | No (observed); unknown on retail units |
| Security mode | `none` |

## Framing

Outbound: `55 <cmd> <len> <data> <checksum>`; replies: `aa <cmd> <len> <data> <checksum>`.
`len` is the number of data bytes plus one; the checksum is the low byte of the sum of every
byte before it; multi-byte values are little-endian. A plain read is
`55 <cmd> 01 <checksum>`.

## Commands

Read-only commands are offered in the spec (meal log, device info, clock, settings and
sensors). Set command IDs are recorded in `protocol_details.command_table`, but their
payload layouts were not recovered, so they are not executable. Erasing the meal log
(`0x1d`) is advanced and destructive.
