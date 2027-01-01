# iFit / FitPro 1 cardio equipment

> **Status**: Research (untested — no hardware run by this project)
> **Protocol**: BLE (FitPro 1)
> **Manufacturer**: iFIT (ICON Health & Fitness)
> **Manufacturer Status**: Active

## Overview

A family of ICON cardio machines — NordicTrack, ProForm, FreeMotion treadmills,
bikes, ellipticals and rowers — that speak the "FitPro" BLE protocol to the iFit
app. The machine-readable spec is
[`ifit-fitpro.yaml`](https://github.com/…/device-specs/devices/ifit-fitpro.yaml).
This covers FitPro "version 1"; a newer/secured variant is out of scope.

## Protocol summary

- **Service** `00001533-1412-efde-1523-785feabcd123`: write `…1534`, notify
  `…1535`.
- **Identity**: the advertised name begins `I_<type>` (`I_TL` treadmill, `I_EB`
  bike, `I_EL` elliptical, `I_RW` rower, etc.), with the FitPro service and a
  company id `0x01A5` seen in the advertisement.
- **Framing**: byte frames ending in a one-byte sum-8 of every preceding byte,
  transcribed and checked in `tests/test_ifit_fitpro_spec.py`. Long replies are
  fragmented across notifications and reassembled.
- **Commands**: device information; `READ_WRITE_DATA` over a register file of
  ~90 fields (speed, incline/resistance, RPM/pace, targets, workout state); and
  a `VERIFY_SECURITY` unlock that gates some writes (transform not reproduced).

## Safety

On a treadmill the WRITE_DATA fields set belt speed and incline, which can start
the belt and move the deck. No control write is specified here; if the offsets
are recovered, treat speed/incline as advanced.

## How sure are we?

- **Confirmed (by us)**: the sum-8 checksum rule, reproduced against a
  constructed frame.
- **Reported**: the service/characteristics, name prefixes and command
  vocabulary, from the iFit app and public FitPro notes.
- **Fuzzy / unknown**: the READ_WRITE_DATA register offsets and scaling per
  machine type, the exact opcode bytes and fragment header, the advertised
  company id, and the newer secured FitPro variant.

## References

- iFit app (FitPro protocol)
