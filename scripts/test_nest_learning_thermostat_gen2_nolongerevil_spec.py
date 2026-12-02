"""Independent loopback conformance for the bounded Nest Gen 2/NLE v7 profile.

The host server and client calls are transcribed from the documentary spec with
only the standard library. PyYAML loads the spec and pytest runs the tests; no
NLE implementation, production helper, real thermostat or external network is
used. All serials, MACs, credentials, buckets and timestamps are synthetic.
"""

from __future__ import annotations

import base64
import copy
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "device-specs" / "devices" / "nest-learning-thermostat-gen2-nolongerevil.yaml"
FIXTURE_DIR = ROOT / "scripts" / "fixtures" / "nest-gen2-nolongerevil"
RECEIPT_KEYS = {"object_revision", "object_timestamp", "object_key"}
FORBIDDEN_VALUE_KEYS = {
    "target_temperature",
    "target_temperature_low",
    "target_temperature_high",
    "target_temperature_type",
    "target_change_pending",
    "fan_timer_timeout",
    "schedule_mode",
    "days",
}


@pytest.fixture(scope="module")
def spec() -> dict:
    return yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURE_DIR / f"{name}.json").read_text(encoding="utf-8"))


def serial_from_authorization(authorization: str | None) -> str | None:
    if not authorization or not authorization.startswith("Basic "):
        return None
    try:
        decoded = base64.b64decode(authorization[6:]).decode("utf-8")
        username, _password = decoded.split(":", 1)
    except (ValueError, UnicodeDecodeError):
        return None
    parts = username.split(".")
    serial = parts[1] if len(parts) > 1 and parts[1] else parts[0]
    serial = re.sub(r"[^A-Za-z0-9]", "", serial).upper()
    return serial if len(serial) >= 10 else None


def is_server_newer(server_timestamp: int, client_timestamp: int) -> bool:
    """Transcribe the spec's ordered timestamp-only decision, including zero/zero."""
    if client_timestamp == 0:
        return True
    if server_timestamp == 0:
        return False
    return server_timestamp > client_timestamp


def response_bucket(bucket: dict, include_value: bool = True) -> dict:
    """Insertion order is part of the subscribe wire contract."""
    result = {
        "object_revision": bucket["object_revision"],
        "object_timestamp": bucket["object_timestamp"],
        "object_key": bucket["object_key"],
    }
    if include_value:
        result["value"] = copy.deepcopy(bucket["value"])
    return result


def parse_put_body(body: dict) -> list[dict]:
    if isinstance(body.get("objects"), list):
        return body["objects"]
    objects = []
    metadata = {"object_key", "base_object_revision", "if_object_revision"}
    for key, member in body.items():
        if key == "session" or not isinstance(member, dict) or "object_key" not in member:
            continue
        value = {name: item for name, item in member.items() if name not in metadata}
        objects.append(
            {
                "object_key": member["object_key"],
                "base_object_revision": member.get("base_object_revision"),
                "if_object_revision": member.get("if_object_revision"),
                "value": value or None,
            }
        )
    return objects


class LoopbackHostState:
    def __init__(self) -> None:
        subscribe = load_fixture("subscribe")
        pairing = load_fixture("pairing")
        self.tiers = {
            pairing["paired_serial"]: "paired",
            pairing["pending_serial"]: "pending",
        }
        self.buckets = {
            pairing["paired_serial"]: copy.deepcopy(subscribe["server_state"]),
            pairing["pending_serial"]: {},
        }
        self.owner_buckets = copy.deepcopy(subscribe["owner_state"])
        self.entry_keys: dict[str, dict] = {}
        self.entry_forms: list[tuple[str, dict]] = []


