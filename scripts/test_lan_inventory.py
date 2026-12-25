# Copyright 2026 Pigs Can Fly Labs LLC
# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/_lan_inventory.py: who is on the network, and what they are.

Two mistakes matter here. Missing a sleeping robot means it is never offered for
blocking; calling a laptop a robot means someone blocks their laptop. The probes
run against small fakes on loopback, so nothing leaves the machine.
"""

from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import _lan_discovery
import _lan_inventory as lan
from generate_blocklists import load_specs

ROBOT, LAPTOP, TV = "80:a5:89:00:00:01", "80:a5:89:00:00:03", "02:00:00:00:00:02"


@pytest.fixture(scope="module")
def specs() -> dict[str, dict]:
    return load_specs()


def _spec(**identification) -> dict:
    return {"device": {"name": "Thing", "identification": identification}}


# ----------------------------------------------------------- reading the router


@pytest.mark.parametrize("text", [
    f"1766700000 {ROBOT} 192.168.1.50 Roomba-3192 01:{ROBOT}\nduid 00:01:00:01\n",
    '0 D  address=192.168.1.50 mac-address=80:A5:89:00:00:01 client-id=1:80:a5:89:0:0:1 '
    'server=defconf status=bound active-address=192.168.1.50 host-name="Roomba-3192"\n',
])  # fmt: skip
def test_both_lease_formats_give_the_same_device(text):
    (dev,) = lan.parse_leases(text)
    assert (dev.mac, dev.ip, dev.hostname) == (ROBOT, "192.168.1.50", "Roomba-3192")


@pytest.mark.parametrize("old, new", [("never", "3m"), ("29m58s", "4s"), ("1d2h", "9h30m"), ("1w", "6d23h")])
def test_a_device_that_moved_is_listed_where_it_is_now(specs, old, new):
    """MikroTik still lists its lease on the old network, as in use until it runs out."""
    text = (
        f"0   address=192.168.1.50 mac-address=80:A5:89:00:00:01 server=main status=bound last-seen={old} "
        "active-address=192.168.1.50 host-name=Roomba-3192000000000001\n"
        f"1 D address=192.168.1.51 mac-address=80:A5:89:00:00:01 server=iot status=bound last-seen={new} "
        "active-address=192.168.1.51 host-name=Roomba-3192000000000001\n"
    )
    (robot,) = lan.inventory(lan.parse_leases(text), [], [], specs)
    assert (robot.ip, robot.spec) == ("192.168.1.51", "irobot-roomba")


@pytest.mark.parametrize("line", [
    f"192.168.1.50 dev br0 lladdr {ROBOT} STALE",
    "? (192.168.1.50) at 80:a5:89:0:0:1 on en0 ifscope [ethernet]",
    "  192.168.1.50          80-a5-89-00-00-01     dynamic",
])  # fmt: skip
def test_the_arp_table_is_read_on_every_system(line):
    broadcast = "? (192.168.1.255) at ff:ff:ff:ff:ff:ff on en0\n192.168.1.9 dev br0 FAILED\n"
    assert [(d.mac, d.ip) for d in lan.parse_neighbours(broadcast + line)] == [(ROBOT, "192.168.1.50")]


@pytest.mark.parametrize("text, want", [
    ("default via 192.168.1.1 dev wlan0 proto dhcp\n192.168.1.0/24 dev wlan0", "192.168.1.1"),
    ("Destination  Gateway  Flags\ndefault      192.168.1.1   UGScg  en0", "192.168.1.1"),
    ("     0.0.0.0     0.0.0.0    192.168.1.1    192.168.1.20     25", "192.168.1.1"),
    ("192.168.1.0/24 dev eth0 scope link", ""),
])  # fmt: skip
def test_the_gateway_is_found_on_every_system(text, want):
    assert lan.parse_gateway(text) == want


def test_a_hostile_name_cannot_carry_escapes_or_quotes():
    assert lan.clean('\x1b[2JTV"; /system reset #') == "2JTV system reset"


# ---------------------------------------------------------- which spec is this?


@pytest.mark.parametrize("name, stem", [
    ("Roomba-3192000000000001", "irobot-roomba"),
    ("iRobot-3192000000000001", "irobot-roomba"),
    ("roborock-vacuum-a15", "roborock-local"),
    ("my-roomba-dashboard", None),
    ("", None),
])  # fmt: skip
def test_a_sleeping_device_is_recognised_by_its_lease_alone(specs, name, stem):
    """A docked Roomba answers no probe. The name in the lease list is all there is."""
    (dev,) = lan.inventory([lan.Device(LAPTOP, "192.168.1.50", name)], [], [], specs)
    assert dev.spec == stem


def test_a_shared_radio_chip_is_a_hint_and_never_a_verdict(specs):
    """AzureWave's chips are in robots and in laptops, so the prefix must not decide."""
    (dev,) = lan.inventory([lan.Device(LAPTOP, "192.168.1.20", "my-laptop")], [], [], specs)
    assert dev.spec is None
    assert "irobot-roomba" in {m.spec for m in dev.matches}
    assert dev.vendor.startswith("AzureWave")


