# Samsung Galaxy Ring (SM-Q509, bounded second client)

> **Status**: Spec Available (untested here; identify-only)
> **Protocol**: BLE GATT, Samsung Accessory Protocol subset plus standard Heart Rate
> **Manufacturer**: Samsung Electronics
> **Manufacturer Status**: Active

## Scope and evidence boundary

This entry covers only the independently live-validated **SM-Q509 running
Q50XWWU2AZA4**: double-pinch events, their enable/disable exchange, one battery
report, and standard live heart-rate notifications. The machine-readable source
is `device-specs/devices/samsung-galaxy-ring.yaml`; no ring was driven by this
project.

The independent README lists SM-Q500, SM-Q508 and SM-Q509 as a compatible
family. Only SM-Q509 has retained model/firmware-specific live validation here.
Do not extend the commands to the other models, other firmware, or later rings
merely because the advertised name matches.

The expected top-level research summary was absent. Evidence is therefore the
pinned public RFC's live-validation sections, the MIT client implementation,
and its battery/session notes—not incomplete app-decompile strings. The pinned
source contained no upstream test tree; this repository's tests independently
transcribe the wire rules with synthetic values.

## Setup, bonding, and recovery

Official Samsung provisioning is a prerequisite. Keep the Galaxy Wearable/Ring
software and its OS Bluetooth bond installed and working. The validated path is
a **second GATT client alongside the official app**, not a replacement
onboarding flow.

1. Confirm the exact model and firmware in the official software.
2. Select the already bonded LE device whose name begins `Galaxy Ring (`. The
   suffix identifies a unit and is not a protocol constant.
3. Connect and discover GATT. Confirm the Data Service and characteristic
   properties below before any write.
4. Enable the Data notification CCCD. Optionally subscribe to standard Heart
   Rate Measurement. Do not reproduce the vendor's account/configuration burst.
5. Use only an explicit, finite gesture window; disable and disconnect when it
   ends.

**Factory reset / fresh onboarding:** not established. Reset opcodes in the
broader RFC are not an owner-verified reset procedure and are excluded. Do not
forget the bond or reset the ring just to reconnect a second client.

**Rebinding:** reconnecting works while the original provisioning and host bond
remain intact. Ownership transfer, pairing-mode entry, unpair, and moving to a
new phone are outside this entry.

## GATT endpoints: properties decide roles

| Purpose | Service / characteristic | Validated properties |
|---|---|---|
| SAP messages | `00001b1b-0000-1000-8000-00805f9b34fb` | Data Service |
| Ring to client | `797ae4e9-2e58-4fe8-b48d-b5c79599fb9b` | Read + Notify (`0x12`) |
| Client to ring | `63e30bad-4206-4596-839f-e47cbf7a4b5d` | Write Without Response (`0x04`) |
| Live heart rate | `0000180d-0000-1000-8000-00805f9b34fb` / `00002a37-0000-1000-8000-00805f9b34fb` | Notify |

Live validation corrected earlier reversed TX/RX labels. Within the Data
Service, select the unique Write-Without-Response characteristic and the unique
Read+Notify characteristic, then verify the UUIDs. Do not select by historical
labels, reuse capture handles, or accidentally choose the same characteristic
UUIDs on the sibling firmware service.

## SAP framing and channel 22 gestures

Every bounded SAP message begins with the channel octet twice, followed by a
one-byte header. Header bit 7 is variable/fixed format, bit 6 is response, and
bits 0–5 are the channel-scoped message ID. Missing or mismatched channel
octets are invalid. General variable-length TLV and fragmented transfer are out
of scope.

| Operation | Wire bytes / shape |
|---|---|
| Enable gestures | `16 16 00` |
| Disable gestures | `16 16 01` |
| Enable response | `16 16 40 00 <status>`; `01` is success |
| Disable response | `16 16 41 01 <status>`; `01` is success |
| Double-pinch event | `16 16 02 <counter> 00 00 00` |

Write commands to the Write-Without-Response endpoint after enabling Data
notifications. Require an event to be exactly seven bytes on doubled channel
22, with header `02` and three zero reserved bytes. Reject truncation, trailing
bytes, wrong channels, response/variable forms, and nonzero reserved bytes.