class LoopbackNestHost(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, _format: str, *args: object) -> None:
        return

    @property
    def state(self) -> LoopbackHostState:
        return self.server.host_state

    def read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", "0"))
        return self.rfile.read(length) if length else b""

    def serial(self) -> str | None:
        return serial_from_authorization(self.headers.get("Authorization"))

    def tier(self, serial: str) -> str:
        return self.state.tiers.get(serial, "unknown")

    def send_json(self, status: int, payload: dict, extra_headers: dict | None = None) -> None:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-nl-service-timestamp", "1786051204000")
        self.send_header("X-nl-suspend-time-max", "300")
        if extra_headers:
            for name, value in extra_headers.items():
                self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def send_chunks(self, objects: list[dict]) -> None:
        body = json.dumps({"objects": objects}, separators=(",", ":")).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("X-nl-service-timestamp", "1786051204000")
        self.send_header("X-nl-suspend-time-max", "300")
        self.end_headers()
        if body:
            self.wfile.write(f"{len(body):X}\r\n".encode("ascii"))
            self.wfile.write(body + b"\r\n")
        self.wfile.write(b"0\r\n\r\n")
        self.close_connection = True

    def do_GET(self) -> None:
        if self.path == "/nest/passphrase":
            serial = self.serial()
            if not serial:
                self.send_json(400, {"error": "Device serial required"})
                return
            key = self.state.entry_keys.get(serial)
            if key is None:
                key = copy.deepcopy(load_fixture("pairing")["entry_key"]["response"])
                self.state.entry_keys[serial] = key
                if self.tier(serial) == "unknown":
                    self.state.tiers[serial] = "pending"
            self.send_json(200, key)
            return

        serial = None
        direct_prefix = "/nest/transport/device/"
        versioned_match = re.fullmatch(
            r"/nest/transport/[^/]+/device/device\.([A-Za-z0-9]+)", self.path
        )
        if self.path.startswith(direct_prefix):
            serial = self.path[len(direct_prefix) :].removeprefix("device.")
        elif versioned_match:
            serial = versioned_match.group(1)
        if serial:
            serial = serial.upper()
            buckets = self.state.buckets.get(serial, {})
            objects = [response_bucket(bucket, include_value=False) for bucket in buckets.values()]
            self.send_json(200, {"objects": objects})
            return
        self.send_json(404, {"error": "not found"})

    def do_POST(self) -> None:
        raw_body = self.read_body()
        if self.path == "/nest/entry":
            serial = self.serial()
            if not serial:
                self.send_json(400, {"error": "Device serial required"})
                return
            form = urllib.parse.parse_qs(raw_body.decode("utf-8"), keep_blank_values=True)
            flattened = {name: values[-1] for name, values in form.items()}
            self.state.entry_forms.append((serial, flattened))
            fixture = load_fixture("entry")
            origin = f"http://{self.headers['Host']}"
            response = {
                name: value.replace("{origin}", origin) if isinstance(value, str) else value
                for name, value in fixture["expected_response"].items()
            }
            self.send_json(200, response)
            return

        if self.path in {"/nest/transport", "/nest/transport/v7/subscribe"}:
            self.handle_subscribe(raw_body)
            return
        if self.path in {"/nest/transport/put", "/nest/transport/v7/put"}:
            self.handle_put(raw_body)
            return
        self.send_json(404, {"error": "not found"})

    def handle_subscribe(self, raw_body: bytes) -> None:
        serial = self.serial()
        if not serial:
            self.send_json(400, {"error": "Device serial required"})
            return
        if self.tier(serial) == "unknown":
            self.send_json(401, {"error": "Device not authorized. Complete pairing first."})
            return
        body = json.loads(raw_body)
        if self.tier(serial) == "pending":
            self.send_json(200, {"objects": []})
            return

        buckets = self.state.buckets.setdefault(serial, {})
        updates = []
        for descriptor in body.get("objects", []):
            bucket = buckets.get(descriptor.get("object_key"))
            if bucket is None:
                continue
            if is_server_newer(bucket["object_timestamp"], descriptor.get("object_timestamp", 0)):
                updates.append(response_bucket(bucket))

        requested_keys = {item.get("object_key") for item in body.get("objects", [])}
        for key, bucket in self.state.owner_buckets.items():
            if key not in requested_keys:
                updates.append(response_bucket(bucket))
                requested_keys.add(key)

        if body.get("chunked"):
            self.send_chunks(updates)
        else:
            self.send_json(200, {"objects": updates})

    def handle_put(self, raw_body: bytes) -> None:
        serial = self.serial()
        if not serial:
            self.send_json(400, {"error": "Device serial required"})
            return
        if self.tier(serial) == "unknown":
            self.send_json(401, {"error": "Device not authorized. Complete pairing first."})
            return
        if self.tier(serial) == "pending":
            self.send_json(200, {"objects": []})
            return

        fixture = load_fixture("put")
        body = json.loads(raw_body)
        buckets = self.state.buckets.setdefault(serial, {})
        receipts = []
        for incoming in parse_put_body(body):
            key = incoming.get("object_key")
            value = incoming.get("value")
            if not key or not value:
                continue
            current = buckets.get(key)
            current_revision = current["object_revision"] if current else 0
            if incoming.get("if_object_revision") is not None:
                if incoming["if_object_revision"] != current_revision:
                    if current:
                        receipts.append(response_bucket(current, include_value=False))
                    else:
                        receipts.append(
                            {
                                "object_revision": 0,
                                "object_timestamp": 0,
                                "object_key": key,
                            }
                        )
                    continue

            merged = {**(current["value"] if current else {}), **value}
            changed = current is None or merged != current["value"]
            revision = current_revision + 1 if changed else current_revision
            timestamp = (
                fixture["server_now"]
                if changed
                else current["object_timestamp"]
            )
            stored = {
                "object_revision": revision,
                "object_timestamp": timestamp,
                "object_key": key,
                "value": merged,
            }
            buckets[key] = stored
            receipts.append(response_bucket(stored, include_value=False))
        self.send_json(200, {"objects": receipts})


