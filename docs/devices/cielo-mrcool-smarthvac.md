# Cielo Breez / MRCOOL SmartHVAC Controller

> **Status**: Spec Available (untested)
> **Protocol**: BLE, lines of text (from app code only)
> **Manufacturer**: Cielo WiGle, also sold by MRCOOL

## Overview

Small thermostats and infrared controllers for ductless air conditioners. Older
ones use only Wi-Fi and the Cielo cloud. Newer ones also have Bluetooth.

The spec gives the command texts that the app builds. The layout of the state
answer is not known, so a client can send settings but cannot show the state.

## Initial Setup

Newer models take Wi-Fi details over Bluetooth: `MAC:?`, `SCAN`, the network
name, then `PWD:<password>`. Older models make their own network at
`192.168.4.1` and use encrypted text on TCP port 9998.

## Bluetooth

| Models | Write | Answers |
|--------|-------|---------|
| Battery mini-stat | `ffe5` / `ffe9` | `ffe0` / `ffe4` |
| Newer Wi-Fi and Bluetooth models | `abf0` / `abf1` | `abf0` / `abf2` |

Names start with `Cielo_`, `SmartHVAC_` or `mrcool_`. The service numbers are
generic and do not identify the device.

Commands look like `TTM(SC1)` and end with CR LF. The spec lists them.

## How sure are we?

Everything here comes from reading one version of the app. Nothing was captured
or tried.

**Fairly sure.** The service numbers and the command texts.

**Maybe.**

- Which digit is which mode or fan speed in the action command. The spec does
  not offer that command, because a wrong digit could start heating.
- What the answers to the PIN mean.
- Which models have Bluetooth. The MSTAT names a module without it.

## References

- [node-smartcielo](https://github.com/nicholasrobinson/node-smartcielo), cloud only

See `device-specs/devices/cielo-mrcool-smarthvac.yaml` for the full spec.
