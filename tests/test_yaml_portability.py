"""A spec must mean the same thing to every YAML parser that reads it.

PyYAML reads an unquoted ``00e0`` as text. The app's parser follows YAML 1.2
and reads it as the number 0, so two short UUIDs became the same key and the
whole spec failed to load. The app's parser also ignores the ``<<`` merge key,
so a command that took its method and headers from an anchor lost them there.
"""

import re

import yaml
from _specs import DEVICES_DIR

EXPONENT = re.compile(r"[-+]?[0-9]+[eE][-+]?[0-9]+")


def ambiguous(text):
    return [
        (token.start_mark.line + 1, token.value)
        for token in yaml.scan(text, Loader=yaml.CSafeLoader)
        if isinstance(token, yaml.ScalarToken) and token.plain and EXPONENT.fullmatch(token.value)
    ]


def test_the_check_sees_an_unquoted_short_uuid():
    assert ambiguous("00e0: a\n'00e1': b\nc: 12e3\n") == [(1, "00e0"), (3, "12e3")]


def test_hex_that_looks_like_an_exponent_is_quoted():
    found = {
        path.name: hits
        for path in sorted(DEVICES_DIR.glob("*.yaml"))
        if re.search(r"[0-9][eE][-+]?[0-9]", text := path.read_text(encoding="utf-8")) and (hits := ambiguous(text))
    }
    assert not found, f"quote these values, or another parser reads a number: {found}"


def test_no_spec_uses_the_merge_key():
    found = [
        path.name
        for path in sorted(DEVICES_DIR.glob("*.yaml"))
        if re.search(r"(?m)(^|[{,-])\s*<<\s*:", path.read_text(encoding="utf-8"))
    ]
    assert not found, f"write the shared fields out in full, the app ignores `<<`: {found}"
