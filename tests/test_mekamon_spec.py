"""Proves the MekaMon spec's framing is implementable.

Transcribes the COBS + checksum framing from protocol_details.framing using only
the standard library, importing none of our code, and asserts the transcription
reproduces the spec's own test vectors.
"""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "device-specs" / "devices" / "mekamon.yaml"


def _parse(hex_bytes: str) -> list[int]:
    return [int(tok, 16) for tok in hex_bytes.split()]


def cobs(data: bytes) -> bytes:
    out = bytearray([0])
    idx = 0
    code = 1
    for b in data:
        if b == 0:
            out[idx] = code
            code = 1
            idx = len(out)
            out.append(0)
        else:
            out.append(b)
            code += 1
            if code == 0xFF:
                out[idx] = 0xFF
                code = 1
                idx = len(out)
                out.append(0)
    out[idx] = code
    return bytes(out)


def frame(payload: list[int]) -> bytes:
    encoded = cobs(bytes(payload))
    checksum = sum(encoded) % 255 + 1
    return encoded + bytes([checksum, 0x00])


def _spec() -> dict:
    return yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))


def test_vectors_reproduce() -> None:
    vectors = _spec()["protocol_details"]["test_vectors"]
    assert frame([16]) == bytes(_parse(vectors["connection_established"]))
    assert frame([7, 1]) == bytes(_parse(vectors["game_state_play_legacy"]))
    assert frame([6, 0, 0, 0]) == bytes(_parse(vectors["transform_zeros"]))


def test_services_and_safety() -> None:
    spec = _spec()
    uuids = [s["uuid"] for s in spec["services"]]
    assert "6e400001-b5a3-f393-e0a9-e50e24dcca9e" in uuids
    assert spec["device"]["pairing"]["required"] is False

    commands = spec["services"][0]["characteristics"][0]["commands"]
    # Firmware-update IDs must never be executable commands.
    assert set(commands).isdisjoint({"firmware_open", "firmware_write", "firmware_commit"})
    assert spec["protocol_details"]["firmware"]["group_ids"] == [
        18, 19, 20, 21, 22, 23, 24, 25, 28, 29, 30, 32, 33
    ]
    assert commands["stop_drive"]["value"] == [6, 3, 0, 0, 0]
