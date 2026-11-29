# EcoFlow Power Stations (BLE)

> **Status**: Research (every wire fact is reported by open clients; nothing driven by this project)
> **Protocol**: BLE (vendor GATT service, ECDH + AES-128-CBC session)
> **Manufacturer**: EcoFlow Inc.
> **Manufacturer Status**: Active. The vendor app needs an account login before it will use Bluetooth.

## Overview

EcoFlow's RIVER, DELTA and DELTA Pro power stations answer a phone directly
over BLE. The vendor app still insists on a server login before it will use
Bluetooth. That login only matters once. A unit is bound to an EcoFlow
account, and the BLE session proves that binding with an MD5 of the account's
numeric user ID followed by the unit's serial. With the user ID held, every
step on this page runs without a network.

This page covers only the phone-direct path. Wi-Fi, MQTT and the vendor cloud
are out of scope.

The machine-readable spec is `device-specs/devices/ecoflow-ble.yaml`. Its
`integration` is `identify_only`. Each command only means something inside a
live, per-connection encrypted session, so a generic renderer cannot drive
one. A consumer needs a dedicated handler for the handshake, the key table
and the per-frame AES. The commands in the spec are written as inner packets
**before** session encryption.

!!! warning "Mains power"
    These units drive real AC inverter outputs. Switching AC off over BLE cuts
    whatever is plugged in. Switching it on energises sockets someone may be
    handling. The AC and power-off commands are marked `advanced` in the spec.
    Watch the unit when you use them, and treat the front panel as the
    authority. This is an unofficial client of an undocumented protocol and is
    not affiliated with EcoFlow.

## Hardware

| Property | Value |
|----------|-------|
| Model families | RIVER 2, RIVER 3, DELTA 2, DELTA 3, DELTA Pro, DELTA Pro 3, DELTA Pro Ultra |
| Radio | BLE GATT |
| Advertised name | `EF-` followed by part of the serial, e.g. `EF-R33…` for a DELTA 2 |
| Manufacturer data | Company ID `0xB5B5` (46517); serial and capability flags inside |
| Category / hierarchy | `energy`, type `portable-power-station` |
| Aliases | RIVER 2 / 2 Max / 2 Pro, RIVER 3 / 3 Plus, DELTA 2 / 2 Max, DELTA 3 / 3 Plus / 3 Max / 3 Ultra, DELTA Pro, DELTA Pro 3, DELTA Pro Ultra |
| Companion apps | EcoFlow (vendor, cross-platform); ha-ef-ble (unofficial Home Assistant integration) |

First-generation RIVER and DELTA units, whose serials have two-letter
prefixes such as `R7`, `D5` or `DA`, use an older protocol that nobody has
documented for BLE. They are not covered.

### Identifying a model

Manufacturer data after the company ID:

| Offset | Length | Meaning |
|--------|--------|---------|
| 0 | 1 | Version, `0x13` |
| 1 | 16 | Serial, ASCII (strip NULs) |
| 17 | 1 | Status. One client reads bit 7 as "active" and another reads the byte as battery %. Both may be right; that is unconfirmed. |
| 18 | 1 | Product type |
| 19 | 3 | Not interpreted |
| 22 | 1 | Capability flags: bit 0 encrypted, bit 1 supports verification, bit 2 verified, bits 3-5 encryption type (7, 1 or 0) |

The serial's first four characters name the model and its payload
generation. A sample:

| Serial prefix | Model | Payloads |
|---------------|-------|----------|
| R601, R603 | RIVER 2 | V2 binary |
| R331, R335 | DELTA 2 | V2 binary |
| D361, D365 | DELTA 3 1500 | V2 binary |
| DCA, DCF, DCJ, R511 | DELTA Pro (auth address `0x32`) | V2 binary |
| R651, R653 | RIVER 3 | V3 protobuf |
| P231 | DELTA 3 | V3 protobuf |
| MR51, MR54 | DELTA Pro 3 | V3 protobuf |
| Y711 | DELTA Pro Ultra (own messages) | V3 protobuf |

`protocol_details.serial_prefixes` in the spec holds the full list. Do not
write to a unit whose prefix is not on it.

## Initial Setup

| Property | Value |
|----------|-------|
| Setup required | No new provisioning for BLE. The unit must already be bound to an EcoFlow account. |
| Method | `ble_direct`: connect, subscribe to notify, run the session, authenticate |
| Credential | The owner's own EcoFlow account user ID, looked up once |
| Passphrase protection | not_applicable |
| Confidence | medium (several public clients agree; no hardware run here) |

