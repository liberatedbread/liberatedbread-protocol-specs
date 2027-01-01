# Copyright 2026 Pigs Can Fly Labs LLC
# SPDX-License-Identifier: Apache-2.0
"""Where the specs live and how to read them. Shared by scripts/ and tests/."""
from __future__ import annotations

import json
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
DEVICE_SPECS_DIR = REPO_ROOT / "device-specs"
DEVICES_DIR = DEVICE_SPECS_DIR / "devices"
SCHEMA_PATH = DEVICE_SPECS_DIR / "schema.json"

# libyaml's parser reads the catalogue about ten times faster than PyYAML's
# own. PyYAML wheels include it; a source build without libyaml may not.
class _Loader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
    """Rejects a key written twice in one mapping.

    PyYAML keeps the last one silently, so half of an edit can vanish while
    everything still validates.
    """

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key, _ in node.value:
            if (key.tag, key.value) in seen and isinstance(key, yaml.ScalarNode):
                raise yaml.constructor.ConstructorError(
                    None, None, f"duplicate key {key.value!r}", key.start_mark
                )
            if isinstance(key, yaml.ScalarNode):
                seen.add((key.tag, key.value))
        return super().construct_mapping(node, deep)


def load_yaml(path: Path) -> object:
    """Parse one YAML file, safely."""
    return yaml.load(path.read_text(encoding="utf-8"), Loader=_Loader)


def load_schema() -> dict:
    """Load and return the parsed device-spec JSON Schema."""
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def discover_specs() -> list[Path]:
    """Return every spec YAML under device-specs/, sorted by path.

    Covers the top level plus every subdirectory (``examples/``, ``devices/``,
    …). ``schema.json`` is not a YAML file so it is naturally excluded.
    """
    return sorted(p for p in DEVICE_SPECS_DIR.rglob("*") if p.suffix in {".yaml", ".yml"})


def load_specs(specs_dir: Path = DEVICES_DIR) -> dict[str, dict]:
    """Every device spec, parsed and keyed by filename stem."""
    return {path.stem: load_yaml(path) or {} for path in sorted(specs_dir.glob("*.yaml"))}


def find_model(number: str, stem: str, specs: dict[str, dict]) -> tuple[str | None, dict]:
    """The spec that covers a model number, and the model's entry in its ``variants``.

    *stem* is the spec that a scan matched. A model it doesn't cover may have answered
    just the same, so its entries can name other specs to look in. The longest
    ``model_prefix`` that fits is the most exact. A number that nobody lists gives
    ``(None, {})``.
    """

    def entries(name: str) -> list[dict]:
        return specs[name]["device"].get("variants") or []

    def prefix(entry: dict) -> str:
        return (entry.get("identification") or {}).get("model_prefix", "").lower()

    for name in dict.fromkeys([stem, *(entry["spec"] for entry in entries(stem) if "spec" in entry)]):
        fits = [entry for entry in entries(name) if prefix(entry) and number.lower().startswith(prefix(entry))]
        if fits:
            return name, max(fits, key=lambda entry: len(prefix(entry)))
    return None, {}


def local_access(spec: dict, entry: dict) -> dict:
    """What a model can do without its vendor: its entry's own answer, or else its spec's."""
    return entry.get("local_access") or spec.get("local_access") or {}
