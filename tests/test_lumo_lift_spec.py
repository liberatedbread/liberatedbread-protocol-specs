"""Proves the Lumo Lift spec's application packet CRC is implementable.

Transcribes the documented CRC-16 (poly 0x1021, init 0xffff, MSB first) with only
the standard library and asserts it reproduces the spec's hardware-verified vector.
"""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "device-specs" / "devices" / "lumo-lift.yaml"


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def packet(packet_type: int, payload: bytes) -> bytes:
    header = bytes([0x5A, 0x4F]) + packet_type.to_bytes(2, "big") + len(payload).to_bytes(2, "big")
    body = header + payload
    return body + crc16(body).to_bytes(2, "big")


def test_version_request_vector_reproduces() -> None:
    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    expected = bytes(
        int(tok, 16)
        for tok in spec["protocol_details"]["test_vectors"]["version_request"].split()
    )
    assert packet(1, bytes([1])) == expected
    assert expected[:6] == bytes.fromhex("5a4f00010001")
    assert expected[-2:] == bytes.fromhex("12a0")


def test_bulk_transport_is_documented_not_executable() -> None:
    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    assert spec["protocol_details"]["consumer_limitations"]["executable_commands"] is False
    assert "transport" in spec["protocol_details"]
    assert "CHTOG" in spec["protocol_details"]["commands"]
