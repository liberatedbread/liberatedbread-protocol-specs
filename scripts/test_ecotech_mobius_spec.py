"""Independent offline checks for the EcoTech Mobius protocol spec.

The wire codec below is transcribed from the YAML using only the Python
standard library. It imports neither public Mobius implementations nor any
repository helper. PyYAML is used only to read the spec and pytest only to run
the checks. No BLE stack or aquarium hardware is contacted.
"""

from __future__ import annotations

import ipaddress
import struct
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "device-specs" / "devices" / "ecotech-mobius.yaml"

RX_DATA = "01ff0101-ba5e-f4ee-5ca1-eb1e5e4b1ce0"
RX_FINAL = "01ff0102-ba5e-f4ee-5ca1-eb1e5e4b1ce0"
TX_DATA = "01ff0103-ba5e-f4ee-5ca1-eb1e5e4b1ce0"
TX_FINAL = "01ff0104-ba5e-f4ee-5ca1-eb1e5e4b1ce0"


@pytest.fixture(scope="module")
def spec() -> dict:
    return yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def details(spec) -> dict:
    return spec["protocol_details"]


@pytest.fixture(scope="module")
def vectors(details) -> dict:
    return details["test_vectors"]


@pytest.fixture(scope="module")
def commands(spec) -> dict[str, dict]:
    return {
        name: command
        for service in spec["services"]
        for characteristic in service.get("characteristics", [])
        for name, command in characteristic.get("commands", {}).items()
    }


