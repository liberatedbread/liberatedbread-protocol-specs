"""Offline RBR20 2.7.6.6 session-model conformance; no device traffic.

The fingerprint parser, session table and 401 recovery below are independent
transcriptions of the YAML, not imports of a project client. Every credential,
MAC and token is synthetic. No token construction or signature path is tested:
acceptance requires a live entry in the modeled router session table.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "device-specs/devices/netgear-orbi-rbr20.yaml"
SPEC = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
DETAILS = SPEC["protocol_details"]
FINGERPRINT = DETAILS["fingerprint"]
SESSION = DETAILS["local_session"]
VECTORS = SESSION["test_vectors"]


def parse_currentsetting(body: str) -> dict[str, str]:
    """Transcribe protocol_details.fingerprint.parsing strictly."""
    if "<" in body or ">" in body:
        raise ValueError("HTML is not a currentsetting fingerprint")
    records: dict[str, str] = {}
    for raw_line in body.splitlines():
        line = raw_line.rstrip("\r")
        if not line.strip():
            continue
        key, separator, value = line.partition("=")
        if not separator or not key or not value:
            raise ValueError("malformed currentsetting record")
        if key in records:
            raise ValueError("duplicate currentsetting key")
        records[key] = value
    return records


def fingerprint_matches(body: str) -> bool:
    try:
        records = parse_currentsetting(body)
    except ValueError:
        return False
    required = FINGERPRINT["required_fields"]
    return all(records.get(key) == value for key, value in required.items())


def build_login_envelope(username: str, password: str) -> str:
    """Transcribe local_session.request_envelope with XML escaping."""
    envelope = SESSION["request_envelope"]
    assert envelope["argument_order"] == ["Username", "Password"]
    return envelope["template"].format(
        username=escape(username),
        password=escape(password),
    )


@dataclass
class SessionEntry:
    client_mac: str
    token: str
    idle_deadline: int
    absolute_deadline: int
    valid: bool = True


class SessionTable:
    """Independent model of local_session.acceptance/lifetime/reboot."""

    def __init__(self) -> None:
        self.entries: list[SessionEntry] = []
        self.idle_seconds = SESSION["lifetime"]["sliding_idle_seconds"]
        self.absolute_seconds = SESSION["lifetime"]["absolute_seconds"]

    def login(self, client_mac: str, token: str, uptime: int) -> SessionEntry:
        entry = SessionEntry(
            client_mac=client_mac,
            token=token,
            idle_deadline=uptime + self.idle_seconds,
            absolute_deadline=uptime + self.absolute_seconds,
        )
        self.entries = [
            existing
            for existing in self.entries
            if existing.client_mac.casefold() != client_mac.casefold()
        ]
        self.entries.append(entry)
        return entry

    def request(self, client_mac: str, token: str, uptime: int) -> bool:
        for entry in self.entries:
            if uptime > entry.idle_deadline or uptime > entry.absolute_deadline:
                entry.valid = False
        for entry in self.entries:
            if not entry.valid or entry.client_mac.casefold() != client_mac.casefold():
                continue
            if entry.token != token:
                continue
            entry.idle_deadline = uptime + self.idle_seconds
            return True
        return False

    def reboot(self) -> None:
        self.entries.clear()


class Http401(Exception):
    pass


def request_with_401_reauthentication(send, reauthenticate) -> str:
    """One login and one retry, per local_session.reauthentication."""
    try:
        return send()
    except Http401:
        reauthenticate()
        return send()


def test_exact_scope_and_evidence_boundary():
    device = SPEC["device"]
    assert device["model"] == "RBR20"
    assert "variants" not in device
    assert device["integration"] == "identify_only"
    assert device["testing"]["status"] == "untested"
    assert device["discovery"]["static_ip_required"] is True
    assert "methods" not in device["discovery"]
    assert device["identification"]["default_port"] == 443
    assert device["identification"]["default_scheme"] == "https"
    assert FINGERPRINT["verification"] == "reported"
    assert SESSION["verification"] == "reported"


def test_spec_fingerprint_example_is_valid_with_lf_and_crlf():
    example = FINGERPRINT["example"]
    assert fingerprint_matches(example)
    assert fingerprint_matches(example.replace("\n", "\r\n"))
    with_extra_fields = (
        "InternetConnectionStatus=example-status\n"
        + example
        + "RegionTag=example-region\n"
    )
    assert fingerprint_matches(with_extra_fields)


@pytest.mark.parametrize(
    ("model", "firmware", "login_method"),
    [
        ("RBR750", "V2.7.6.6", "2.0"),
        ("RAX50", "V2.7.6.6", "2.0"),
        ("RBS20", "V2.7.6.6", "2.0"),
        ("RBR20X", "V2.7.6.6", "2.0"),
        ("RBR20", "V2.7.3.22", "2.0"),
        ("RBR20", "V2.7.6.60", "2.0"),
        ("RBR20", "2.7.6.6", "2.0"),
        ("RBR20", "V2.7.6.6", "3.0"),
    ],
)
def test_wrong_model_firmware_or_login_method_is_rejected(model, firmware, login_method):
    body = (
        f"Model={model}\nFirmware={firmware}\nSOAPVersion=3.76\n"
        f"LoginMethod={login_method}\nSOAP_HTTPs_Port=443\n"
    )
    assert not fingerprint_matches(body)


@pytest.mark.parametrize(
    "body",
    [
        "Model=RBR20\nSOAPVersion=3.76\nLoginMethod=2.0\nSOAP_HTTPs_Port=443\n",
        "<html><body>Model=RBR20</body></html>",
        "Model=RBR20\nModel=RBR20\nFirmware=V2.7.6.6\nSOAPVersion=3.76\nLoginMethod=2.0\nSOAP_HTTPs_Port=443\n",
        "Model:RBR20\nFirmware=V2.7.6.6\nSOAPVersion=3.76\nLoginMethod=2.0\nSOAP_HTTPs_Port=443\n",
        "Model=\nFirmware=V2.7.6.6\nSOAPVersion=3.76\nLoginMethod=2.0\nSOAP_HTTPs_Port=443\n",
    ],
)
def test_malformed_missing_duplicate_or_html_fingerprint_is_rejected(body):
    assert not fingerprint_matches(body)


def test_login_path_action_and_envelope_match_direct_evidence():
    transport = SESSION["transport"]
    assert transport["scheme"] == "https"
    assert transport["port"] == 443
    assert transport["method"] == "POST"
    assert transport["path"] == "/soap/server_sa/"
    assert transport["soap_action_header"] == "SOAPAction"
    assert transport["soap_action"] == (
        "urn:NETGEAR-ROUTER:service:DeviceConfig:1#SOAPLogin"
    )

    body = build_login_envelope("admin", "synthetic-password-not-for-hardware")
    endpoint = next(
        item for item in SPEC["http_endpoints"] if item["path"] == transport["path"]
    )
    assert body == endpoint["request_body"]["example"].strip()
    root = ET.fromstring(body)
    envelope_ns = "http://schemas.xmlsoap.org/soap/envelope/"
    service_ns = "urn:NETGEAR-ROUTER:service:DeviceConfig:1"
    header = root.find(f"{{{envelope_ns}}}Header")
    assert header is not None
    assert header.findtext("SessionId") == "A7D88AE69687E58D9A0"
    method = root.find(f".//{{{service_ns}}}SOAPLogin")
    assert method is not None
    assert [child.tag.rsplit("}", 1)[-1] for child in method] == [
        "Username",
        "Password",
    ]
    assert method.findtext("Username") == "admin"
    assert method.findtext("Password") == (
        "synthetic-password-not-for-hardware"
    )


def test_login_envelope_escapes_synthetic_credential_characters():
    body = build_login_envelope("admin&example", "not<real>\"password")
    root = ET.fromstring(body)
    service_ns = "urn:NETGEAR-ROUTER:service:DeviceConfig:1"
    method = root.find(f".//{{{service_ns}}}SOAPLogin")
    assert method is not None
    assert method.findtext("Username") == "admin&example"
    assert method.findtext("Password") == "not<real>\"password"


def test_idle_deadline_slides_and_exact_boundary_matches_static_comparison():
    table = SessionTable()
    mac = VECTORS["client_mac"]
    token = VECTORS["minted_token"]
    table.login(mac, token, 100)
    assert not table.request(mac, token, 401)

    table.login(mac, token, 100)
    assert table.request(mac, token, 400)
    entry = table.entries[0]
    assert entry.idle_deadline == 700
    assert entry.absolute_deadline == 3700
    assert table.request(mac, token, 700)
    assert entry.idle_deadline == 1000
    assert not table.request(mac, token, 1001)


def test_absolute_deadline_does_not_slide_with_activity():
    table = SessionTable()
    mac = VECTORS["client_mac"]
    token = VECTORS["minted_token"]
    entry = table.login(mac, token, 100)
    for uptime in range(400, 3701, 300):
        assert table.request(mac, token, uptime)
        assert entry.absolute_deadline == 3700
    assert entry.idle_deadline == 4000
    assert not table.request(mac, token, 3701)


def test_reboot_discards_session_even_when_old_deadline_would_be_future():
    table = SessionTable()
    mac = VECTORS["client_mac"]
    old_token = VECTORS["minted_token"]
    table.login(mac, old_token, 100)
    table.reboot()
    assert not table.request(mac, old_token, 10)

    replacement = VECTORS["replacement_token"]
    table.login(mac, replacement, 10)
    assert not table.request(mac, old_token, 11)
    assert table.request(mac, replacement, 11)


def test_exact_router_session_is_required_not_a_standalone_token():
    table = SessionTable()
    mac = VECTORS["client_mac"]
    token = VECTORS["minted_token"]
    table.login(mac, token, 100)

    assert not table.request(mac, VECTORS["standalone_token"], 101)
    assert not table.request(VECTORS["other_client_mac"], token, 101)
    assert not table.request(mac, token.upper(), 101)
    assert table.request(mac.lower(), token, 101)


def test_401_reauthenticates_once_and_replaces_session():
    table = SessionTable()
    mac = VECTORS["client_mac"]
    old_token = VECTORS["minted_token"]
    replacement = VECTORS["replacement_token"]
    table.login(mac, old_token, 100)
    state = {"cookie": old_token, "uptime": 350, "logins": 0}
    events: list[str] = []

    def reauthenticate():
        state["logins"] += 1
        state["cookie"] = replacement
        table.login(mac, replacement, state["uptime"])
        events.append("login")

    def send():
        events.append("send")
        if not table.request(mac, state["cookie"], state["uptime"]):
            raise Http401
        return "accepted"

    state["cookie"] = VECTORS["standalone_token"]
    assert request_with_401_reauthentication(send, reauthenticate) == "accepted"
    assert state["logins"] == 1
    assert events == ["send", "login", "send"]
    assert not table.request(mac, old_token, 351)


def test_second_401_stops_instead_of_looping_reauthentication():
    state = {"logins": 0}

    def reauthenticate():
        state["logins"] += 1

    def send():
        raise Http401

    with pytest.raises(Http401):
        request_with_401_reauthentication(send, reauthenticate)
    assert state["logins"] == 1


def test_no_recovery_reset_or_token_construction_surface_is_published():
    text = SPEC_PATH.read_text(encoding="utf-8")
    for operation in (
        "RecoverAdminPassword",
        "ResetAdminPassword",
        "UpdateAdminPassword",
        "UpdateSecurityQAHashed",
        "SOAPQueryAccessToken",
        "SOAPSecurityQAVerifyAns",
    ):
        assert operation not in text
    for key in ("hmac", "signing_key", "token_algorithm", "jwt_signature"):
        assert key not in text.lower()
    assert SESSION["cookie"]["name"] == "jwt_local"
    assert SESSION["acceptance"]["standalone_tokens"]
    assert SESSION["reauthentication"]["trigger_status"] == 401
    assert SESSION["reauthentication"]["retry_limit"] == 1
    assert SESSION["reboot"]["session_survival"] is False