@contextmanager
def fake_nest_host():
    server = ThreadingHTTPServer(("127.0.0.1", 0), LoopbackNestHost)
    server.daemon_threads = True
    server.host_state = LoopbackHostState()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}", server
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()


def raw_request(
    base_url: str,
    method: str,
    path: str,
    serial: str | None = None,
    body: dict | None = None,
    form: dict | None = None,
) -> tuple[int, dict[str, str], bytes]:
    headers = {"X-nl-protocol-version": "1"}
    data = None
    if serial:
        credential = f"d.{serial}.loopback:synthetic-password-not-for-hardware"
        encoded = base64.b64encode(credential.encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {encoded}"
    if body is not None:
        data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    request = urllib.request.Request(base_url + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=2) as response:
            return response.status, dict(response.headers.items()), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers.items()), error.read()


def json_request(*args, **kwargs) -> tuple[int, dict[str, str], dict]:
    status, headers, raw = raw_request(*args, **kwargs)
    return status, headers, json.loads(raw.decode("utf-8"))


def small_put(serial: str) -> dict:
    return {
        "session": f"loopback-{serial[-4:]}",
        "objects": [
            {
                "object_key": f"device.{serial}",
                "value": {"current_humidity": 45, "battery_level": 3.9},
            }
        ],
    }


def small_subscribe(serial: str, chunked: bool = False) -> dict:
    return {"chunked": chunked, "session": f"loopback-{serial[-4:]}", "objects": []}