def crc16_ccitt_false(data: bytes) -> int:
    """protocol_details.frame.crc, expressed bitwise without lookup tables."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def checked_u8(name: str, value: int) -> int:
    if not 0 <= value <= 0xFF:
        raise ValueError(f"{name} does not fit u8")
    return value


def encode_get_attribute(
    attribute_id: int, index: int = 0, count: int = 1, *, wide: bool = False
) -> bytes:
    """protocol_details.attribute_codec.get request payload."""
    if wide:
        return struct.pack("<HHH", attribute_id, index, count)
    if count == 0xFFFF:
        count = 0xFF
    return struct.pack("<H", attribute_id) + bytes(
        [checked_u8("index", index), checked_u8("count", count)]
    )


def encode_set_attribute(
    attribute_id: int, values: list[bytes], index: int = 0, *, wide: bool = False
) -> bytes:
    """protocol_details.attribute_codec.set, including common-length padding."""
    if not values:
        raise ValueError("a Set needs at least one value")
    element_length = max(map(len, values))
    padded = [value + bytes(element_length - len(value)) for value in values]
    if wide:
        header = struct.pack("<HHHH", attribute_id, index, len(values), element_length)
    else:
        header = struct.pack("<H", attribute_id) + bytes(
            [
                checked_u8("index", index),
                checked_u8("count", len(values)),
                checked_u8("element length", element_length),
            ]
        )
    return header + b"".join(padded)


def build_frame(
    op_group: int, op_code: int, message_id: int, reserved: bytes, payload: bytes
) -> bytes:
    """protocol_details.frame.layout and CRC coverage."""
    if len(reserved) != 2:
        raise ValueError("reserved is exactly two bytes")
    body = struct.pack("<BBH2sH", op_group, op_code, message_id, reserved, len(payload))
    body += payload
    return b"\x02" + body + struct.pack("<H", crc16_ccitt_false(body))


def parse_frame(raw: bytes) -> dict:
    """Strict parser implementing protocol_details.frame.validation."""
    if len(raw) < 11 or raw[0] != 0x02:
        raise ValueError("bad magic or short frame")
    payload_length = struct.unpack_from("<H", raw, 7)[0]
    if len(raw) != payload_length + 11:
        raise ValueError("declared length does not match complete frame")
    payload_end = 9 + payload_length
    expected_crc = struct.unpack_from("<H", raw, payload_end)[0]
    if crc16_ccitt_false(raw[1:payload_end]) != expected_crc:
        raise ValueError("bad CRC")
    return {
        "op_group": raw[1],
        "op_code": raw[2],
        "message_id": struct.unpack_from("<H", raw, 3)[0],
        "reserved": raw[5:7],
        "payload": raw[9:payload_end],
    }


def make_reserved(group: int, instance: int = 0) -> bytes:
    """protocol_details.frame.reserved, with normal byte 1 flags left clear."""
    if not 0 <= group <= 63 or not 0 <= instance <= 3:
        raise ValueError("group or instance out of range")
    return bytes([(instance & 0x03) | (group << 2), 0])


def transmit_fragments(frame: bytes, fragment_size: int = 20) -> list[tuple[str, bytes]]:
    """protocol_details.gatt_fragmentation.send_steps."""
    if fragment_size < 1:
        raise ValueError("fragment size must be positive")
    chunks = [frame[offset : offset + fragment_size] for offset in range(0, len(frame), fragment_size)]
    return [
        (TX_FINAL if index == len(chunks) - 1 else TX_DATA, chunk)
        for index, chunk in enumerate(chunks)
    ]


def wrap_relay_request(target: bytes, token: int, inner_frame: bytes) -> bytes:
    """protocol_details.thread_coap_relay.request payload layout."""
    if len(target) != 16:
        raise ValueError("target must be one IPv6 address")
    return target[::-1] + struct.pack("<ihhB", token, 1, len(inner_frame), 0) + inner_frame


def generic_consumer_bytes(command: dict) -> bytes:
    """The current generic boundary: only value/template can emit bytes."""
    if "value" in command:
        return bytes(command["value"])
    if "template" in command:
        return bytes(item for item in command["template"] if isinstance(item, int))
    raise LookupError("documentary command has no generic executable byte sequence")


def test_crc_known_answer_and_storage_order(vectors):
    vector = vectors["crc_ccitt_false"]
    crc = crc16_ccitt_false(vector["input_ascii"].encode("ascii"))
    assert crc == vector["expected_crc"] == 0x29B1
    assert struct.pack("<H", crc) == bytes.fromhex(vector["expected_stored_le_hex"])
    assert crc16_ccitt_false(b"") == 0xFFFF


def test_exact_get_model_frame(vectors):
    vector = vectors["get_model"]
    payload = encode_get_attribute(vector["attribute_id"], vector["index"], vector["count"])
    assert payload == bytes.fromhex(vector["expected_payload_hex"])
    frame = build_frame(
        vector["op_group"],
        vector["op_code"],
        vector["message_id"],
        bytes.fromhex(vector["reserved_hex"]),
        payload,
    )
    assert frame == bytes.fromhex(vector["expected_frame_hex"])
    parsed = parse_frame(frame)
    assert parsed["op_group"] == 0xDE
    assert parsed["op_code"] == 0x17
    assert parsed["message_id"] == 2
    assert parsed["payload"] == payload


def test_exact_sanitized_captured_set_scene_frame(vectors):
    vector = vectors["captured_set_scene"]
    value = struct.pack("<HH", vector["scene_id"], vector["duration_seconds"])
    payload = encode_set_attribute(vector["attribute_id"], [value], vector["index"])
    assert payload == bytes.fromhex(vector["expected_payload_hex"])
    reserved = make_reserved(vector["group"])
    assert reserved == bytes.fromhex(vector["reserved_hex"])
    frame = build_frame(
        vector["op_group"],
        vector["op_code"],
        vector["message_id"],
        reserved,
        payload,
    )
    assert frame == bytes.fromhex(vector["expected_frame_hex"])
    parsed = parse_frame(frame)
    assert parsed["message_id"] == 12
    assert parsed["reserved"] == b"\x08\x00"
    assert parsed["payload"] == bytes.fromhex("91 01 00 01 04 01 00 00 00")
    assert "capture" in vector["provenance"].lower()
    assert "no serial" in vector["provenance"].lower()


def test_frame_parser_rejects_malformed_magic_length_crc_and_trailing_data(vectors):
    frame = bytes.fromhex(vectors["get_model"]["expected_frame_hex"])
    mutations = []
    mutations.append(bytes([0x03]) + frame[1:])
    mutations.append(frame[:7] + b"\x05\x00" + frame[9:])
    mutations.append(frame[:-1] + bytes([frame[-1] ^ 0x01]))
    mutations.append(frame[:-1])
    mutations.append(frame + b"\x00")
    for mutation in mutations:
        with pytest.raises(ValueError):
            parse_frame(mutation)


def test_twenty_byte_fragmentation_and_single_final_write(details, vectors):
    outer = bytes.fromhex(details["thread_coap_relay"]["synthetic_vector"]["expected_outer_frame_hex"])
    fragments = transmit_fragments(outer)
    assert [len(chunk) for _, chunk in fragments] == [20, 20, 11]
    assert [uuid for uuid, _ in fragments] == [TX_DATA, TX_DATA, TX_FINAL]
    assert b"".join(chunk for _, chunk in fragments) == outer

    get_model = bytes.fromhex(vectors["get_model"]["expected_frame_hex"])
    assert transmit_fragments(get_model) == [(TX_FINAL, get_model)]
    assert RX_DATA != TX_DATA and RX_FINAL != TX_FINAL


def test_attribute_codec_widths_padding_and_bounds():
    assert encode_get_attribute(4) == bytes.fromhex("04 00 00 01")
    assert encode_get_attribute(0x1234, 0x0201, 0x0302, wide=True) == bytes.fromhex(
        "34 12 01 02 02 03"
    )
    assert encode_get_attribute(4, 0, 0xFFFF) == bytes.fromhex("04 00 00 ff")
    with pytest.raises(ValueError):
        encode_get_attribute(4, 256, 1)

    padded = encode_set_attribute(104, [b"\x03", b"\x01\x00"])
    assert padded == bytes.fromhex("68 00 00 02 02 03 00 01 00")
    with pytest.raises(ValueError):
        encode_set_attribute(401, [b"\x00" * 256])


def test_synthetic_coap_relay_vector_and_outer_crc(details):
    vector = details["thread_coap_relay"]["synthetic_vector"]
    target = ipaddress.IPv6Address(vector["target_ipv6"]).packed
    inner = bytes.fromhex(vector["inner_frame_hex"])
    payload = wrap_relay_request(target, vector["token"], inner)
    assert payload == bytes.fromhex(vector["expected_payload_hex"])
    assert payload[:16] == target[::-1]
    assert struct.unpack_from("<i", payload, 16)[0] == vector["token"]
    assert struct.unpack_from("<h", payload, 20)[0] == 1
    assert struct.unpack_from("<h", payload, 22)[0] == len(inner)
    assert payload[24] == 0
    assert payload[25:] == inner

    outer = build_frame(0xDE, 0x19, vector["outer_message_id"], b"\x00\x00", payload)
    assert outer == bytes.fromhex(vector["expected_outer_frame_hex"])
    parsed = parse_frame(outer)
    assert parsed["payload"] == payload
    response_layout = details["thread_coap_relay"]["response"]["payload_layout"]
    assert response_layout[0]["order"] == "wire order; NOT reversed"
    assert details["thread_coap_relay"]["response"]["correlation"].startswith("Match token")


def test_generic_consumer_cannot_emit_documentary_commands(spec, commands):
    assert spec["device"]["integration"] == "identify_only"
    assert "protocol_handler" not in spec
    assert "entities" not in spec
    assert set(commands) == {
        "get_model",
        "start_scene",
        "all_off",
        "cancel_scene_resume_schedule",
        "set_clock",
        "restart_tank",
    }
    for name, command in commands.items():
        assert "value" not in command, name
        assert "template" not in command, name
        assert "locate" not in command, name
        with pytest.raises(LookupError, match="documentary command"):
            generic_consumer_bytes(command)


def test_every_tank_write_is_advanced_bounded_and_not_unattended(details, commands):
    write_names = {
        "start_scene",
        "all_off",
        "cancel_scene_resume_schedule",
        "set_clock",
        "restart_tank",
    }
    for name in write_names:
        command = commands[name]
        assert command["advanced"] is True, name
        assert command["advanced_reason"].strip(), name
        assert command["verification"] == "reported", name
        assert command["command_id"] == 0x18, name
    assert commands["get_model"].get("advanced", False) is False
    operations = details["logical_group_operations"]
    assert operations["all_off"]["attribute_id"] == 401
    assert operations["all_off"]["element_hex"] == "03 00 00 00"
    assert operations["set_clock"]["attribute_id"] == 201
    assert operations["set_clock"]["group"] == 1
    assert operations["restart_tank"]["attribute_id"] == 6
    assert operations["restart_tank"]["element_hex"] == "00"
    assert commands["start_scene"]["parameters"]["duration_seconds"]["max"] == 65535
    assert commands["set_clock"]["parameters"]["epoch"]["type"] == "uint32"

    limitations = details["consumer_limitations"]
    assert limitations["generic_commands"] is False
    assert limitations["generic_entities"] is False
    assert limitations["generic_light_controls"] is False
    assert limitations["discovery_writes"] is False
    assert limitations["automatic_actuation"] is False
    assert limitations["unattended_locate"] is False


def test_unknown_layouts_and_prefix_only_firmware_stay_out_of_control_surface(details, spec, commands):
    attribute_ids = {entry["id"] for entry in details["attribute_codec"]["attributes"]}
    assert 101 not in attribute_ids  # PhysicalValues
    assert 901 not in attribute_ids  # SupportedColorChannels
    assert 1500 not in attribute_ids  # Intensity
    assert "entities" not in spec
    assert not any("firmware" in name or "dfu" in name for name in commands)

    dfu = spec["features"][0]["dfu"]
    assert dfu["verification"] == "reported"
    assert dfu["enter"]["how"] == "unknown"
    assert "services" not in dfu
    assert "command" not in dfu["enter"]
    assert dfu["recovery"]["interrupted"] == "unknown"
