#!/usr/bin/env python3
"""Independent checks of the EcoFlow power-station BLE spec (stdlib + yaml only).

Every example in the spec is rebuilt here from the rules the spec states: the
inner packet header with its CRC-8 and CRC-16, the outer 5A 5A frame, the
secp160r1 ECDH exchange, the MD5-derived IV and session key, AES-128-CBC with
PKCS#7 (and the zero-padded serial-keyed variant), the account-binding token,
the protobuf command payloads and status fields, and the fixed-offset legacy
heartbeats. AES-128 (FIPS-197), the curve arithmetic (SEC 2 secp160r1) and the
CRCs are transcribed below from their public definitions, so the test imports
nothing from this repository and no crypto library. MD5 comes from hashlib.

Every key, private scalar, random number, serial, user ID and address in the
vectors is invented. The vendor's key table is NOT reproduced: the vectors
carry one invented 16-byte table entry instead.
"""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import pytest
import yaml

SPEC_PATH = Path(__file__).parents[1] / "device-specs/devices/ecoflow-ble.yaml"
SPEC = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
DETAILS = SPEC["protocol_details"]
VECTORS = DETAILS["test_vectors"]

SERVICE = "00000001-0000-1000-8000-00805f9b34fb"
WRITE_CHAR = "00000002-0000-1000-8000-00805f9b34fb"
NOTIFY_CHAR = "00000003-0000-1000-8000-00805f9b34fb"
COMPANY_ID = 0xB5B5


def h(text: str) -> bytes:
    return bytes.fromhex(text.replace(" ", ""))


# --- CRCs ---------------------------------------------------------------------


def crc8_smbus(data: bytes) -> int:
    """CRC-8/SMBUS: poly 0x07, init 0x00, no reflection, no final xor."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def crc16_arc(data: bytes) -> int:
    """CRC-16/ARC: poly 0x8005 reflected (0xA001), init 0x0000, no final xor."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


# --- AES-128 (FIPS-197) ---------------------------------------------------------


def _xtime(a: int) -> int:
    a <<= 1
    return (a ^ 0x11B) & 0xFF if a & 0x100 else a


def _gmul(a: int, b: int) -> int:
    result = 0
    while b:
        if b & 1:
            result ^= a
        a = _xtime(a)
        b >>= 1
    return result


def _build_sbox() -> list[int]:
    inverse = [0] * 256
    for i in range(1, 256):
        for j in range(1, 256):
            if _gmul(i, j) == 1:
                inverse[i] = j
                break
    box = []
    for i in range(256):
        x = y = inverse[i]
        for _ in range(4):
            x = ((x << 1) | (x >> 7)) & 0xFF
            y ^= x
        box.append(y ^ 0x63)
    return box


SBOX = _build_sbox()
INV_SBOX = [SBOX.index(i) for i in range(256)]
MIX = ((2, 3, 1, 1), (1, 2, 3, 1), (1, 1, 2, 3), (3, 1, 1, 2))
INV_MIX = ((14, 11, 13, 9), (9, 14, 11, 13), (13, 9, 14, 11), (11, 13, 9, 14))


def _round_keys(key: bytes) -> list[list[int]]:
    assert len(key) == 16
    words = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    rcon = 1
    for i in range(4, 44):
        temp = list(words[i - 1])
        if i % 4 == 0:
            temp = [SBOX[b] for b in temp[1:] + temp[:1]]
            temp[0] ^= rcon
            rcon = _xtime(rcon)
        words.append([a ^ b for a, b in zip(words[i - 4], temp, strict=True)])
    return [sum(words[r * 4:r * 4 + 4], []) for r in range(11)]


def _shift_rows(state: list[int], inverse: bool = False) -> list[int]:
    out = [0] * 16
    for col in range(4):
        for row in range(4):
            src = (col - row) % 4 if inverse else (col + row) % 4
            out[col * 4 + row] = state[src * 4 + row]
    return out


def _mix_columns(state: list[int], matrix) -> list[int]:
    out = []
    for col in range(4):
        column = state[col * 4:col * 4 + 4]
        for row in range(4):
            out.append(
                _gmul(matrix[row][0], column[0]) ^ _gmul(matrix[row][1], column[1])
                ^ _gmul(matrix[row][2], column[2]) ^ _gmul(matrix[row][3], column[3])
            )
    return out


