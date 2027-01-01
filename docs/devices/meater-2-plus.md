# MEATER 2 Plus / MEATER Pro probe

> **Status**: Spec available, untested
> **Protocol**: BLE GATT
> **Manufacturer**: Apption Labs (active)

## Overview

The newer MEATER probes, with five inner sensors and one for the air. A local client can read them all and the battery without an account.

For the older probes see [MEATER / MEATER+](meater-probe.md).

The machine-readable spec is [`meater-2-plus.yaml`](https://github.com/liberatedbread/liberatedbread-protocol-specs/blob/main/device-specs/devices/meater-2-plus.yaml).

## Initial setup and pairing

| Property | Value |
|---|---|
| Setup required | No |
| Found by | Service `c9e2746c-59f1-4e54-a0dd-e1e54555cf8b` (sources disagree) |
| Pairing | None |
| Connections | One. Close the app first |

If the probe refuses to connect after a drop, put it back on its charger for a moment.

**Factory reset**: not known.

## Protocol summary

| Characteristic | Use |
|---|---|
| `7edda774-045e-4bbf-909b-45d1991a2876` | 12 bytes: six signed 16-bit numbers, low byte first, divided by 32, in °C |
| `2adb4877-68d8-4884-bd3c-d83853bf27b8` | 5 bytes. The first is the charge in percent, capped at 100 |

The first number is the tip and the last is the air outside the food.

Read the temperature every 8 seconds. That also keeps the link up.

A value of 6 or 8 bytes means an older probe with a different layout.

## How sure are we?

**Fairly well supported**: tip, air and battery. One integration reads them on owners' probes.

**Maybe**:

- Which service the probe advertises. The integration and the vendor app say opposite things. The page follows the integration.
- The four sensors between tip and air.
- The last four battery bytes are not decoded.

## References

- [homeassistant-meater](https://github.com/Emkraan/homeassistant-meater)