The user ID is the only credential, and the spec records it as
`credential:user_id`. With it held, the auth token is computed locally from
the user ID and the unit's serial. Binding a new unit to an account is done
in the vendor app and is not described here.

**Factory reset**: unknown. The sources do not say what clears the account
binding, or whether a reset unit can be re-bound without the vendor service.

**Rebinding**: a unit bound to another account answers authentication with
result code 3, "bound to a different account". Moving it means re-binding in
the vendor app.

## Pairing

| Property | Value |
|----------|-------|
| Pairing required | Yes, at the application layer |
| Security mode | `app_layer` (ECDH session plus account token) |
| Bonding | `none` |
| PIN source | not applicable; the token is derived from user ID + serial |
| One central at a time | Unknown |
| One bond at a time | Not applicable (no OS bond) |
| Confidence | medium |

**Entering pairing mode**: none. The unit accepts a session whenever it is
advertising.

**Unpairing**: no OS bond exists to drop. The account binding is managed in
the vendor app.

**Recovery**: close the vendor app before connecting another client. What
happens to an existing session when a second central connects is not
recorded.

## Protocol Summary

### BLE Services

| UUID | Name | Description |
|------|------|-------------|
| `00000001-0000-1000-8000-00805f9b34fb` | EcoFlow service | Used by every reviewed client |
| `00000002-0000-1000-8000-00805f9b34fb` | Write | Outer frames from the client |
| `00000003-0000-1000-8000-00805f9b34fb` | Notify | Outer frames from the unit; frames may split or join across notifications |
| `6e400001-b5a3-f393-e0a9-e50e24dcca9e` | Nordic UART (fallback) | One client falls back to it (write `6e400002-…`, notify `6e400003-…`); which units need it is a hypothesis |

### Outer frame

```
5A 5A | type<<4 | 01 | length u16 LE (body + 2) | body | CRC-16/ARC u16 LE
```

Type 0 carries handshake messages in the clear. Type 1 carries an AES-128-CBC
encrypted inner packet. The CRC covers every byte before it. When reassembling,
find `5A 5A`, wait for `6 + length` bytes and check the CRC. On a bad CRC,
skip two bytes and rescan.

### Inner packet

| Offset | Length | Description |
|--------|--------|-------------|
| 0 | 1 | `AA` |
| 1 | 1 | Version: `0x02` (V2), `0x03` (V3 session and auth), `0x13` (V3 protobuf) |
| 2 | 2 | Payload length, u16 LE |
| 4 | 1 | CRC-8/SMBUS of bytes 0-3 |
| 5 | 1 | Product byte; clients send `0x0D` |
| 6 | 4 | Sequence; clients send zeros |
| 10 | 2 | Zero |
| 12 | 1 | Source address |
| 13 | 1 | Destination address |
| 14 | 2 | `01 01` (versions 3 and 0x13 only; V2 omits these) |
| next | 1 | Command set |
| next | 1 | Command id |
| next | n | Payload |
| end | 2 | CRC-16/ARC u16 LE over every earlier byte |

When the version has bit `0x10` set and sequence byte 0 is non-zero, the unit
XORs every payload byte with sequence byte 0. Undo that before parsing.

Addresses: `0x02` power distribution, `0x03` battery management, `0x04`
inverter, `0x05` MPPT/DC board, `0x20`/`0x21` the client, `0x35` the auth
endpoint (`0x32` on DELTA Pro).

### Session (encryption type 7)

1. Generate an ephemeral **secp160r1** key pair. Send type-0 body
   `01 00 || X || Y`, each coordinate 20 bytes big-endian.
2. The unit replies `01 | status | curve code | its public key`.
3. The shared secret is the 20-byte X coordinate. **IV = MD5(shared secret)**,
   and the temporary key is its first 16 bytes.
