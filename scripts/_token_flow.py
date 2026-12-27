#!/usr/bin/env python3
# Copyright 2026 Pigs Can Fly Labs LLC
# SPDX-License-Identifier: Apache-2.0
"""Run a spec's ``token_flow``: the calls that turn an account sign-in into device credentials.

Nothing here is about one vendor. The calls, where each value in them comes from,
what counts as success and where the devices are in the reply all come from the
spec. docs/api/spec-format.md describes the format.

A flow carries somebody's account password. So a call is HTTPS or isn't made, a
redirect is not followed, and no error repeats what was sent.
"""

from __future__ import annotations

import http.client
import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlsplit

TIMEOUT = 20  # seconds for one call
LIMIT = 8 << 20  # bytes of a reply to read, far more than an account's devices take
MISSING = (KeyError, IndexError, TypeError, ValueError)  # what dig() raises
WORDS = ("errorDetails", "errorMessage", "reason", "message", "msg")  # where vendors say what went wrong


class FlowError(Exception):
    """Why a flow stopped, in words for a person.

    *meaning* is what the spec's ``outcomes`` call it, "unreachable" if there was no answer, or "".
    """

    def __init__(self, text: str, meaning: str = "") -> None:
        super().__init__(text)
        self.meaning = meaning


@dataclass(frozen=True)
class Found:
    """One device on the account."""

    id: str
    entry: dict = field(repr=False)  # all the vendor says about it
    credentials: dict[str, object] = field(repr=False)  # the spec's ``issues_credentials``, by name


def printable(text: str, limit: int = 200) -> str:
    """Text from somebody's server, without anything that could steer a terminal."""
    return "".join(c for c in text if c.isprintable())[:limit].strip()


def dig(body: object, path: str) -> object:
    """What a ``reply_path`` leads to: ``data.token``, ``list[0].id``, or ``data[].id`` for every one."""
    step = re.match(r"\.?(?:\[([^\]]*)\]|([^.\[\]]+))", path)
    if not step:
        return body
    index, name = step.groups()
    rest = path[step.end() :]
    if index == "":
        return [dig(item, rest) for item in body]
    key = name if index is None else index
    return dig(body[int(key) if isinstance(body, list) else key], rest)


# -------------------------------------------------------------------- one call


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args) -> None:
        return None


def https(method: str, url: str, headers: dict[str, str], body: bytes | None) -> tuple[int, object]:
    """Make one call. Returns the status and the JSON in the reply."""
    where = urlsplit(url)
    if where.scheme != "https" or not where.hostname:
        raise FlowError(f"{printable(url)} is not an https address, so nothing was sent to it")
    request = urllib.request.Request(url, body, headers, method=method)
    try:
        try:
            reply = urllib.request.build_opener(_NoRedirects).open(request, timeout=TIMEOUT)
        except urllib.error.HTTPError as err:
            reply = err  # a refusal, which has a body to read like any other reply
        with reply:
            status, data = reply.status, reply.read(LIMIT)
    except (OSError, http.client.HTTPException) as err:
        why = getattr(err, "reason", None) or err
        raise FlowError(f"could not reach {where.hostname} ({why})", "unreachable") from None
    try:
        return status, json.loads(data)
    except ValueError:
        raise FlowError(f"{where.hostname} answered HTTP {status}, but not in the way we know") from None


# -------------------------------------------------------------- what goes into it


class _Values:
    """Where the values in a call come from: what a person gave, and what earlier replies held."""

    def __init__(self, inputs: dict[str, str], seal: Callable[..., str] | None) -> None:
        self.input, self.seal = inputs, seal
        self.capture: dict[str, object] = {}

    def get(self, source: str, json_body: bool = False, seal_input: str = "") -> object:
        """The value a ``source`` names."""
        kind, _, name = source.partition(":")
        if kind == "literal":
            return _literal(name) if json_body else name
        if kind == "handshake":
            if not self.seal:
                raise FlowError(f"this sign-in needs encryption we don't have here ({name})")
            return self.seal(name, self.get(seal_input) if seal_input else None)
        have = {"input": self.input, "capture": self.capture}.get(kind, {})
        if name not in have:
            raise FlowError(f"the next step needs {name}, and no reply had it")
        return have[name]

    def fill(self, text: str) -> str:
        """Put values where a path has their ``{names}``."""
        kind = {name: "input" for name in self.input}
        return re.sub(r"\{(\w+)\}", lambda m: str(self.get(f"{kind.get(m[1], 'capture')}:{m[1]}")), text)

    def host(self, request: dict) -> str:
        """What goes before the path, for a path that doesn't bring its own host."""
        host = request.get("host") or {"source": "literal", "value": ""}
        if host["source"] == "capture":
            return str(self.get(f"capture:{host['capture']}"))
        if host["source"] == "region_table":
            region, table = self.get("input:region"), host["table"]
            named = (group["host"] for group in table.get("groups", []) if region in group["regions"])
            return next(named, table["default"])
        return host["value"]


