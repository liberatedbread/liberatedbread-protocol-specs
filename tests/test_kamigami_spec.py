"""Proves the Kamigami spec's packet encodings are implementable.

Transcribes the spec's opcode-and-payload rules using only the standard library,
importing none of our code, and asserts the transcription reproduces the spec's
own test vectors.
"""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "device-specs" / "devices" / "kamigami.yaml"


def _parse(hex_bytes: str) -> list[int]:
    return [int(tok, 16) for tok in hex_bytes.split()]


def _signed(byte: int) -> int:
    return byte - 256 if byte > 127 else byte


def _pack(value: int) -> int:
    return value & 0xFF


def _spec() -> dict:
    return yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))


def test_vectors_reproduce_from_commands() -> None:
    spec = _spec()
    cmds = spec["services"][0]["characteristics"][0]["commands"]
    vectors = spec["protocol_details"]["test_vectors"]

    assert cmds["stop_drive"]["value"] == _parse(vectors["stop_drive"])
    assert cmds["attack_shot"]["value"] == _parse(vectors["attack_shot_id0"])

    eye = cmds["set_eye_color"]["template"]
    assert [
        eye[0], eye[1], 0xFF, 0x00, 0x00, eye[5], eye[6]
    ] == _parse(vectors["eye_color_red"])

    drive = cmds["drive_direct"]["template"]
    left, right = 63, -63
    assert [
        drive[0], drive[1], _pack(left), _pack(right), drive[4], drive[5]
    ] == _parse(vectors["drive_direct_left_63_right_minus_63"])
    assert _signed(_parse(vectors["drive_direct_left_63_right_minus_63"])[3]) == -63


def test_services_and_pairing() -> None:
    spec = _spec()
    uuids = [s["uuid"] for s in spec["services"]]
    assert "708a96f0-f200-4e2f-96f0-9bc43c3a31c8" in uuids
    assert "f000ffc0-0451-4000-b000-000000000000" in uuids
    assert spec["device"]["pairing"]["required"] is False
    assert spec["device"]["pairing"]["security_mode"] == "none"

    commands = spec["services"][0]["characteristics"][0]["commands"]
    assert commands["drive_direct"]["parameters"]["left"]["type"] == "int8"
    assert commands["configure_imu2"]["parameters"]["config"]["min_length"] == 17
