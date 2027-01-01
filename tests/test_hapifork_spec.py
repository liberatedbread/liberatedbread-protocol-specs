"""Proves the HAPIfork spec's framing is implementable.

Transcribes the spec's frame rule with only the standard library and asserts
the transcription reproduces the spec's own vectors.
"""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "device-specs" / "devices" / "hapifork.yaml"


def _parse(hex_bytes: str) -> list[int]:
    return [int(tok, 16) for tok in hex_bytes.split()]


def frame(header: int, cmd: int, data: list[int]) -> list[int]:
    length = len(data) + 1
    body = [header, cmd, length, *data]
    return body + [sum(body) & 0xFF]


def _spec() -> dict:
    return yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))


def test_vectors_reproduce() -> None:
    spec = _spec()
    vectors = spec["protocol_details"]["test_vectors"]
    assert frame(0x55, 0x01, []) == _parse(vectors["read_meal_log"])
    assert frame(0x55, 0x02, []) == _parse(vectors["read_device_info"])
    assert frame(0xAA, 0x04, []) == _parse(vectors["reply_clock_example"])


def test_read_commands_match_framing() -> None:
    spec = _spec()
    commands = spec["services"][0]["characteristics"][0]["commands"]
    for name, cmd in [("read_meal_log", 0x01), ("read_clock", 0x04), ("read_timeout", 0x19)]:
        assert commands[name]["value"] == frame(0x55, cmd, [])
    # Set commands are documented only in the table, not executable.
    assert "set_clock" not in commands
    assert "erase_meal_log" not in commands
    assert spec["protocol_details"]["command_table"]["commands"]["0x1d"]["name"].startswith("erase")