def test_entry_loopback_returns_explicit_port_urls_without_changing_model():
    fixture = load_fixture("entry")
    with fake_nest_host() as (base_url, server):
        status, _, response = json_request(
            base_url, "POST", "/nest/entry", fixture["serial"], form=fixture["request"]
        )
        assert status == 200
        expected = {
            key: value.replace("{origin}", base_url) if isinstance(value, str) else value
            for key, value in fixture["expected_response"].items()
        }
        assert response == expected
        for key, value in response.items():
            if key.endswith("_url") and value:
                parsed = urllib.parse.urlsplit(value)
                assert parsed.hostname == "127.0.0.1"
                assert parsed.port == server.server_address[1]
        assert response["software_update_url"] == ""
        serial, recorded_form = server.host_state.entry_forms[0]
        assert serial == fixture["serial"]
        assert recorded_form == fixture["request"]
        assert recorded_form["model"] == "Diamond-2.6"
        assert server.host_state.tiers.get(serial, "unknown") == "unknown"


def test_unknown_becomes_pending_by_stable_passphrase_polls():
    fixture = load_fixture("pairing")
    serial = fixture["unknown_serial"]
    with fake_nest_host() as (base_url, server):
        status, _, _ = json_request(
            base_url, "POST", "/nest/transport", serial, body=small_subscribe(serial)
        )
        assert status == fixture["tiers"]["unknown"]["subscribe_status"] == 401

        first_status, _, first = json_request(base_url, "GET", "/nest/passphrase", serial)
        second_status, _, second = json_request(base_url, "GET", "/nest/passphrase", serial)
        assert first_status == second_status == 200
        assert first == second == fixture["entry_key"]["response"]
        assert len(first["value"]) == 7 and first["value"].isalnum()
        assert isinstance(first["expires"], int) and not isinstance(first["expires"], bool)
        assert first["expires"] - fixture["entry_key"]["request_time"] >= 1_800_000
        assert server.host_state.tiers[serial] == "pending"

        status, _, restricted = json_request(
            base_url, "POST", "/nest/transport", serial, body=small_subscribe(serial)
        )
        assert status == 200 and restricted == {"objects": []}


def test_pairing_required_unknown_pending_and_paired_transport():
    fixture = load_fixture("pairing")
    with fake_nest_host() as (base_url, server):
        unknown = fixture["unknown_serial"]
        for path, body in (
            ("/nest/transport", small_subscribe(unknown)),
            ("/nest/transport/put", small_put(unknown)),
        ):
            status, _, _ = json_request(base_url, "POST", path, unknown, body=body)
            assert status == 401

        pending = fixture["pending_serial"]
        pending_before = copy.deepcopy(server.host_state.buckets[pending])
        status, _, response = json_request(
            base_url, "POST", "/nest/transport/put", pending, body=small_put(pending)
        )
        assert status == 200 and response == {"objects": []}
        assert server.host_state.buckets[pending] == pending_before
        status, _, response = json_request(
            base_url, "POST", "/nest/transport", pending, body=small_subscribe(pending)
        )
        assert status == 200 and response == {"objects": []}

        paired = fixture["paired_serial"]
        status, _, response = json_request(
            base_url, "POST", "/nest/transport", paired, body=small_subscribe(paired)
        )
        assert status == 200
        assert any(item["object_key"].startswith("user.") for item in response["objects"])
        status, _, response = json_request(
            base_url, "POST", "/nest/transport/put", paired, body=small_put(paired)
        )
        assert status == 200 and response["objects"]
        assert all(set(item) == RECEIPT_KEYS for item in response["objects"])


def test_paired_chunked_subscribe_preserves_order_and_timestamp_rules():
    fixture = load_fixture("subscribe")
    serial = fixture["serial"]
    with fake_nest_host() as (base_url, _):
        status, headers, raw = raw_request(
            base_url, "POST", "/nest/transport", serial, body=fixture["request"]
        )
        assert status == 200
        assert headers["Transfer-Encoding"] == "chunked"
        response = json.loads(raw)
        assert [item["object_key"] for item in response["objects"]] == fixture["expected_push_keys"]
        assert fixture["equal_timestamp_key_not_pushed"] not in {
            item["object_key"] for item in response["objects"]
        }
        for item in response["objects"]:
            assert list(item) == ["object_revision", "object_timestamp", "object_key", "value"]
            text = json.dumps(item, separators=(",", ":"))
            assert text.index('"object_revision"') < text.index('"object_timestamp"')
            assert text.index('"object_timestamp"') < text.index('"object_key"')
            assert set(item["value"]).isdisjoint(FORBIDDEN_VALUE_KEYS)


