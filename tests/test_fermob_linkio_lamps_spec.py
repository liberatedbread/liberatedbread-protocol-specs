"""Rebuild the Fermob example frame: check byte, padding, then the AES mask."""

from functools import reduce
from operator import xor

from catalogue import catalogue
from test_ge_cync_ble_mesh_spec import aes128_encrypt


def test_turn_on_frame():
    spec = catalogue()["fermob-linkio-lamps"]
    vector = spec["protocol_details"]["test_vector"]
    messages = spec["services"][0]["characteristics"][0]["commands"]
    payload = bytes(60 if item == "{level}" else item for item in messages["turn_on"]["template"])
    padded = (payload + b"\x00").ljust(15, b"\xff")
    block = bytes([reduce(xor, padded)]) + padded
    mask = aes128_encrypt(
        bytes.fromhex(vector["private_key_hex"]), bytes.fromhex(vector["nonce_hex"])
    )
    assert mask.hex() == vector["mask_hex"]
    assert block.hex() == vector["turn_on_60_plain_block_hex"]
    fire, private_key, short_with_address = 0, 2, 2
    header = fire << 5 | private_key << 3 | short_with_address
    frame = bytes([header, vector["sequence"]]) + bytes.fromhex(vector["short_address_hex"])
    frame += bytes(a ^ b for a, b in zip(block, mask, strict=True))
    assert frame.hex() == vector["turn_on_60_frame_hex"]