The event counter is the unsigned byte at offset 3. The RFC also describes a
big-endian 32-bit view over offsets 3–6. With zero reserved bytes that view is
the byte counter shifted left 24 bits, **not** the same number; do not mix the
two views when deduplicating. Wraparound and reconnect reset behavior are
unknown, so do not use either as a durable globally unique event ID. Incidental
handling can cause false-positive pinches.

A disable response not requested by this client is external power management.
End the current window and **do not immediately enable again**. Only a new,
intentional bounded window may enable detection later.

## Power policy is mandatory

Gesture detection keeps the IMU sampling and can materially increase drain.
The upstream live debug session combined gestures, active probing, and a second
BLE connection; its drain is not a normal-wear estimate, but it is not evidence
that always-on detection is free.

- Enable only for a genuine bounded trigger window, with an absolute deadline
  created before the enable write. Request low-power BLE where supported.
- The reviewed client uses an **eight-hour persisted cap** for forgotten,
  manual, or stuck sessions. Reconnects, repeated activations, and pinches do
  not extend that deadline; at expiry it disables gestures and stops.
- Its implementation renews the cap only when a genuine configured trigger is
  still active. Thus it is not an unconditional eight-hour limit on every
  trigger session. Do not turn that exception into indefinite enablement.
- At normal stop or deadline, send disable if this client enabled gestures and
  the link is usable, then disconnect even if that write cannot complete.
- This is not a find-ring mechanism. No entity, generic command, or unattended
  `locate` binding is declared; the spec is `identify_only` until a dedicated
  SAP/session handler exists.

## Battery and standard heart rate

The validated unit did not expose the standard Battery Service. Request its
proprietary report with `0b 0b 03` on the Data write endpoint. Accept report
header `02` or response-form `42` on doubled channel 11, followed by complete
parameter/value pairs:

| Parameter | Meaning |
|---|---|
| 5 | Ring battery, unsigned 0–100 percent (required) |
| 6 | Ring charging: 0 false, 1 true |
| 7 | Cradle battery percent; `ff` means absent |
| 8 | Cradle charging; `ff` means absent |

Reject odd/truncated pairs, duplicate parameters, missing/invalid ring battery,
and invalid booleans. Preserve unknown pairs without interpreting them. The
spec's synthetic example decodes to 57% ring battery, not charging, with both
cradle fields absent; it is not a captured measurement.

Standard Heart Rate Measurement needs no proprietary Channel 10 request. The
validated dialect used flags `06` (uint8 BPM, contact supported and detected)
and four trailing zero octets. The independent parser also implements the
standard uint16 BPM, Energy Expended, and RR-interval fields in little-endian
order. RR intervals are units of 1/1024 second. Reject truncation, reserved
flag bits, odd RR data, and nonzero unparsed padding. Synthetic vectors use
invented values only. These readings are consumer telemetry, not a diagnosis,
treatment input, or medical alarm.

## Explicit exclusions

No health-history sync, health-record layout, SpO2/HRV/temperature/sleep/stress
sync, raw recording, debug/shell/log access, find-device channel, factory-reset
command, or firmware-update implementation is claimed. The RFC discusses more
surfaces; their presence is not second-client validation.

## References

- [Official SM-Q509 support and manual downloads](https://www.samsung.com/hk_en/support/model/SM-Q509NZSATGY/)
- [Pinned RFC-SGR-001](https://github.com/TheVellichor/SamsungOpenRing/blob/567c973c99e287f287d4ee0fd1fbe8a58b200934/docs/RFC-SGR-001-Samsung-Galaxy-Ring-Protocol.md)
- [Pinned SamsungOpenRing implementation](https://github.com/TheVellichor/SamsungOpenRing/tree/567c973c99e287f287d4ee0fd1fbe8a58b200934)
- [Battery and session-policy notes](https://github.com/TheVellichor/SamsungOpenRing/blob/567c973c99e287f287d4ee0fd1fbe8a58b200934/docs/BATTERY.md)
- Independent checks: `scripts/test_samsung_galaxy_ring_spec.py`
