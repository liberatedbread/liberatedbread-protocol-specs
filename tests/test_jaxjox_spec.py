"""Proves the JAXJOX spec's framing and checksum are implementable.

Transcribes the documented frame rule with only the standard library and asserts
the transcription reproduces the spec's own vectors.
"""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "device-specs" / "devices" / "jaxjox-connected-gear.yaml"


def _parse(hex_bytes: str) -> list[int]:
    return [int(tok, 16) for tok in hex_bytes.split()]


def checksum(body: list[int]) -> int:
    return ((-sum(body)) ^ 0x3A) & 0xFF


def frame(opcode: int, payload: list[int]) -> list[int]:
    body = [0xFF, len(payload) + 4, opcode, *payload]
    return body + [checksum(body)]


def _spec() -> dict:
    return yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))


def test_vectors_reproduce() -> None:
    spec = _spec()
    vectors = spec["protocol_details"]["test_vectors"]
    assert frame(0xD1, []) == _parse(vectors["query_status"])
    assert frame(0xD6, [3]) == _parse(vectors["set_weight_index_3_26lbs"])
    assert frame(0xD6, [8]) == _parse(vectors["rejected_weight_index_8"])


def test_weight_table_matches_frames() -> None:
    spec = _spec()
    frames = spec["protocol_details"]["weight_table"]["frames"]
    for row in frames:
        assert frame(0xD6, [row["index"]]) == _parse(row["hex"])
    commands = spec["services"][0]["characteristics"][0]["commands"]
    assert "0x27" not in commands
    assert spec["protocol_details"]["do_not_send"]["0x27"].startswith("Frame FF 04 27 EC")