4. Send type-0 body `02`. The reply is `02` followed by AES-128-CBC
   (temporary key, IV, PKCS#7) of a 16-byte random `srand` and a 2-byte `seed`.
5. **Session key = MD5(key_table[seed[0] × 16 + ((seed[1] − 1) mod 256) × 256 … +16] || srand)**.
6. From then on, every inner packet is PKCS#7 padded, encrypted with
   AES-128-CBC under the session key and the same IV, restarting from the IV
   for every frame, and sent in a type-1 outer frame.

The key table is a fixed 65,280-byte vendor constant: 255 rows of 256 bytes,
the same for every unit. It is a vendor asset, so this project does not
reproduce it. An implementer has to source it. The spec's test vectors use one
invented 16-byte entry in its place.

The advertisement can also announce two simpler modes. In type 1 the key is
MD5(serial) and the IV is MD5(reversed serial); each inner packet keeps its
first 5 bytes in the clear and zero-pads the rest. Type 0 is plaintext.

### Authentication

1. `auth_status_request`: set `0x35`, id `0x89`, empty payload, to `0x35`.
2. `authenticate`: set `0x35`, id `0x86`. The payload is the 32 ASCII
   characters of the **uppercase** hex MD5 of `user_id + serial`.
3. The reply's one-byte result: 0 success, 1 token needs refreshing, 2 internal
   error, 3 bound to another account, 4 not bound, 5 rejected, 6 wrong key,
   7 too many devices.

After authenticating, a unit may ask for the time (set `0x01`, id `0x52`).
Status reports may wait until it gets an answer. The spec's
`protocol_details.session` section gives the three-packet reply.

### Status

**V3 (protobuf)**: reports arrive from `0x02` with set `0xFE`, id `0x15`. Field
numbers agree across the RIVER 3, DELTA 3 and DELTA Pro 3:

| Field | Number | Type |
|-------|--------|------|
| Battery % | 262 | float |
| Input power total (W) | 3 | float |
| Output power total (W) | 4 | float |
| AC input power (W) | 54 | float |
| AC output power (W, negative while delivering) | 368 | float |
| Solar input power (W) | 361 | float |
| AC output state | 367 | uint32 |
| 12 V output state | 33 | uint32 |
| USB-A1 / USB-C1 state | 13 / 15 | uint32 |
| Max charge / min discharge SOC (%) | 270 / 271 | uint32 |

A port is on when `(state & 3)` is 2 or 3.

**V2 (fixed offsets, little-endian)**: the power heartbeat (`0x02`, set `0x20`,
id `0x02`) has battery % at byte 14, output W at 15 (u16), input W at 17
(u16), USB state at 24 and 12 V state at 33. The DELTA 2 also has AC input at
112, AC output at 114 and AC state at 120. The charge limits sit in the EMS
heartbeat from `0x03`: max at byte 12, min at byte 43.

### Commands

All commands are inner packets sent inside the session.

| Command | V2 route (dst, set, id) and payload | V3 settings field (dst `0x02`, set `0xFE`, id `0x11`, version `0x13`) |
|---------|-------------------------------------|------------------------------|
| AC output on/off **(advanced)** | `0x05, 0x20, 0x42`, `[en, FF×6]` | 76 (bool) |
| 12 V output on/off | `0x05, 0x20, 0x51`, `[en]` | 18 (bool) |
| USB output on/off | `0x02, 0x20, 0x22`, `[en]` | 19 (bool) |
| Max charge SOC | `0x03, 0x20, 0x31`, `[percent]` | 33 (uint32) |
| Min discharge SOC | `0x03, 0x20, 0x33`, `[percent]` | 34 (uint32) |
| Power off **(advanced)** | not listed | 3 (bool) |

Each V3 write is a single protobuf field. For example, AC on is `e0 04 01`.
The DELTA Pro 3 switches its two AC banks with fields 15 and 16. A worked
end-to-end example, covering ECDH, key info, the session key, the auth frame,
an encrypted AC-on frame and decoded V3 and V2 status, is in
`protocol_details.test_vectors`. All of its keys and identifiers are invented.
`scripts/test_ecoflow_ble_spec.py` rebuilds it from the stated rules.

### Firmware update

Unknown. The spec records a `firmware_update` feature with every mechanism
field marked unknown.

## Tools Used

- Source review only: no hardware, capture, vendor app or account was used.

## References

- [rabits/ha-ef-ble](https://github.com/rabits/ha-ef-ble): Apache-2.0 Home Assistant integration, the primary source
- [rabits/ef-ble-reverse](https://github.com/rabits/ef-ble-reverse): Apache-2.0, archived; first published the handshake
- [lollokara/ESP32-Ecoflow-BLE](https://github.com/lollokara/ESP32-Ecoflow-BLE): GPL-3.0 ESP32 port; only its code was relied on (its protocol notes contradict it)
- [anton-ptashnik/ecoflow-api-py](https://github.com/anton-ptashnik/ecoflow-api-py): MIT, archived; observation-based plaintext DELTA 2 client whose frames independently check the CRCs
- [EcoFlow downloads](https://us.ecoflow.com/pages/download): vendor user manuals

## Contributors

- Initial research from public source review
