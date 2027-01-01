# Beast Sensor (Beast Technologies)

> **Status**: Spec Available (untested)
> **Protocol**: BLE GATT
> **Manufacturer**: Beast Technologies
> **Manufacturer Status**: Shutdown

## Overview

Small magnetic IMU pod that clips to a barbell or wrist and streams motion data over BLE for
velocity-based training. Beast Technologies' cloud and app are gone, but the sensor streams
locally with no cloud dependency. Facts come from the app's GATT literals and a community
tracker for the Agile VBT sensor, which shares the UUID family; nobody reports running that
tracker on a Beast-branded unit. This project has not used a unit.

Machine-readable spec: `device-specs/devices/beast-sensor.yaml`. Where this page and the
spec disagree, the spec wins.

## Initial Setup

| Property | Value |
|----------|-------|
| Setup required | No |
| Method | `ble_direct` |
| Advertised name | Unverified; select by hand and confirm the custom services |
| Passphrase protection | not_applicable (no network) |
| Confidence | low (static GATT sweep + shared-family tracker) |

Connect and confirm service A `bea5760d-503d-4920-b000-101e7306b000` and service B
`bea5760d-503d-4920-b001-101e7306b000`, then enable notifications on
`bea5760d-503d-4920-b000-101e7306b003`.

## Pairing

| Property | Value |
|----------|-------|
| Pairing required | Unknown |
| Security mode | Unknown |

The Agile VBT sensor connects without a pairing step; Beast-branded units are untested.

## IMU stream

16-byte frames at about 47.6 packets per second, eight little-endian 16-bit values:

| Offset | Field | Type |
|--------|-------|------|
| 0 | sequence | `uint16` |
| 2 | quaternion x | `int16` |
| 4 | quaternion y | `int16` |
| 6 | quaternion w | `int16` |
| 8 | quaternion z | `int16` |
| 10 | accel X | `int16`, milli-g |
| 12 | accel Y | `int16`, milli-g |
| 14 | accel Z | `int16`, milli-g |

The quaternion is world-to-body x, y, w, z; the client normalizes it and conjugates to
body-to-world x, y, z, w. Other characteristic roles are not recovered.