@pytest.mark.parametrize("case", load_fixture("subscribe")["sync_cases"], ids=lambda case: case["case"])
def test_timestamp_only_sync_zero_equal_and_ordering(case):
    assert is_server_newer(case["server_timestamp"], case["client_timestamp"]) is case["expected_push"]


def test_put_and_cas_conflict_receipts_never_echo_values_and_duplicates_are_stable():
    fixture = load_fixture("put")
    serial = fixture["serial"]
    with fake_nest_host() as (base_url, server):
        server.host_state.buckets[serial] = copy.deepcopy(fixture["server_state"])
        status, _, response = json_request(
            base_url, "POST", "/nest/transport/put", serial, body=fixture["request"]
        )
        assert status == 200
        assert response == {"objects": fixture["expected_receipts"]}
        assert all(set(item) == RECEIPT_KEYS for item in response["objects"])
        assert all("value" not in item for item in response["objects"])

        buckets = server.host_state.buckets[serial]
        assert buckets[f"device.{serial}"]["value"] == fixture["expected_stored_device_value"]
        assert buckets[f"shared.{serial}"]["value"] == fixture["expected_stored_shared_value"]
        first_receipts = copy.deepcopy(response["objects"])
        status, _, duplicate = json_request(
            base_url, "POST", "/nest/transport/put", serial, body=fixture["request"]
        )
        assert status == 200
        assert duplicate["objects"] == first_receipts
        assert buckets[f"device.{serial}"]["object_revision"] == 8
        assert buckets[f"device.{serial}"]["object_timestamp"] == fixture["server_now"]


def test_bucket_keyed_put_is_read_only_and_has_the_same_receipt_contract():
    fixture = load_fixture("put")
    serial = fixture["serial"]
    with fake_nest_host() as (base_url, server):
        server.host_state.buckets[serial] = copy.deepcopy(fixture["server_state"])
        body = {
            "session": "loopback-bucket-keyed",
            f"device.{serial}": {
                "object_key": f"device.{serial}",
                "base_object_revision": 7,
                "current_humidity": 48,
                "battery_level": 3.92,
            },
        }
        status, _, response = json_request(
            base_url, "POST", "/nest/transport/v7/put", serial, body=body
        )
        assert status == 200
        assert response["objects"] == [
            {
                "object_revision": 8,
                "object_timestamp": fixture["server_now"],
                "object_key": f"device.{serial}",
            }
        ]
        assert set(response["objects"][0]) == RECEIPT_KEYS
        assert server.host_state.buckets[serial][f"device.{serial}"]["value"] == {
            "current_humidity": 48,
            "battery_level": 3.92,
            "leaf": False,
        }


def test_metadata_get_and_nle_versioned_aliases_return_no_values():
    fixture = load_fixture("subscribe")
    serial = fixture["serial"]
    with fake_nest_host() as (base_url, _):
        for path in (
            f"/nest/transport/device/{serial}",
            f"/nest/transport/v7/device/device.{serial}",
        ):
            status, _, response = json_request(base_url, "GET", path, serial)
            assert status == 200
            assert response["objects"]
            assert all(set(item) == RECEIPT_KEYS for item in response["objects"])
            assert all("value" not in item for item in response["objects"])

        status, _, response = json_request(
            base_url,
            "POST",
            "/nest/transport/v7/subscribe",
            serial,
            body=small_subscribe(serial),
        )
        assert status == 200
        assert any(item["object_key"].startswith("user.") for item in response["objects"])