def test_every_dhcp_name_points_at_one_spec(specs):
    owner: dict[str, str] = {}
    for stem, spec in specs.items():
        for name in lan._ident(spec).get("dhcp_hostnames", []):
            assert name not in owner, f"{name} is claimed by {owner[name]} and {stem}"
            owner[name] = stem
    assert owner["roomba-*"] == "irobot-roomba"


def test_the_two_views_are_joined_and_protected_devices_marked(specs):
    leases = [lan.Device(ROBOT, "192.168.1.50", "Roomba-1"), lan.Device(TV, "192.168.1.51", "tv")]
    seen = [lan.Device(TV, "192.168.1.51"), lan.Device(LAPTOP, "192.168.1.1")]
    answers = [
        lan.Answer("192.168.1.51", lan.HOME_ASSISTANT, "", lan.BY_SERVICE),
        lan.Answer("192.168.1.99", "lg-webos", "a reply from nobody we know", lan.BY_PROBE),
    ]
    found = lan.inventory(leases, seen, answers, specs, {"192.168.1.1": "the router"})
    assert [(d.ip, d.protected) for d in found] == [
        ("192.168.1.50", ""),  # recognised ones come first
        ("192.168.1.1", "the router"),
        ("192.168.1.51", "Home Assistant"),
    ]


# ------------------------------------------------------------------ live probes


def test_a_roomba_reply_is_told_from_mikrotiks_on_the_same_port(specs):
    asks = dict(lan.udp_probes(specs)[5678])
    robot = {"ver": "3", "hostname": "Roomba-3192000000000000", "robotname": "Robot", "ip": "192.168.1.50"}
    assert lan.reply_fits(asks["irobot-roomba"], json.dumps(robot).encode()) is True
    mndp = b"\x00\x00\x00\x01\x00\x01\x00\x06\xaa\xbb\xcc\xdd\xee\xff\x00\x05\x00\x04core"
    assert lan.reply_fits(asks["irobot-roomba"], mndp) is False


@pytest.mark.parametrize("port, reply, sure", [
    (48899, b"192.0.2.40,001122334455,AK001-ZJ2145", {"magic-home-zengge-wifi"}),
    (48899, b"192.0.2.41,34EAE7AABBCC,HF-LPB130", {"limitlessled-milight-bridge"}),
    (48899, b"192.0.2.42,34EAE7AABBCC,", set()),  # an old Mi-Light bridge, or some other maker's module
    (31415, b"(Bedroom;DEVICE;ID;20:F8:5E:AA:BB:CC;FAN,HAIKU,SERIES)", {"big-ass-fans-senseme"}),
    (31415, b"<ALL;DEVICE;ID;GET>", set()),  # the question, from someone else's phone
    (31415, b"", set()),
    (10008, b'[{"command":"iam","address":"192.0.2.43:4321","model":"lumi.gateway"}]', {"aqara-hub"}),
    (10008, b"[]", set()),
])  # fmt: skip
def test_a_reply_is_read_the_way_its_spec_describes_it(specs, port, reply, sure):
    assert {stem for stem, udp in lan.udp_probes(specs)[port] if lan.reply_fits(udp, reply)} == sure


