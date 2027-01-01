"""Brother ScanNCut: one path in a cutting file."""

import struct
from pathlib import Path

import yaml

DEVICES = Path(__file__).resolve().parents[1] / "device-specs/devices"
SPEC = yaml.safe_load((DEVICES / "brother-scanncut.yaml").read_text())


def test_path_vector_is_a_closed_square():
    raw = bytes.fromhex(SPEC["protocol_details"]["path_vector"]["hex"])
    tool, outlines, stones, size = struct.unpack_from("<4I", raw)
    assert (tool, outlines, stones, size) == (2, 1, 0, 0x3F000000)
    start = struct.unpack_from("<2i", raw, 16)
    kind, count = struct.unpack_from("<2I", raw, 24)
    assert (kind, count) == (0, 4)
    ends = list(struct.iter_unpack("<2i", raw[32:]))
    assert len(ends) == count
    assert ends[-1] == start == (-500, -500)
    assert {abs(v) for point in ends for v in point} == {500}  # 10 mm in 0.01 mm
