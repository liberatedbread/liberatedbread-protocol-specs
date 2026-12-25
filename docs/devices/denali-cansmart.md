# DENALI CANsmart / HEX ezCAN (USB)

> **Status**: Identify-only (not tested on hardware here)
> **Protocol**: USB HID, short request and reply packets
> **Manufacturer**: HEX Innovate / DENALI Electronics
> **Manufacturer Status**: Active

## Overview

These boxes wire lights, horns and heated gear into a motorcycle and switch four 12 V
circuits from the bike's own controls. CANsmart and ezCAN are the same platform and
speak the same protocol.

Over USB you can read the serial number, versions, voltages, temperature and the current
on each circuit, with no account.

**This page only covers reading.** The same link switches the power outputs, rewrites the
setup and replaces the firmware. A client should send only the
requests below. The spec also lists write commands to refuse.

Everything here comes from the vendor's macOS apps. No real exchange has been recorded.

Machine-readable spec: `device-specs/devices/denali-cansmart.yaml`.

## Connecting

Look for the USB HID device `1C40:044A`. It is not a serial port.

Each USB report holds `01`, the data length, the part number (from 1), the number of
parts, then the data. Fill the rest with zeros.

## Packets

| | First byte | Then |
|---|---|---|
| Request | `53` | total length, command, data, checksum |
| Reply | `4D` | total length, same command, data, checksum |

The length counts every byte. The checksum is all the earlier bytes XORed together. A
reply with command `FF` is an error.

| Read | Send |
|---|---|
| Serial | `53 04 04 53` |
| Versions | `53 04 14 43` |
| Versions newer | `53 04 15 42` |
| Stored info | `53 05 1A 1F 53` |
| Battery voltage | `53 05 12 00 44` |
| Temperature | `53 04 1E 49` |
| Average current | `53 05 A4 00 F2` |
| Peak current | `53 05 A6 00 F0` |
| Fuse state | `53 05 A5 00 F3` |
| Fuse limit | `53 05 A8 00 FE` |
| Can active | `53 04 0F 58` |

For circuits 1 to 3, change the fourth byte and work out the checksum again.

## Readings

- **Voltage:** the input number, then millivolts (32-bit). Inputs are 0 battery, 4 CAN
  connector, 7 horn, 8 ignition, 9 brake, 10 high beam, 11 left turn and 12 right turn.
- **Current:** the circuit number, then milliamps (32-bit).
- **Temperature:** hundredths of a degree Celsius (16-bit, signed).

All of these are low byte first. The serial number is high byte first.

## Not known

The USB report size, which version number is the main firmware, what the fuse states
mean, and whether first-generation units work the same way.

## References

- [HEX ezCAN software and manual](https://hexezcan.com/software/)
- [DENALI CANsmart software](https://denalielectronics.com/pages/cansmart-software)
