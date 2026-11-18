"""Independent standard-library Oura authentication and history-sync vectors.

AES-128 is transcribed from the public algorithm; framing, bundle normalization,
summary validation and cursor commits come only from the spec. No project or
upstream implementation is imported, and no real key, MAC or health record is used.
"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "device-specs" / "devices" / "oura-ring.yaml"
MAX_CURSOR_ADVANCE_DS = 180 * 24 * 60 * 60 * 10


@pytest.fixture(scope="module")
def spec() -> dict:
    return yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))


# --- AES-128, built only from integer operations -----------------------------


def gf_mul(left: int, right: int) -> int:
    result = 0
    for _ in range(8):
        if right & 1:
            result ^= left
        left = ((left << 1) ^ 0x11B) & 0xFF if left & 0x80 else (left << 1) & 0xFF
        right >>= 1
    return result


def gf_pow(value: int, exponent: int) -> int:
    result = 1
    while exponent:
        if exponent & 1:
            result = gf_mul(result, value)
        value = gf_mul(value, value)
        exponent >>= 1
    return result


def rotate_byte(value: int, count: int) -> int:
    return ((value << count) | (value >> (8 - count))) & 0xFF


SBOX = []
for _x in range(256):
    inverse = gf_pow(_x, 254) if _x else 0
    SBOX.append(inverse ^ rotate_byte(inverse, 1) ^ rotate_byte(inverse, 2) ^ rotate_byte(inverse, 3) ^ rotate_byte(inverse, 4) ^ 0x63)


def aes_round_keys(key: bytes) -> list[list[int]]:
    if len(key) != 16:
        raise ValueError("Oura authentication requires AES-128")
    words = [list(key[index : index + 4]) for index in range(0, 16, 4)]
    rcon = 1
    for index in range(4, 44):
        temp = words[index - 1][:]
        if index % 4 == 0:
            temp = [SBOX[value] for value in temp[1:] + temp[:1]]
            temp[0] ^= rcon
            rcon = gf_mul(rcon, 2)
        words.append([a ^ b for a, b in zip(words[index - 4], temp, strict=True)])
    return words


def add_round_key(state: list[int], words: list[list[int]], round_number: int) -> None:
    for column in range(4):
        for row in range(4):
            state[4 * column + row] ^= words[4 * round_number + column][row]


def mix_columns(state: list[int]) -> None:
    for column in range(4):
        a = state[4 * column : 4 * column + 4]
        state[4 * column : 4 * column + 4] = [
            gf_mul(a[0], 2) ^ gf_mul(a[1], 3) ^ a[2] ^ a[3],
            a[0] ^ gf_mul(a[1], 2) ^ gf_mul(a[2], 3) ^ a[3],
            a[0] ^ a[1] ^ gf_mul(a[2], 2) ^ gf_mul(a[3], 3),
            gf_mul(a[0], 3) ^ a[1] ^ a[2] ^ gf_mul(a[3], 2),
        ]


def aes_encrypt_block(key: bytes, block: bytes) -> bytes:
    if len(block) != 16:
        raise ValueError("AES block must be 16 bytes")
    words = aes_round_keys(key)
    state = list(block)
    add_round_key(state, words, 0)
    for round_number in range(1, 11):
        state = [SBOX[value] for value in state]
        shifted = [0] * 16
        for column in range(4):
            for row in range(4):
                shifted[4 * column + row] = state[4 * ((column + row) % 4) + row]
        state = shifted
        if round_number != 10:
            mix_columns(state)
        add_round_key(state, words, round_number)
    return bytes(state)


def encrypt_auth_nonce(key: bytes, nonce: bytes) -> bytes:
    if len(key) != 16 or len(nonce) != 15:
        raise ValueError("authentication needs a 16-byte key and 15-byte nonce")
    return aes_encrypt_block(key, nonce + b"\x01")


def test_nist_aes128_primitive_and_oura_vector(spec):
    assert aes_encrypt_block(
        bytes.fromhex("000102030405060708090a0b0c0d0e0f"),
        bytes.fromhex("00112233445566778899aabbccddeeff"),
    ).hex() == "69c4e0d86a7b0430d8cdb78070b4c55a"
    vector = spec["protocol_details"]["authentication"]["test_vector"]
    key = bytes.fromhex(vector["key_hex"])
    nonce = bytes.fromhex(vector["nonce_hex"])
    assert nonce + b"\x01" == bytes.fromhex(vector["padded_plaintext_hex"])
    ciphertext = encrypt_auth_nonce(key, nonce)
    assert ciphertext.hex() == vector["ciphertext_hex"] == "a38a8772d3acb6db5c2b516dd56987c8"
    assert (b"\x2f\x11\x2d" + ciphertext).hex() == vector["authenticate_request_hex"]
    with pytest.raises(ValueError):
        encrypt_auth_nonce(key, nonce + b"\x00")
    with pytest.raises(ValueError):
        encrypt_auth_nonce(key[:-1], nonce)


# --- Strict tag/length frames and history batches ---------------------------


def parse_frames(data: bytes) -> list[tuple[int, bytes]]:
    packets = []
    offset = 0
    while offset < len(data):
        if len(data) - offset < 2:
            raise ValueError("truncated frame header")
        tag, length = data[offset], data[offset + 1]
        end = offset + 2 + length
        if end > len(data):
            raise ValueError("truncated frame payload")
        packets.append((tag, data[offset + 2 : end]))
        offset = end
    return packets


def read_varint(data: bytes, offset: int, limit: int) -> tuple[int, int]:
    value = 0
    for index in range(10):
        if offset >= limit:
            raise ValueError("truncated timestamp varint")
        byte = data[offset]
        offset += 1
        if index == 9 and byte > 1:
            raise ValueError("timestamp varint exceeds uint64")
        value |= (byte & 0x7F) << (index * 7)
        if not byte & 0x80:
            return value, offset
    raise ValueError("overlong timestamp varint")


def parse_extended_bundle(payload: bytes) -> list[dict]:
    # payload excludes the outer 0x2f tag and extended 0x43 tag.
    events = []
    offset = 0
    while offset < len(payload):
        if len(payload) - offset < 2:
            raise ValueError("truncated envelope length")
        size = int.from_bytes(payload[offset : offset + 2], "little")
        offset += 2
        end = offset + size
        if size == 0 or end > len(payload):
            raise ValueError("truncated envelope")
        previous_ms = None
        previous_ds = None
        while offset < end:
            if end - offset < 3:
                raise ValueError("truncated bundled event")
            _control, tag, ext_len = payload[offset : offset + 3]
            offset += 3
            record_end = offset + ext_len
            if tag < 0x41 or record_end > end:
                raise ValueError("malformed bundled event")
            encoded_ms, body_start = read_varint(payload, offset, record_end)
            milliseconds = encoded_ms if previous_ms is None or encoded_ms >= 100_000_000 else previous_ms + encoded_ms
            deciseconds = milliseconds // 100
            if previous_ds is not None and encoded_ms > 0 and deciseconds <= previous_ds:
                deciseconds = previous_ds + 1
            events.append({
                "tag": tag,
                "timestamp_milliseconds": milliseconds,
                "timestamp_deciseconds": deciseconds,
                "body": payload[body_start:record_end],
            })
            previous_ms, previous_ds = milliseconds, deciseconds
            offset = record_end
        if offset != end:
            raise ValueError("envelope overrun")
    return events


def decode_batch(data: bytes, requested_cursor: int, extended: bool = False) -> dict:
    events = []
    summary = None
    for tag, payload in parse_frames(data):
        if tag >= 0x41:
            if len(payload) < 4:
                raise ValueError("short history event")
            events.append({
                "tag": tag,
                "timestamp_deciseconds": int.from_bytes(payload[:4], "little"),
                "body": payload[4:],
            })
        elif tag == 0x2F and payload[:1] == b"\x43":
            events.extend(parse_extended_bundle(payload[1:]))
        elif tag == 0x11 and not extended:
            if len(payload) != 6 or summary is not None:
                raise ValueError("malformed or duplicate legacy summary")
            summary = {"bytes_left": int.from_bytes(payload[2:6], "little"), "result": 0}
        elif tag == 0x2F and payload[:1] == b"\x42" and extended:
            if len(payload) != 10 or summary is not None:
                raise ValueError("malformed or duplicate extended summary")
            summary = {
                "bytes_left": int.from_bytes(payload[4:8], "little"),
                "buffer_id": payload[8],
                "result": payload[9],
            }
    if summary is None:
        raise ValueError("missing summary")
    if summary["result"]:
        raise ValueError("nonzero extended result")
    accepted = []
    replayed = 0
    maximum = requested_cursor
    for event in accepted_candidates(events):
        timestamp = event["timestamp_deciseconds"]
        if timestamp < requested_cursor:
            replayed += 1
        elif timestamp > requested_cursor + MAX_CURSOR_ADVANCE_DS:
            raise ValueError("implausible cursor jump")
        else:
            accepted.append(event)
            maximum = max(maximum, timestamp)
    return {
        "events": accepted,
        "replayed": replayed,
        "bytes_left": summary["bytes_left"],
        "next_cursor": maximum + 1 if accepted else requested_cursor,
    }


def accepted_candidates(events):
    # A named generator keeps cursor filtering separate from transport parsing.
    yield from events


class CursorStore:
    def __init__(self):
        self.cursor = 0
        self.raw_events = []

    def commit(self, data: bytes, extended: bool = False):
        batch = decode_batch(data, self.cursor, extended)
        replacement = self.raw_events + batch["events"]
        next_cursor = batch["next_cursor"]
        self.raw_events = replacement
        self.cursor = next_cursor
        return batch

    def factory_reset(self):
        self.cursor = 0
        self.raw_events = []


def legacy_request(cursor: int, maximum: int, flags: int = -1) -> bytes:
    if not 0 <= cursor <= 0xFFFFFFFF or not 1 <= maximum <= 255:
        raise ValueError("invalid legacy history request")
    return b"\x10\x09" + struct.pack("<IBi", cursor, maximum, flags)


def extended_request(cursor_ds: int, maximum: int = 4096) -> bytes:
    if not 0 <= cursor_ds <= 0xFFFFFFFF or not 1 <= maximum <= 0xFFFF:
        raise ValueError("invalid extended history request")
    return b"\x2f\x0c\x41\x00" + struct.pack("<QH", cursor_ds * 100, maximum)


def test_request_vectors_and_concatenated_frames(spec):
    history = spec["protocol_details"]["history_sync"]
    assert legacy_request(100, 8).hex() == history["legacy"]["request"]["example_hex"]
    example = history["extended"]["request"]["example"]
    assert extended_request(example["canonical_cursor_deciseconds"]).hex() == example["request_hex"]
    frames = parse_frames(bytes.fromhex("0d0639000000360f290100"))
    assert [tag for tag, _ in frames] == [0x0D, 0x29]
    with pytest.raises(ValueError, match="truncated"):
        parse_frames(bytes.fromhex("43086400000074657374ff"))
    with pytest.raises(ValueError, match="truncated"):
        parse_frames(b"\x43")


def test_sync_vectors_and_atomic_cursor_lifecycle(spec):
    vectors = spec["protocol_details"]["history_sync"]["sync_vectors"]
    first = vectors[0]
    store = CursorStore()
    batch = store.commit(bytes.fromhex(first["concatenated_input_hex"]))
    assert store.cursor == first["next_cursor_deciseconds"] == 101
    assert batch["events"][0]["body"] == b"test"
    assert batch["bytes_left"] == 0

    replay = vectors[1]
    store.cursor = replay["requested_cursor_deciseconds"]
    batch = store.commit(bytes.fromhex(replay["event_hex"] + replay["summary_hex"]))
    assert batch["replayed"] == 1
    assert store.cursor == 100

    extended = vectors[2]
    store.factory_reset()
    batch = store.commit(bytes.fromhex(extended["bundle_packet_hex"] + extended["summary_hex"]), extended=True)
    event = batch["events"][0]
    assert event["timestamp_milliseconds"] == 100
    assert event["timestamp_deciseconds"] == 1
    assert event["body"] == b"\xbb\xcc"
    assert store.cursor == 2

    store.factory_reset()
    assert store.cursor == 0 and store.raw_events == []


def test_malformed_batches_never_advance_cursor(spec):
    vectors = spec["protocol_details"]["history_sync"]["sync_vectors"]
    store = CursorStore()
    store.cursor = 100
    for vector in vectors[3:]:
        data = vector.get("summary_hex") or vector.get("input_hex")
        with pytest.raises(ValueError):
            store.commit(bytes.fromhex(data), extended="Extended nonzero" in vector["name"])
        assert store.cursor == 100
        assert store.raw_events == []
    poison = (
        b"\x43\x04"
        + struct.pack("<I", MAX_CURSOR_ADVANCE_DS + 1)
        + bytes.fromhex("1106000000000000")
    )
    with pytest.raises(ValueError, match="implausible cursor jump"):
        decode_batch(poison, 0)


def test_metadata_vector_and_declared_boundaries(spec):
    firmware = spec["protocol_details"]["metadata"]["firmware_response"]["test_vector"]
    packet = parse_frames(bytes.fromhex(firmware["frame_hex"]))[0]
    assert packet[0] == 9
    payload = packet[1]
    assert ".".join(str(value) for value in payload[3:6]) == firmware["firmware"]
    assert ":".join(f"{value:02x}" for value in reversed(payload[12:18])) == firmware["display_mac"] == "aa:bb:cc:dd:ee:ff"
    battery = spec["protocol_details"]["metadata"]["battery_response"]["test_vector"]
    assert parse_frames(bytes.fromhex(battery["frame_hex"]))[0][1][0] == battery["percent"] == 57

    assert spec["device"]["integration"] == "identify_only"
    assert spec["device"]["testing"]["status"] == "untested"
    write = spec["services"][0]["characteristics"][0]
    assert write["commands"]["factory_reset"]["advanced"] is True
    assert write["commands"]["install_auth_key_after_factory_reset"]["advanced"] is True
    assert write["commands"]["install_auth_key_after_factory_reset"]["parameters"]["auth_key"]["min_length"] == 16
    out_of_scope = " ".join(spec["protocol_details"]["out_of_scope"])
    assert "live heart rate or SpO2" in out_of_scope
    assert "RData" in out_of_scope
    assert not spec.get("entities")
