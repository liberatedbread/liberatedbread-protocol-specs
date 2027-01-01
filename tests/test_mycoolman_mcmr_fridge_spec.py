"""myCOOLMAN command frame: layout and Modbus CRC, from the spec's own template."""

from pathlib import Path

import yaml

SPEC = yaml.safe_load(
    (Path(__file__).parents[1] / "device-specs/devices/mycoolman-mcmr-fridge.yaml").read_text()
)
COMMANDS = SPEC["services"][0]["characteristics"][0]["commands"]


def crc16(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def render(name, **values):
    command, out = COMMANDS[name], bytearray()
    for item in command["template"]:
        if isinstance(item, int):
            out.append(item)
            continue
        param = command["parameters"][item.strip("{}")]
        if param.get("auto") == "crc16_modbus":
            value = crc16(out[param["checksum_start"] :])
        else:
            value = values[item.strip("{}")]
        size = 2 if "16" in param["type"] else 1
        out += value.to_bytes(size, param.get("endianness", "little"), signed=value < 0)
    return bytes(out)


def test_sample_frame():
    sample = SPEC["protocol_details"]["sample"]
    frame = render("read_status", pin=int(sample["code"], 16))
    assert frame.hex() == sample["hex"]


def test_every_command_is_eight_bytes():
    for name in COMMANDS:
        frame = render(name, pin=0x123, temperature=-5)
        assert len(frame) == 8 and frame[0] == 0xAA and frame[-1] == 0x55, name
    assert render("set_temperature", pin=0x123, temperature=-5)[2] == 0xFB
