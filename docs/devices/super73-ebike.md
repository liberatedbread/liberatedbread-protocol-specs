# Super73 connected e-bike (Comodule platform)

> **Status**: Research (identify-only, untested)
> **Protocol**: BLE (Comodule white-label platform)
> **Manufacturer**: Super73 (hardware); Comodule (connected platform)
> **Manufacturer Status**: Active

## Overview

Super73's connected bikes use Comodule's white-label platform (the app is
`com.comodule.super`). Only the firmware-update and device-information surfaces
were recovered statically; the Comodule control/telemetry service UUIDs are
obfuscated in the app. This spec therefore identifies the platform and documents
what is known, but does not specify control. The machine-readable spec is
[`super73-ebike.yaml`](https://github.com/…/device-specs/devices/super73-ebike.yaml).

A separate `com.super73` app (an unrelated uni-app clone, "S73 A-Series") is
**not** this device and is excluded.

## Protocol summary

- **Firmware**: standard Nordic Secure DFU (signed by the Nordic stack), with
  buttonless-DFU characteristics. Images come from the Comodule cloud.
- **Cloud**: `api.comodule.com` / `analytics.comodule.com`. The Connect module's
  cellular side reports tracking independently of the phone.
- **Identity**: no dependable scan signal was recovered — the control service is
  obfuscated and the visible vendor UUIDs are the stack-wide Nordic DFU family.

## How sure are we?

- **Reported**: the Nordic Secure DFU UUIDs, Device Information, and the cloud
  endpoints, from the app.
- **Fuzzy / unknown**: the Comodule control/telemetry service UUIDs, a reliable
  scan matcher, class/ride-mode switching and lock/alarm on the wire, and
  whether the bike works with no account. On a US-market e-bike, class/mode
  switching is safety-relevant and would be advanced.

## References

- Comodule SDK (Android)