def aes_encrypt_block(key: bytes, block: bytes) -> bytes:
    keys = _round_keys(key)
    state = [b ^ k for b, k in zip(block, keys[0], strict=True)]
    for rnd in range(1, 11):
        state = _shift_rows([SBOX[b] for b in state])
        if rnd != 10:
            state = _mix_columns(state, MIX)
        state = [b ^ k for b, k in zip(state, keys[rnd], strict=True)]
    return bytes(state)


def aes_decrypt_block(key: bytes, block: bytes) -> bytes:
    keys = _round_keys(key)
    state = [b ^ k for b, k in zip(block, keys[10], strict=True)]
    for rnd in range(9, -1, -1):
        state = [INV_SBOX[b] for b in _shift_rows(state, inverse=True)]
        state = [b ^ k for b, k in zip(state, keys[rnd], strict=True)]
        if rnd:
            state = _mix_columns(state, INV_MIX)
    return bytes(state)


def cbc_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    assert len(data) % 16 == 0
    out, prev = b"", iv
    for i in range(0, len(data), 16):
        block = bytes(a ^ b for a, b in zip(data[i:i + 16], prev, strict=True))
        prev = aes_encrypt_block(key, block)
        out += prev
    return out


def cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    assert len(data) % 16 == 0
    out, prev = b"", iv
    for i in range(0, len(data), 16):
        block = data[i:i + 16]
        out += bytes(a ^ b for a, b in zip(aes_decrypt_block(key, block), prev, strict=True))
        prev = block
    return out


def pkcs7_pad(data: bytes) -> bytes:
    n = 16 - len(data) % 16
    return data + bytes([n]) * n


def pkcs7_unpad(data: bytes) -> bytes:
    n = data[-1]
    assert 1 <= n <= 16 and data[-n:] == bytes([n]) * n
    return data[:-n]


def zero_pad(data: bytes) -> bytes:
    return data + b"\x00" * (-len(data) % 16)


# --- secp160r1 (SEC 2) ------------------------------------------------------------


def curve_params() -> dict[str, int]:
    c = DETAILS["session"]["curve"]
    return {k: int(c[k], 16) for k in ("p", "a", "b", "gx", "gy", "n")}


def ec_add(c, p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    p = c["p"]
    (x1, y1), (x2, y2) = p1, p2
    if x1 == x2 and (y1 + y2) % p == 0:
        return None
    if p1 == p2:
        lam = (3 * x1 * x1 + c["a"]) * pow(2 * y1, -1, p) % p
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, p) % p
    x3 = (lam * lam - x1 - x2) % p
    return x3, (lam * (x1 - x3) - y1) % p


def ec_mul(c, k: int, point):
    result = None
    while k:
        if k & 1:
            result = ec_add(c, result, point)
        point = ec_add(c, point, point)
        k >>= 1
    return result


def on_curve(c, point) -> bool:
    x, y = point
    return (y * y - (x * x * x + c["a"] * x + c["b"])) % c["p"] == 0


def point_bytes(point) -> bytes:
    return point[0].to_bytes(20, "big") + point[1].to_bytes(20, "big")


# --- framing ------------------------------------------------------------------


def inner_packet(version, src, dst, cmd_set, cmd_id, payload=b"", seq=b"\x00" * 4,
                 dsrc=1, ddst=1, product=0x0D) -> bytes:
    """Inner packet as the spec's framing.inner_packet describes it."""
    head = bytes([0xAA, version]) + struct.pack("<H", len(payload))
    data = head + bytes([crc8_smbus(head), product]) + seq + b"\x00\x00"
    data += bytes([src, dst])
    if version & 0x0F >= 3:
        data += bytes([dsrc, ddst])
    data += bytes([cmd_set, cmd_id]) + payload
    return data + struct.pack("<H", crc16_arc(data))


