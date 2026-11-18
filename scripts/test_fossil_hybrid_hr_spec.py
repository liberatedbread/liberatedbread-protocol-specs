"""Independent stdlib Fossil Hybrid HR verification and upload vectors.

AES-CBC/CTR, CRC32C, chunking and lifecycle checks are transcribed from the spec
without importing project or upstream code. The key, nonces, handle and file are
invented and contain no credentials, firmware, app, health or personal data.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "device-specs" / "devices" / "fossil-hybrid-hr.yaml"


@pytest.fixture(scope="module")
def spec() -> dict:
    return yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))


# --- AES-128 block, inverse block, one-block zero-IV CBC and continuous CTR ---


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
INV_SBOX = [0] * 256
for _index, _value in enumerate(SBOX):
    INV_SBOX[_value] = _index


def aes_round_keys(key: bytes) -> list[list[int]]:
    if len(key) != 16:
        raise ValueError("Fossil verification requires AES-128")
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


def mix_columns(state: list[int], inverse: bool = False) -> None:
    for column in range(4):
        a = state[4 * column : 4 * column + 4]
        if inverse:
            state[4 * column : 4 * column + 4] = [
                gf_mul(a[0], 14) ^ gf_mul(a[1], 11) ^ gf_mul(a[2], 13) ^ gf_mul(a[3], 9),
                gf_mul(a[0], 9) ^ gf_mul(a[1], 14) ^ gf_mul(a[2], 11) ^ gf_mul(a[3], 13),
                gf_mul(a[0], 13) ^ gf_mul(a[1], 9) ^ gf_mul(a[2], 14) ^ gf_mul(a[3], 11),
                gf_mul(a[0], 11) ^ gf_mul(a[1], 13) ^ gf_mul(a[2], 9) ^ gf_mul(a[3], 14),
            ]
        else:
            state[4 * column : 4 * column + 4] = [
                gf_mul(a[0], 2) ^ gf_mul(a[1], 3) ^ a[2] ^ a[3],
                a[0] ^ gf_mul(a[1], 2) ^ gf_mul(a[2], 3) ^ a[3],
                a[0] ^ a[1] ^ gf_mul(a[2], 2) ^ gf_mul(a[3], 3),
                gf_mul(a[0], 3) ^ a[1] ^ a[2] ^ gf_mul(a[3], 2),
            ]


def shift_rows(state: list[int], inverse: bool = False) -> list[int]:
    shifted = [0] * 16
    for column in range(4):
        for row in range(4):
            source = (column - row) % 4 if inverse else (column + row) % 4
            shifted[4 * column + row] = state[4 * source + row]
    return shifted


def aes_encrypt_block(key: bytes, block: bytes) -> bytes:
    if len(block) != 16:
        raise ValueError("AES block must be 16 bytes")
    words = aes_round_keys(key)
    state = list(block)
    add_round_key(state, words, 0)
    for round_number in range(1, 11):
        state = [SBOX[value] for value in state]
        state = shift_rows(state)
        if round_number != 10:
            mix_columns(state)
        add_round_key(state, words, round_number)
    return bytes(state)


def aes_decrypt_block(key: bytes, block: bytes) -> bytes:
    if len(block) != 16:
        raise ValueError("AES block must be 16 bytes")
    words = aes_round_keys(key)
    state = list(block)
    add_round_key(state, words, 10)
    for round_number in range(9, -1, -1):
        state = shift_rows(state, inverse=True)
        state = [INV_SBOX[value] for value in state]
        add_round_key(state, words, round_number)
        if round_number:
            mix_columns(state, inverse=True)
    return bytes(state)


def cbc_encrypt_zero_iv(key: bytes, plaintext: bytes) -> bytes:
    if len(plaintext) != 16:
        raise ValueError("verification uses exactly one block")
    return aes_encrypt_block(key, plaintext)


def cbc_decrypt_zero_iv(key: bytes, ciphertext: bytes) -> bytes:
    if len(ciphertext) != 16:
        raise ValueError("verification uses exactly one block")
    return aes_decrypt_block(key, ciphertext)


def derive_file_iv(phone: bytes, watch: bytes) -> bytes:
    if len(phone) != 8 or len(watch) != 8:
        raise ValueError("both nonces must be eight bytes")
    iv = bytearray(16)
    iv[2:8] = phone[:6]
    iv[9:16] = watch[:7]
    iv[7] = (iv[7] + 1) & 0xFF
    return bytes(iv)


class ContinuousCTR:
    def __init__(self, key: bytes, iv: bytes):
        if len(iv) != 16:
            raise ValueError("CTR IV must be 16 bytes")
        self.key = key
        self.counter = int.from_bytes(iv, "big")
        self.stream = b""
        self.offset = 0

    def update(self, data: bytes) -> bytes:
        output = bytearray()
        for byte in data:
            if self.offset % 16 == 0:
                self.stream = aes_encrypt_block(self.key, self.counter.to_bytes(16, "big"))
                self.counter = (self.counter + 1) & ((1 << 128) - 1)
            output.append(byte ^ self.stream[self.offset % 16])
            self.offset += 1
        return bytes(output)


def ctr_crypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    return ContinuousCTR(key, iv).update(data)


# --- Verification lifecycle ---------------------------------------------------


class VerificationSession:
    def __init__(self, key: bytes):
        if len(key) != 16:
            raise ValueError("owner key must be 16 bytes")
        self.key = key
        self.used_phone_nonces = set()
        self.phone = None
        self.watch = None
        self.verified = False

    def start(self, phone: bytes) -> bytes:
        if len(phone) != 8 or phone in self.used_phone_nonces:
            raise ValueError("phone nonce must be fresh and eight bytes")
        if self.phone is not None:
            raise ValueError("verification already started")
        self.used_phone_nonces.add(phone)
        self.phone = phone
        return b"\x02\x01\x01" + phone

    def answer_challenge(self, frame: bytes) -> bytes:
        if self.verified or self.phone is None:
            raise ValueError("invalid verification state")
        if len(frame) != 20 or frame[:4] != b"\x02\x01\x01\x00":
            raise ValueError("malformed challenge response")
        plaintext = cbc_decrypt_zero_iv(self.key, frame[4:])
        watch, echoed = plaintext[:8], plaintext[8:]
        if echoed != self.phone:
            raise ValueError("phone nonce mismatch")
        response = cbc_encrypt_zero_iv(self.key, self.phone + watch)
        self.watch = watch
        return b"\x02\x02\x01" + response

    def complete(self, frame: bytes) -> None:
        if self.watch is None:
            raise ValueError("challenge not answered")
        if len(frame) != 3 or frame[:2] != b"\x02\x02" or frame[2] != 0:
            self.verified = False
            raise ValueError("verification result is not success")
        self.verified = True

    def file_iv(self) -> bytes:
        if not self.verified:
            raise ValueError("verification has not completed successfully")
        return derive_file_iv(self.phone, self.watch)


# --- CRC, chunking and upload responses ---------------------------------------


def crc32c(data: bytes) -> int:
    crc = 0xFFFFFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0x82F63B78 if crc & 1 else 0)
    return crc ^ 0xFFFFFFFF


def build_open_request(handle: int, file_length: int) -> bytes:
    if not 0 <= handle <= 0xFFFF or not 0 <= file_length <= 0xFFFFFFEF:
        raise ValueError("invalid handle/file length")
    declared = file_length + 16
    return b"\x03" + struct.pack("<H", handle) + bytes(4) + struct.pack("<II", declared, declared)


def build_plaintext_upload(handle: int, file_bytes: bytes) -> bytes:
    if not 0 <= handle <= 0xFFFF or len(file_bytes) > 0xFFFFFFEF:
        raise ValueError("invalid handle/file length")
    return struct.pack("<HBBII", handle, 2, 0, 0, len(file_bytes)) + file_bytes + struct.pack("<I", crc32c(file_bytes))


def content_per_packet(negotiated_mtu: int) -> int:
    if not isinstance(negotiated_mtu, int) or negotiated_mtu < 1:
        raise ValueError("invalid negotiated MTU")
    return min(512, max(23, negotiated_mtu) - 3) - 1


def make_indexed_packets(plaintext: bytes, negotiated_mtu: int) -> list[bytes]:
    size = content_per_packet(negotiated_mtu)
    count = (len(plaintext) + size - 1) // size
    if count > 256:
        raise ValueError("one-byte packet index would wrap")
    return [bytes([index]) + plaintext[offset : offset + size] for index, offset in enumerate(range(0, len(plaintext), size))]


def validate_completion(frame: bytes, handle: int, expected_crc: int) -> None:
    if len(frame) < 12 or frame[0] & 0x0F != 8:
        raise ValueError("truncated/wrong completion")
    if int.from_bytes(frame[1:3], "little") != handle:
        raise ValueError("completion handle mismatch")
    if frame[3] != 0:
        raise ValueError("completion result is not success")
    if int.from_bytes(frame[8:12], "little") != expected_crc:
        raise ValueError("outer CRC32 mismatch")


def validate_close(frame: bytes, handle: int) -> None:
    if len(frame) != 4 or frame[0] & 0x0F != 4:
        raise ValueError("truncated/wrong close response")
    if int.from_bytes(frame[1:3], "little") != handle:
        raise ValueError("close handle mismatch")
    if frame[3] != 0:
        raise ValueError("close result is not success")


# --- Tests --------------------------------------------------------------------


def test_nist_cbc_and_verification_vector(spec):
    key = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
    plaintext = bytes.fromhex("6bc1bee22e409f96e93d7e117393172a")
    ciphertext = bytes.fromhex("3ad77bb40d7a3660a89ecaf32466ef97")
    assert cbc_encrypt_zero_iv(key, plaintext) == ciphertext
    assert cbc_decrypt_zero_iv(key, ciphertext) == plaintext

    vector = spec["protocol_details"]["key_verification"]["synthetic_vector"]
    key = bytes.fromhex(vector["key_hex"])
    phone = bytes.fromhex(vector["phone_nonce_hex"])
    session = VerificationSession(key)
    assert session.start(phone).hex() == vector["start_frame_hex"]
    with pytest.raises(ValueError, match="fresh"):
        session.start(phone)
    challenge = bytes.fromhex(vector["challenge_frame_hex"])
    assert cbc_decrypt_zero_iv(key, challenge[4:]).hex() == vector["challenge_plaintext_hex"]
    response = session.answer_challenge(challenge)
    assert response.hex() == vector["response_frame_hex"]
    assert response[3:].hex() == vector["response_ciphertext_hex"]
    with pytest.raises(ValueError, match="not completed"):
        session.file_iv()
    session.complete(bytes.fromhex(vector["success_result_hex"]))
    assert session.verified is True
    assert session.file_iv().hex() == spec["protocol_details"]["file_upload"]["derived_iv"]["test_vector_hex"]


def test_verification_rejects_nonce_type_length_and_result_failures(spec):
    vector = spec["protocol_details"]["key_verification"]["synthetic_vector"]
    key = bytes.fromhex(vector["key_hex"])
    phone = bytes.fromhex(vector["phone_nonce_hex"])
    session = VerificationSession(key)
    session.start(phone)
    with pytest.raises(ValueError, match="malformed challenge"):
        session.answer_challenge(bytes.fromhex(vector["challenge_frame_hex"])[:-1])
    wrong_phone = bytes.fromhex("1011121314151617")
    wrong_challenge = b"\x02\x01\x01\x00" + cbc_encrypt_zero_iv(key, bytes.fromhex(vector["watch_nonce_hex"]) + wrong_phone)
    with pytest.raises(ValueError, match="phone nonce mismatch"):
        session.answer_challenge(wrong_challenge)

    valid = VerificationSession(key)
    valid.start(phone)
    valid.answer_challenge(bytes.fromhex(vector["challenge_frame_hex"]))
    with pytest.raises(ValueError, match="not success"):
        valid.complete(bytes.fromhex(vector["failure_result_example_hex"]))
    assert valid.verified is False
    with pytest.raises(ValueError, match="not completed"):
        valid.file_iv()


def test_crc32c_is_not_outer_crc32(spec):
    crc = spec["protocol_details"]["file_upload"]["crc_algorithms"]
    assert crc32c(b"123456789") == int(crc["inner"]["check_vector"]["result_hex"], 16) == 0xE3069283
    assert (zlib.crc32(b"123456789") & 0xFFFFFFFF) == int(crc["outer"]["check_vector"]["result_hex"], 16) == 0xCBF43926
    assert crc32c(b"123456789") != (zlib.crc32(b"123456789") & 0xFFFFFFFF)


def test_chunk_formula_and_index_bounds(spec):
    for example in spec["protocol_details"]["file_upload"]["chunk_formula"]["examples"]:
        assert content_per_packet(example["negotiated_mtu"]) == example["content_per_packet"]
        assert content_per_packet(example["negotiated_mtu"]) + 1 == example["att_write_payload"]
    assert content_per_packet(22) == 19
    with pytest.raises(ValueError, match="would wrap"):
        make_indexed_packets(bytes(19 * 257), 23)
    with pytest.raises(ValueError, match="file length"):
        build_open_request(0, 0xFFFFFFF0)


def test_upload_plaintext_chunks_continuous_ctr_and_close(spec):
    upload = spec["protocol_details"]["file_upload"]
    auth = spec["protocol_details"]["key_verification"]["synthetic_vector"]
    vector = upload["synthetic_vector"]
    key = bytes.fromhex(auth["key_hex"])
    handle = vector["handle_decimal"]
    file_bytes = bytes.fromhex(vector["file_hex"])
    assert len(file_bytes) == vector["file_length"]
    assert build_open_request(handle, len(file_bytes)).hex() == vector["open_request_hex"]

    plaintext = build_plaintext_upload(handle, file_bytes)
    assert plaintext.hex() == vector["plaintext_upload_hex"]
    assert len(plaintext) == len(file_bytes) + 16
    inner = int.from_bytes(plaintext[-4:], "little")
    assert inner == crc32c(file_bytes) == int(vector["file_crc32c_numeric_hex"], 16)
    assert plaintext[-4:].hex() == vector["file_crc32c_little_endian_hex"]
    outer = zlib.crc32(plaintext) & 0xFFFFFFFF
    assert outer == int(vector["outer_crc32_numeric_hex"], 16)
    assert struct.pack("<I", outer).hex() == vector["outer_crc32_little_endian_hex"]
    corrupted = bytearray(plaintext)
    corrupted[-1] ^= 1
    assert (zlib.crc32(corrupted) & 0xFFFFFFFF) != outer

    packets = make_indexed_packets(plaintext, vector["negotiated_mtu"])
    assert [len(packet) for packet in packets] == [20, 20, 3]
    assert [packet[0] for packet in packets] == [0, 1, 2]
    assert b"".join(packet[1:] for packet in packets) == plaintext
    iv = derive_file_iv(bytes.fromhex(auth["phone_nonce_hex"]), bytes.fromhex(auth["watch_nonce_hex"]))
    stream = ContinuousCTR(key, iv)
    encrypted = [stream.update(packet) for packet in packets]
    assert [packet.hex() for packet in encrypted] == vector["encrypted_packets_hex"]
    assert b"".join(encrypted) == ctr_crypt(key, iv, b"".join(packets))
    # Reusing the initial counter at the non-aligned second packet is not equivalent.
    assert ctr_crypt(key, iv, packets[1]) != encrypted[1]
    recovered = ctr_crypt(key, iv, b"".join(encrypted))
    assert recovered == b"".join(packets)

    completion = bytes.fromhex(vector["completion_frame_hex"])
    validate_completion(completion, handle, outer)
    with pytest.raises(ValueError, match="handle mismatch"):
        validate_completion(completion, handle + 1, outer)
    with pytest.raises(ValueError, match="CRC32 mismatch"):
        validate_completion(completion, handle, outer ^ 1)
    nonzero = bytearray(completion)
    nonzero[3] = 1
    with pytest.raises(ValueError, match="not success"):
        validate_completion(bytes(nonzero), handle, outer)
    with pytest.raises(ValueError, match="truncated/wrong completion"):
        validate_completion(completion[:4], handle, outer)
    close = bytes.fromhex(vector["close_response_hex"])
    assert (b"\x04" + struct.pack("<H", handle)).hex() == vector["close_request_hex"]
    validate_close(close, handle)
    with pytest.raises(ValueError, match="handle mismatch"):
        validate_close(close, handle + 1)
    bad_close = bytearray(close)
    bad_close[3] = 1
    with pytest.raises(ValueError, match="not success"):
        validate_close(bytes(bad_close), handle)


def test_declared_upload_boundary(spec):
    assert spec["device"]["integration"] == "identify_only"
    assert spec["device"]["testing"]["status"] == "untested"
    upload = spec["protocol_details"]["file_upload"]
    assert upload["advanced"] is True
    assert upload["parameters"]["handle"]["source"] == "caller"
    assert upload["parameters"]["file_bytes"]["source"] == "caller"
    assert "not an app or firmware installer" in upload["advanced_reason"]
    assert not spec.get("commands")
    assert not spec.get("entities")
    assert not spec.get("features")
    uuids = [char["uuid"] for char in spec["services"][0]["characteristics"]]
    assert uuids == [
        "3dda0002-957f-7d4a-34a6-74696673696d",
        "3dda0003-957f-7d4a-34a6-74696673696d",
        "3dda0004-957f-7d4a-34a6-74696673696d",
        "3dda0005-957f-7d4a-34a6-74696673696d",
    ]
    excluded = " ".join(upload["out_of_scope"])
    assert "File download/get" in excluded
    assert "Watch-app installation" in excluded
    assert "Activity/health" in excluded
