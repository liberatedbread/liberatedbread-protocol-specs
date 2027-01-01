# Polaroid Zip

> **Status**: Spec Available (untested)
> **Protocol**: Bluetooth Classic (SPP control, OBEX Object Push)
> **Manufacturer**: Polaroid (made by Zink)
> **Manufacturer Status**: Abandoned

## Overview

A pocket printer for 2 x 3 inch ZINK paper, model POLMP01. Its app is gone from Google Play.
The printer has two Bluetooth services: one for short commands, and one that takes the picture
as an ordinary Bluetooth file push.

Machine-readable spec: `device-specs/devices/polaroid-zip.yaml`. Where this page and the
spec disagree, the spec wins.

## Initial Setup

| Property | Value |
|----------|-------|
| Setup required | Pairing only |
| Name | Probably `Pomini(XX:XX)`. Polaroid units may differ |
| Confidence | low |

Turn the printer on and pair from the phone's Bluetooth settings, or touch an NFC phone to it.
Then try sharing a JPEG to it over Bluetooth. Nobody here has confirmed that this prints.

**Factory reset**: unknown.

## Pairing

The manual has the user pair first. An iPhone app cannot reach these services.

## Protocol Summary

Each command is `1b 2a 43 41 00 00`, a two-byte number with the high byte first, and its data.
There is no length and no checksum.

| Number | Use | Data |
|--------|-----|------|
| `0000` | Announce a picture | size (3 bytes), copies, post mode, page 1, page 2, print mode, ratio |
| `0001` | Cancel | none |
| `0100` | Ask for details | none |
| `0101` | Change settings | auto exposure, auto power-off, print mode |
| `0200` | Start an action | data type |
| `0600` | Ask for state | none |

Numbers `0300`, `0301` and `0500` belong to firmware updates. They are described in the spec
and not offered as commands.

## How sure are we?

**Supported by one source**: the command numbers and field order, from an earlier reading of the
old app. That app is no longer on hand, so they could not be checked again.

**Maybe**:

- A plain file push may be enough to print. The order of the two services is not known.
- The Bluetooth name comes from a screen in the manual.
- The reply layouts and most field values are not known. Do not show a battery level from them.

## References

- [POLMP01 manual](https://fccid.io/2ADOC-POLMP01/User-Manual/User-Manual-3393440)