def parse_inner(data: bytes, xor: bool = False) -> dict:
    assert data[0] == 0xAA
    assert crc8_smbus(data[:4]) == data[4]
    version = data[1]
    length = struct.unpack("<H", data[2:4])[0]
    seq = data[6:10]
    start = 16 if version & 0x0F == 2 else 18
    payload = data[start:start + length]
    if xor and version & 0x10 and seq[0]:
        payload = bytes(b ^ seq[0] for b in payload)
    return {
        "version": version, "seq": seq, "src": data[12], "dst": data[13],
        "cmd_set": data[start - 2], "cmd_id": data[start - 1], "payload": payload,
        "crc_ok": crc16_arc(data[:-2]) == struct.unpack("<H", data[-2:])[0],
    }


def outer_frame(frame_type: int, body: bytes) -> bytes:
    """5A 5A frame: type nibble, 0x01, LE length of body + 2, body, CRC-16/ARC."""
    data = b"\x5a\x5a" + bytes([frame_type << 4, 0x01]) + struct.pack("<H", len(body) + 2)
    data += body
    return data + struct.pack("<H", crc16_arc(data))


def parse_outer(frame: bytes) -> tuple[int, bytes]:
    assert frame[:2] == b"\x5a\x5a"
    length = struct.unpack("<H", frame[4:6])[0]
    assert len(frame) == 6 + length
    assert crc16_arc(frame[:-2]) == struct.unpack("<H", frame[-2:])[0]
    return frame[2] >> 4, frame[6:-2]


# --- protobuf (just enough) ------------------------------------------------------


def varint(n: int) -> bytes:
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out += bytes([b | 0x80])
        else:
            return out + bytes([b])


def pb_field(number: int, kind: str, value) -> bytes:
    if kind in ("bool", "uint32"):
        return varint(number << 3) + varint(int(value))
    if kind == "float":
        return varint((number << 3) | 5) + struct.pack("<f", value)
    raise ValueError(kind)


def pb_decode(data: bytes) -> dict[int, object]:
    out, i = {}, 0
    while i < len(data):
        key, shift = 0, 0
        while True:
            b = data[i]
            i += 1
            key |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                break
        number, wire = key >> 3, key & 7
        if wire == 0:
            val, shift = 0, 0
            while True:
                b = data[i]
                i += 1
                val |= (b & 0x7F) << shift
                shift += 7
                if not b & 0x80:
                    break
            out[number] = val
        elif wire == 5:
            out[number] = struct.unpack("<f", data[i:i + 4])[0]
            i += 4
        else:
            raise ValueError(wire)
    return out


# --- helpers over the spec -----------------------------------------------------


def characteristic(uuid: str) -> dict:
    for service in SPEC["services"]:
        for char in service.get("characteristics", []):
            if char["uuid"] == uuid:
                return char
    raise KeyError(uuid)


COMMANDS = characteristic(WRITE_CHAR)["commands"]
INDEX = DETAILS["command_index"]
V3_FIELDS = DETAILS["v3_protobuf"]


def session_material():
    c = curve_params()
    g = (c["gx"], c["gy"])
    ecdh = VECTORS["ecdh"]
    d_client = int(ecdh["client_private_hex"], 16)
    d_device = int(ecdh["device_private_hex"], 16)
    shared = ec_mul(c, d_client, ec_mul(c, d_device, g))[0].to_bytes(20, "big")
    iv = hashlib.md5(shared).digest()
    temp_key = shared[:16]
    ki = VECTORS["key_info"]
    session_key = hashlib.md5(
        h(ki["invented_table_entry_hex"]) + h(ki["srand_hex"])
    ).digest()
    return iv, temp_key, session_key


# =============================================================================
# Tests
# =============================================================================


def test_crc_check_values_match_the_catalogue():
    checks = VECTORS["crc_checks"]
    assert crc8_smbus(b"123456789") == checks["crc8_smbus"] == 0xF4
    assert crc16_arc(b"123456789") == checks["crc16_arc"] == 0xBB3D


def test_aes_matches_fips197():
    v = VECTORS["fips197_aes128"]
    ct = aes_encrypt_block(h(v["key_hex"]), h(v["plaintext_hex"]))
    assert ct.hex() == v["ciphertext_hex"]
    assert aes_decrypt_block(h(v["key_hex"]), ct).hex() == v["plaintext_hex"]


