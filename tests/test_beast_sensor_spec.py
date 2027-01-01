"""Proves the Beast Sensor spec's IMU frame decode is implementable.

Transcribes the documented 16-byte little-endian layout using only the standard
library and asserts it reproduces the spec's vector.
"""

from __future__ import annotations

import struct
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "device-specs" / "devices" / "beast-sensor.yaml"


def _parse(hex_bytes: str) -> bytes:
    return bytes(int(tok, 16) for tok in hex_bytes.split())


def decode(raw: bytes) -> dict:
    seq, qx, qy, qw, qz, ax, ay, az = struct.unpack("<Hhhhhhhh", raw)
    return {
        "sequence": seq,
        "quaternion_xywz": (qx, qy, qw, qz),
        "accel_g": (ax / 1000.0, ay / 1000.0, az / 1000.0),
    }


def test_vector_reproduces() -> None:
    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    vector = spec["protocol_details"]["test_vectors"][
        "frame_sequence_1_qw_quarter_accel_1g_up"
    ]
    decoded = decode(_parse(vector))
    assert decoded["sequence"] == 1
    assert decoded["quaternion_xywz"] == (0, 0, 0x4000, 0)
    assert decoded["accel_g"] == (0.0, 0.0, 1.0)


def test_format_matches_documented_layout() -> None:
    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    chars = {
        c["uuid"]: c
        for s in spec["services"]
        for c in s.get("characteristics", [])
    }
    fmt = chars["bea5760d-503d-4920-b000-101e7306b003"]["format"]
    assert [f["name"] for f in fmt] == [
        "sequence",
        "quaternion_x",
        "quaternion_y",
        "quaternion_w",
        "quaternion_z",
        "accel_x",
        "accel_y",
        "accel_z",
    ]
    assert sum(f["length"] for f in fmt) == 16
