"""Check the iFit / FitPro spec's own sum-8 checksum test vector.

FitPro frames end in a one-byte modular sum of every preceding byte. This
transcribes that sum-8 with the standard library and asserts the spec's own
constructed vector, so the frame_hex in the YAML stays consistent with the
checksum rule it states. No device is contacted.
"""

from pathlib import Path

import yaml

SPEC = Path(__file__).resolve().parent.parent / "device-specs" / "devices" / "ifit-fitpro.yaml"


def sum8(data: bytes) -> int:
    return sum(data) & 0xFF


def _vector() -> bytes:
    doc = yaml.safe_load(SPEC.read_text())
    return bytes.fromhex(doc["protocol_details"]["test_vector"]["frame_hex"])


def test_trailing_sum8_matches_spec_vector():
    frame = _vector()
    assert sum8(frame[:-1]) == frame[-1]