@pytest.mark.parametrize("name", sorted(VECTORS["independent_plain_v2_frames"]["frames"]))
def test_independently_published_plain_frames_rebuild_from_the_rules(name):
    """A second, observation-based client published these whole frames. The
    header CRC-8 and trailing CRC-16 the spec states must reproduce them."""
    frame = VECTORS["independent_plain_v2_frames"]["frames"][name]
    entry = INDEX[name]
    built = inner_packet(entry["version"], entry["src"], entry["dst"],
                         entry["cmd_set"], entry["cmd_id"], h(entry["payload_hex"]))
    assert built.hex() == frame


@pytest.mark.parametrize("name", sorted(n for n, c in COMMANDS.items() if "value" in c))
def test_fixed_commands_are_their_indexed_inner_packets(name):
    entry = INDEX[name]
    built = inner_packet(entry["version"], entry["src"], entry["dst"],
                         entry["cmd_set"], entry["cmd_id"], h(entry["payload_hex"]))
    assert bytes(COMMANDS[name]["value"]) == built


@pytest.mark.parametrize("name", sorted(n for n, c in COMMANDS.items() if "template" in c))
def test_templated_commands_fill_to_their_example(name):
    """Fill each template with the example parameters, computing the CRC
    parameters per the rules, and compare to the indexed packet."""
    cmd, entry = COMMANDS[name], INDEX[name]
    example = entry["example"]
    expected = inner_packet(entry["version"], entry["src"], entry["dst"],
                            entry["cmd_set"], entry["cmd_id"], h(example["payload_hex"]))
    out = b""
    for item in cmd["template"]:
        if isinstance(item, int):
            out += bytes([item])
            continue
        pname = item.strip("{}")
        param = cmd["parameters"][pname]
        if param.get("auto") == "crc8":
            out += bytes([crc8_smbus(out[param.get("checksum_start", 0):])])
        elif pname == "crc16":
            out += struct.pack("<H", crc16_arc(out))
        elif param["type"] == "uint8":
            out += bytes([example[pname]])
        elif param["type"] == "bytes":
            out += h(example[pname])
        elif param["type"] == "uint16":
            out += struct.pack("<H", example[pname])
        else:
            raise AssertionError(param["type"])
    assert out == expected


@pytest.mark.parametrize("name", sorted(n for n, e in INDEX.items() if "v3_field" in e))
def test_v3_command_payloads_are_single_protobuf_fields(name):
    entry = INDEX[name]
    field = V3_FIELDS["config_write"][entry["v3_field"]]
    value = entry.get("v3_value", entry.get("example", {}).get("percent"))
    payload = entry.get("payload_hex") or entry["example"]["payload_hex"]
    assert pb_field(field["number"], field["type"], value).hex() == payload
    assert (entry["version"], entry["src"], entry["dst"], entry["cmd_set"],
            entry["cmd_id"]) == (0x13, 0x20, 0x02, 0xFE, 0x11)


def test_curve_is_secp160r1():
    c = curve_params()
    g = (c["gx"], c["gy"])
    assert on_curve(c, g)
    assert ec_mul(c, c["n"], g) is None
    assert c["a"] == c["p"] - 3
    assert c["p"] == 2**160 - 2**31 - 1


def test_ecdh_public_keys_shared_secret_iv_and_temporary_key():
    c = curve_params()
    g = (c["gx"], c["gy"])
    v = VECTORS["ecdh"]
    d_c, d_d = int(v["client_private_hex"], 16), int(v["device_private_hex"], 16)
    q_c, q_d = ec_mul(c, d_c, g), ec_mul(c, d_d, g)
    assert point_bytes(q_c).hex() == v["client_public_hex"]
    assert point_bytes(q_d).hex() == v["device_public_hex"]
    s1 = ec_mul(c, d_c, q_d)
    s2 = ec_mul(c, d_d, q_c)
    assert s1 == s2
    shared = s1[0].to_bytes(20, "big")
    assert shared.hex() == v["shared_x_hex"]
    assert hashlib.md5(shared).hexdigest() == v["iv_hex"]
    assert shared[:16].hex() == v["temporary_key_hex"]


def test_public_key_exchange_frames():
    v = VECTORS["handshake_frames"]
    ecdh = VECTORS["ecdh"]
    assert outer_frame(0, b"\x01\x00" + h(ecdh["client_public_hex"])).hex() == v["client_public_key_frame_hex"]
    ftype, body = parse_outer(h(v["device_public_key_frame_hex"]))
    assert ftype == 0 and body[0] == 0x01
    assert body[3:43].hex() == ecdh["device_public_hex"]
    assert outer_frame(0, b"\x02").hex() == v["key_info_request_frame_hex"]