def test_spec_is_identify_only_and_preserves_all_evidence_boundaries(spec):
    assert spec["device"]["testing"]["status"] == "untested"
    assert spec["device"]["integration"] == "identify_only"
    assert spec["device"]["category"] == "climate"
    assert spec["device"]["pairing"]["required"] is True
    assert spec["device"]["pairing"]["security_mode"] == "app_layer"
    assert spec["device"]["safety_advisory"]["severity"] == "warning"
    assert "heating- or cooling-critical" in spec["device"]["safety_advisory"]["summary"]
    assert spec["local_access"]["status"] == "firmware_replacement"
    assert spec["cloud"]["required"] is False
    for absent in ("commands", "entities", "features", "protocol_handler"):
        assert absent not in spec
    assert {endpoint["method"] for endpoint in spec["http_endpoints"]} == {"GET", "POST"}

    details = spec["protocol_details"]
    assert details["routing"]["stock_transport_suffix"]["status"] == "unknown"
    assert details["routing"]["entry_model_field"]["status"] == "unresolved"
    assert details["pairing_enforcement"]["require_device_pairing"] is True
    tiers = details["pairing_enforcement"]["tiers"]
    assert tiers["unknown"]["subscribe"] == tiers["unknown"]["put"] == 401
    assert tiers["pending"]["state_merge"] is False
    assert tiers["pending"]["owner_pairing_buckets"] is False
    assert details["put_receipts"]["receipt_members_exactly"] == [
        "object_revision",
        "object_timestamp",
        "object_key",
    ]
    assert details["put_receipts"]["value_echo"] is False
    assert details["put_receipts"]["conflict_value_echo"] is False
    assert details["subscriptions"]["sync_algorithm"]["authority"].startswith("object_timestamp only")
    assert any("zero/zero" in rule for rule in details["subscriptions"]["sync_algorithm"].values() if isinstance(rule, str))
    unknowns = " ".join(spec["remaining_unknowns"])
    assert "Diamond-*" in unknowns and "Display-*" in unknowns
    assert "path suffix" in unknowns


def test_fixtures_use_only_invented_identifiers_and_read_only_values():
    serial_pattern = re.compile(r"02AA0EXAMPLE000[123]")
    for path in FIXTURE_DIR.glob("*.json"):
        fixture = json.loads(path.read_text(encoding="utf-8"))
        assert "synthetic" in fixture["description"].lower()
        serialized = json.dumps(fixture)
        for serial in re.findall(r"02AA0EXAMPLE\d{4}", serialized):
            assert serial_pattern.fullmatch(serial)
        assert "target_temperature" not in serialized
        assert "fan_timer_timeout" not in serialized
        assert "schedule_mode" not in serialized

        def check_values(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    if key == "value" and isinstance(value, dict):
                        assert set(value).isdisjoint(FORBIDDEN_VALUE_KEYS)
                    check_values(value)
            elif isinstance(node, list):
                for value in node:
                    check_values(value)

        check_values(fixture)

    entry = load_fixture("entry")
    assert entry["documentation_mac"] == "00:00:5E:00:53:01"
    assert entry["request"]["mac"] == "00005E005301"
    assert "Display-*" in entry["model_field_status"]


def test_gen2_manuals_support_links_and_fixture_receipt_vectors(spec):
    manuals = [item for item in spec["helpful_urls"] if item.get("kind") == "manual"]
    assert len(manuals) == 2
    for item in manuals:
        assert "2nd gen" in item["title"]
        assert "Gen 2" in item["description"]
        assert item["url"].startswith("https://")
    assert any(item.get("kind") == "vendor_support" for item in spec["helpful_urls"])

    put = load_fixture("put")
    assert put["expected_receipts"]
    for receipt in put["expected_receipts"]:
        assert set(receipt) == RECEIPT_KEYS
        assert "value" not in receipt
    sync_cases = load_fixture("subscribe")["sync_cases"]
    assert any(case["client_timestamp"] == 0 for case in sync_cases)
    assert any(
        case["client_timestamp"] == case["server_timestamp"] != 0
        for case in sync_cases
    )
