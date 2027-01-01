# Lumo Lift (Lumo Bodytech)

> **Status**: Spec Available (untested)
> **Protocol**: BLE GATT
> **Manufacturer**: Lumo Bodytech
> **Manufacturer Status**: Shutdown

## Overview

Posture trainer and activity clip worn under the shirt; it vibrates when the wearer slouches.
Lumo Bodytech's consumer business was wound down in 2018 and the apps are unsupported.
Coaching runs on-device (a double press toggles it), so posture feedback works with no phone
at all; BLE is only for stats sync and configuration. Facts come from the app's static
analysis and two community clients; this project has not used a unit.

Machine-readable spec: `device-specs/devices/lumo-lift.yaml`. Where this page and the spec
disagree, the spec wins.

## Initial Setup

| Property | Value |
|----------|-------|
| Setup required | No |
| Method | `ble_direct` |
| Advertised signal | Local name `LUMO:` or service `af120101-31d4-48e8-a1f8-5c09c020ae42` |
| Passphrase protection | not_applicable (no network) |
| Confidence | medium (community protocol draft) |

## Pairing

| Property | Value |
|----------|-------|
| Pairing required | No (observed) |
| Security mode | `none` |
| Bonding | `none` |

## Protocol

Proprietary UUIDs follow `af12NNNN-31d4-48e8-a1f8-5c09c020ae42`: primary service `0101`
(activity `1001`, options `1002`), bulk transfer `0002` (`0201`-`0204`), and radar `0003`
(`0301`). Later variants use `0012`/`0013` with radar `0311`.

Application packets: `5a 4f | type u16be | length u16be | payload | crc16 u16be`, CRC-16
poly `0x1021` init `0xffff` over header and payload. JSON commands are type `0x8000`, a
UTF-8 null-terminated string with a leading space (`{"CMD":"CHTOG:1"}`). They travel through
the chunked bulk-transfer transport with 12-byte little-endian control records; see
`protocol_details.transport` in the spec.

JSON commands include `CHTOG` (query/0/1 — coaching vibration, hardware-verified and
persistent), `ALERTLEN`, `AL_LEN`, `BUZZ`, `BUZZSTR`, `GET_LIVE` and `STARTUP_RSP`.
Because the transport is stateful and chunked, these are documented in the spec rather than
offered as generic commands.