def test_key_info_reply_decrypts_to_srand_and_seed_and_session_key():
    iv, temp_key, session_key = session_material()
    ki = VECTORS["key_info"]
    ftype, body = parse_outer(h(ki["device_reply_frame_hex"]))
    assert ftype == 0 and body[0] == 0x02
    plain = pkcs7_unpad(cbc_decrypt(temp_key, iv, body[1:]))
    assert plain[:16].hex() == ki["srand_hex"]
    assert plain[16:18].hex() == ki["seed_hex"]
    seed = plain[16:18]
    pos = seed[0] * 0x10 + ((seed[1] - 1) & 0xFF) * 0x100
    assert pos == ki["table_offset"]
    assert pos + 16 <= DETAILS["session"]["key_table"]["size_bytes"] == 65280
    assert session_key.hex() == ki["session_key_hex"]


def test_auth_token_and_encrypted_auth_frames():
    iv, _, session_key = session_material()
    a = VECTORS["auth"]
    token = hashlib.md5((a["user_id"] + a["serial"]).encode("ascii")).hexdigest().upper()
    assert token == a["token_ascii"]
    status = inner_packet(0x03, 0x21, 0x35, 0x35, 0x89)
    assert status.hex() == a["auth_status_packet_hex"]
    auth = inner_packet(0x03, 0x21, 0x35, 0x35, 0x86, token.encode("ascii"))
    assert auth.hex() == a["auth_packet_hex"]
    frame = outer_frame(1, cbc_encrypt(session_key, iv, pkcs7_pad(auth)))
    assert frame.hex() == a["auth_frame_hex"]
    _, body = parse_outer(frame)
    assert pkcs7_unpad(cbc_decrypt(session_key, iv, body)) == auth
    reply = parse_inner(h(a["auth_reply_packet_hex"]))
    assert reply["crc_ok"] and (reply["cmd_set"], reply["cmd_id"]) == (0x35, 0x86)
    assert reply["payload"] == b"\x00"


def test_encrypted_ac_on_frame():
    iv, _, session_key = session_material()
    v = VECTORS["v3_ac_on_frame"]
    packet = bytes(COMMANDS["v3_ac_output_on"]["value"])
    frame = outer_frame(1, cbc_encrypt(session_key, iv, pkcs7_pad(packet)))
    assert frame.hex() == v["frame_hex"]


def test_v3_status_report_decodes_by_field_number():
    v = VECTORS["v3_status"]
    packet = parse_inner(h(v["packet_hex"]), xor=True)
    assert (packet["src"], packet["cmd_set"], packet["cmd_id"]) == (0x02, 0xFE, 0x15)
    assert packet["version"] == 0x13 and packet["seq"][0] == v["xor_key"]
    fields = pb_decode(packet["payload"])
    status = V3_FIELDS["status_report"]
    for name, expected in v["expected"].items():
        got = fields[status[name]["number"]]
        if isinstance(expected, float):
            assert got == pytest.approx(expected, abs=1e-3), name
        else:
            assert got == expected, name
    on = DETAILS["v3_protobuf"]["port_state_rule"]
    ac = fields[status["ac_output_state"]["number"]]
    assert (ac & on["mask"]) in on["on_values"]


def test_v2_heartbeat_offsets():
    v = VECTORS["v2_heartbeat"]
    packet = parse_inner(h(v["packet_hex"]))
    assert packet["crc_ok"] and packet["version"] == 0x02
    layout = DETAILS["v2_binary"]["power_heartbeat"]
    assert (packet["src"], packet["cmd_set"], packet["cmd_id"]) == tuple(layout["route"])
    payload = packet["payload"]
    fmt = {"uint8": "<B", "uint16": "<H"}
    for name, expected in v["expected"].items():
        field = layout["fields"][name]
        got = struct.unpack_from(fmt[field["type"]], payload, field["offset"])[0]
        assert got == expected, name