def test_a_probe_can_say_where_to_answer():
    """An Aqara hub replies to the address and port written inside the question."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as hub:
        hub.bind(("127.0.0.1", 0))

        def answer() -> None:
            asked = json.loads(hub.recvfrom(200)[0])
            hub.sendto(b'[{"command": "iam"}]', (asked["address"], int(asked["port"])))

        thread = threading.Thread(target=answer, daemon=True)
        thread.start()
        ask = {
            "port": hub.getsockname()[1],
            "probe_template": '{"address":"{local_ip}","port":"{listen_port}"}',
            "response_format": "json",
            "response_match": [{"source": "json:[0].command", "match": "exact", "value": "iam"}],
        }
        # By name, because a reply from our own address would be our own echo.
        got = lan.udp_answers(0, [("hub", ask)], 0.3, me="localhost", to="127.0.0.1")
        thread.join(1)
    assert [(a.spec, a.rank) for a in got] == [("hub", lan.BY_PROBE)]


def test_a_udp_probe_is_sent_and_its_reply_sorted():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as device:
        device.bind(("127.0.0.1", 0))

        def answer() -> None:
            data, who = device.recvfrom(100)
            device.sendto(b'{"model": "X1"}' if data == b"who" else b"{}", who)

        thread = threading.Thread(target=answer, daemon=True)
        thread.start()
        ask = {"port": device.getsockname()[1], "probe_hex": b"who".hex(), "response_format": "json"}
        mine = ask | {"identity_mapping": {"stable_keys": [{"source": "json:model"}]}}
        other = ask | {"identity_mapping": {"stable_keys": [{"source": "json:serial"}]}}
        got = lan.udp_answers(0, [("mine", mine), ("other", other)], 0.3, me="", to="127.0.0.1")
        thread.join(1)
    assert {a.spec for a in got} == {"mine"}


class _Descriptor(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - the name http.server calls
        body = b"<root><device><manufacturer>Hisense</manufacturer></device></root>"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:
        pass


def test_a_shared_ssdp_type_needs_the_description_to_agree():
    shared = "urn:schemas-upnp-org:device:MediaRenderer:1"
    assert shared in lan.shared_types()
    rule = {"field": "manufacturer", "match": "exact"}
    specs = {
        "right": _spec(ssdp_search_targets=[shared], ssdp_match=[rule | {"value": "Hisense"}]),
        "wrong": _spec(ssdp_search_targets=[shared], ssdp_match=[rule | {"value": "Sony"}]),
        "bare": _spec(ssdp_search_targets=[shared]),
        "own": _spec(ssdp_search_targets=["urn:example:own:1"]),
    }
    web = HTTPServer(("127.0.0.1", 0), _Descriptor)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tv:
        tv.bind(("127.0.0.1", 0))

        def answer() -> None:
            for _ in range(2):
                data, who = tv.recvfrom(1000)
                target = lan._headers(data)["st"]
                where = f"http://127.0.0.1:{web.server_port}/d.xml"
                tv.sendto(f"HTTP/1.1 200 OK\r\nLOCATION: {where}\r\nST: {target}\r\n\r\n".encode(), who)

        threading.Thread(target=answer, daemon=True).start()
        got = lan.ssdp_answers(specs, 0.5, to=tv.getsockname())
    web.shutdown()
    web.server_close()
    assert {(a.spec, a.rank) for a in got} == {("right", lan.BY_SHARED_SERVICE), ("own", lan.BY_SERVICE)}


def test_a_description_is_only_fetched_from_the_device_that_replied():
    assert lan._description("http://192.0.2.7/d.xml", "192.168.1.50") == {}
    assert lan._description("file:///etc/passwd", "192.168.1.50") == {}


def test_mdns_wants_proof_for_a_shared_type(monkeypatch):
    hap, own = "_hap._tcp.local.", "_own._tcp.local."
    assert hap in lan.shared_types()
    specs = {
        "bare": _spec(mdns_service_type=hap),
        "exact": _spec(mdns_service_type=hap, mdns_txt_match=[{"key": "md", "value": "Lamp"}]),
        "own": _spec(mdns_service_type=own),
        "own-pro": _spec(mdns_service_type=own, mdns_txt_match=[{"key": "tier", "match": "present"}]),
    }

    def heard(types, _seconds):
        assert {hap, own, lan.HOME_ASSISTANT} == set(types)
        rec = _lan_discovery.ServiceRecord
        return [
            rec(service_type=hap, address="1", txt={"md": "Lamp"}),
            rec(service_type=hap, address="2", txt={"md": "Someone else's"}),
            rec(service_type=own, address="3"),
            rec(service_type=own, address="4", txt={"tier": "pro"}),
            rec(service_type=lan.HOME_ASSISTANT, address="5"),
        ]

    monkeypatch.setattr(_lan_discovery, "browse_mdns", heard)
    got = {(a.ip, a.spec) for a in lan.mdns_answers(specs, 0)}
    assert got == {("1", "exact"), ("3", "own"), ("4", "own-pro"), ("5", lan.HOME_ASSISTANT)}


def test_one_failing_probe_does_not_stop_the_others(monkeypatch):
    def broken(*_args):
        raise OSError("no such network")

    monkeypatch.setattr(lan, "ssdp_answers", broken)
    monkeypatch.setattr(lan, "mdns_answers", lambda *_a: [lan.Answer("1", "x", "", 4)])
    monkeypatch.setattr(lan.importlib.util, "find_spec", lambda _name: True)
    said: list[str] = []
    assert [a.spec for a in lan.probe({}, 0, said.append)] == ["x"]
    assert said == ["SSDP probe failed: no such network"]