def _literal(text: str) -> object:
    """A constant for a JSON body: ``0`` is the number, ``{}`` an empty object. Most are just text."""
    try:
        return json.loads(text)
    except ValueError:
        return text


def _call(request: dict, values: _Values) -> tuple[str, str, dict[str, str], bytes | None]:
    """One of the spec's ``requests``, ready to send."""
    url = values.host(request) + values.fill(request["path"])
    headers = {h["name"]: str(values.get(h["source"])) for h in request.get("headers", [])}
    if request["method"] == "GET":
        return "GET", url, headers, None
    form = request.get("encoding") == "form"
    body: dict = {}
    for item in request.get("body", []):
        try:
            value = values.get(item["source"], not form, item.get("seal_input", ""))
        except FlowError:
            if item.get("optional"):
                continue
            raise
        *parents, last = item["field"].split(".")
        into = body
        for name in parents:
            into = into.setdefault(name, {})
        into[last] = value
    headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
    return request["method"], url, headers, (urlencode(body) if form else json.dumps(body)).encode()


# ------------------------------------------------------------- what comes out of it


def _fits(rule: dict, status: int, reply: object) -> bool:
    """Whether a ``success`` or ``outcomes`` entry describes this reply."""
    if "reply_path" in rule:
        try:
            got = dig(reply, rule["reply_path"])
        except MISSING:
            return False
        if str(got) not in map(str, rule.get("in", [rule.get("equals")])):
            return False
    return status == rule.get("http_status", status)


def _refusal(request: dict, url: str, status: int, reply: object) -> FlowError:
    """What went wrong, in the vendor's own words if it gave any."""
    words = [reply[key] for key in WORDS if isinstance(reply, dict) and isinstance(reply.get(key), str)]
    said = next((text for word in words if (text := printable(word))), "")
    meaning = next((o["meaning"] for o in request.get("outcomes", []) if _fits(o, status, reply)), "")
    host = urlsplit(url).hostname
    return FlowError(f'{host} says "{said}"' if said else f"{host} refused, without a reason (HTTP {status})", meaning)


def _devices(result: dict, reply: object) -> list[tuple[str, dict]] | None:
    """The devices in a reply, each with its id. None if the reply has no place for them."""
    try:
        held = dig(reply, result.get("key_path", ""))
    except MISSING:
        return None
    if not isinstance(held, list if result["container"] == "list" else dict):
        return None
    if result["container"] == "single":
        return [("", held)]
    if result["container"] == "map":
        return [(id_, entry) for id_, entry in held.items() if isinstance(entry, dict)]
    return [(e[result["id_field"]], e) for e in held if isinstance(e, dict) and result["id_field"] in e]


def _credentials(method: dict, replies: dict[str, object], id_: str, entry: dict) -> dict[str, object]:
    """The values the spec says a device comes with, as far as the replies have them."""
    result = method["token_flow"]["result"]
    out: dict[str, object] = {}
    for name in result.get("per_device", []):
        issued = method["issues_credentials"][name]
        path, source, holder = issued["reply_path"], issued.get("request", result["from"]), entry
        if path == result.get("key_path"):
            out[name] = id_  # its key in the map is the credential
            continue
        try:
            if source != result["from"]:
                # In a list in another reply. Its order may differ, so go by the id.
                others = dig(replies[source], path.rpartition("[]")[0])
                holder = next(other for other in others if other[result["id_field"]] == id_)
            out[name] = holder[re.split(r"[.\[\]]+", path)[-1]]
        except (*MISSING, StopIteration):
            pass  # what this device lacks shouldn't cost you the others
    return out


def run(
    method: dict,
    inputs: dict[str, str],
    send: Callable[..., tuple[int, object]] = https,
    seal: Callable[..., str] | None = None,
) -> list[Found]:
    """Make a setup method's calls in order, and return the devices on the account.

    *send* makes one call. *seal* does the encryption that a ``handshake`` describes, given its
    name and the text to seal. The standard library can't, so a flow that has one needs it.
    """
    flow, result = method["token_flow"], method["token_flow"]["result"]
    values = _Values(inputs, seal)
    replies: dict[str, object] = {}
    devices: list[tuple[str, dict]] | None = []
    for request in flow["requests"]:
        verb, url, headers, body = _call(request, values)
        status, reply = send(verb, url, headers, body)
        if not _fits(request.get("success") or {"http_status": 200}, status, reply):
            raise _refusal(request, url, status, reply)
        for capture in request.get("captures", []):
            try:
                values.capture[capture["name"]] = dig(reply, values.fill(capture["reply_path"]))
            except MISSING:
                pass  # not every reply has every field, and the call that needs it says so
        if request["id"] == result["from"]:
            devices = _devices(result, reply)
            if devices is None:  # a refusal can come with a status of 200
                raise _refusal(request, url, status, reply)
        replies[request["id"]] = reply
    return [Found(id_, entry, _credentials(method, replies, id_, entry)) for id_, entry in devices]