def test_serial_keyed_variant_frame():
    v = VECTORS["serial_keyed"]
    key = hashlib.md5(v["serial"].encode("ascii")).digest()
    iv = hashlib.md5(v["serial"][::-1].encode("ascii")).digest()
    assert key.hex() == v["key_hex"] and iv.hex() == v["iv_hex"]
    packet = inner_packet(0x03, 0x21, 0x35, 0x35, 0x89)
    frame = packet[:5] + cbc_encrypt(key, iv, zero_pad(packet[5:]))
    assert frame.hex() == v["frame_hex"]


def test_manufacturer_data_parses():
    v = VECTORS["advertisement"]
    data = h(v["payload_hex"])
    adv = DETAILS["advertisement"]
    assert data[0] == adv["version_byte"]
    assert data[1:17].decode("ascii") == v["serial"]
    flags = data[adv["capability_flags_offset"]]
    assert flags & 1 == v["encrypted"]
    assert (flags >> 3) & 0b111 == v["encrypt_type"]
    assert v["serial"][:4] in {row["prefix"] for row in DETAILS["serial_prefixes"]}


# --- structural pins -----------------------------------------------------------


def test_gatt_layout():
    svc = {s["uuid"]: s for s in SPEC["services"]}
    assert SERVICE in svc
    chars = {c["uuid"]: c for c in svc[SERVICE]["characteristics"]}
    assert set(chars) == {WRITE_CHAR, NOTIFY_CHAR}
    assert "notify" in chars[NOTIFY_CHAR]["properties"]
    assert "write" in chars[WRITE_CHAR]["properties"]
    assert "6e400001-b5a3-f393-e0a9-e50e24dcca9e" in svc


def test_identification_and_discovery():
    ident = SPEC["device"]["identification"]
    assert ident["manufacturer_data"]["company_id"] == COMPANY_ID == 46517
    assert ident["local_name_prefix"] == "EF-"
    methods = SPEC["device"]["discovery"]["methods"]
    assert any(m["ble"].get("manufacturer_data", {}).get("company_id") == COMPANY_ID for m in methods)
    prefixes = {row["prefix"] for row in DETAILS["serial_prefixes"]}
    assert {"R331", "R601", "R651", "P231", "MR51", "Y711", "DCA"} <= prefixes


def test_phone_direct_scope_and_identify_only():
    device = SPEC["device"]
    assert device["manufacturer_status"] == "active"
    assert device["integration"] == "identify_only"
    assert device["testing"]["status"] == "untested"
    assert "entities" not in SPEC
    assert device["pairing"]["security_mode"] == "app_layer"
    assert device["safety_advisory"]["severity"] in ("warning", "danger")


def test_credential_is_the_owners_user_id_and_is_described():
    methods = SPEC["device"]["setup"]["methods"]
    issued = {n for m in methods for n in (m.get("issues_credentials") or {})}
    assert issued == {"user_id"}
    token = COMMANDS["authenticate"]["parameters"]["auth_token"]
    assert token["source"] == "credential:user_id"
    assert "the owner's own EcoFlow account user ID, looked up once" in token["description"]


def test_mains_switching_commands_are_advanced_with_a_recovery():
    for name in ("v2_ac_output_on", "v2_ac_output_off", "v3_ac_output_on",
                 "v3_ac_output_off", "v3_power_off"):
        cmd = COMMANDS[name]
        assert cmd.get("advanced") is True, name
        assert "front panel" in cmd["advanced_reason"].lower(), name


def test_every_wire_command_is_reported():
    for name, cmd in COMMANDS.items():
        assert cmd["verification"] in ("reported", "hypothesis"), name


def test_firmware_update_block_marks_its_unknowns():
    feature = next(f for f in SPEC["features"] if f["type"] == "firmware_update")
    dfu = feature["dfu"]
    assert dfu["mechanisms"] == ["unknown"]
    assert dfu["image"]["signing"] == "unknown"
    assert dfu["enter"]["how"] == "unknown"
    assert dfu["recovery"]["interrupted"] == "unknown"


def test_key_table_is_not_carried():
    """The vendor's 65,280-byte table is a constant from the app; the spec
    describes its shape and indexing and must not embed it."""
    text = SPEC_PATH.read_text(encoding="utf-8")
    assert "key_table" in DETAILS["session"]
    longest = max(len(tok) for tok in text.replace('"', " ").split())
    assert longest < 600
