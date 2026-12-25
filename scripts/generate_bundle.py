#!/usr/bin/env python3
# Copyright 2026 Pigs Can Fly Labs LLC
# SPDX-License-Identifier: Apache-2.0
"""Build the weekly spec bundle: every device spec in one compressed file.

An OPTIONAL shortcut for the mobile app's remote pull. The raw YAML on main and
the pack.json that lists it stay the source of truth, uncompressed; this saves
the app one request per spec. A client that finds no bundle, a stale one or a
broken one fetches the raw files instead.

Two files are written to the output directory:

    bundle.json                 the pointer: when it was built, what to fetch
    specs-<version>.json.gz     {"format": 1, "specs": {<path>: <YAML text>}}

Paths are the ones pack.json lists, and the YAML is the file's text unchanged.
The payload carries its version in its name so a cached pointer can never be
paired with a different week's payload: it finds the right one or a 404.

.github/workflows/weekly-bundle.yml publishes the directory as the single-commit
`spec-pack` branch. That keeps it on the same origin as pack.json (the app
refuses cross-origin fetches, which rules out release assets) and out of main's
history. pack.json points at it with its `bundle` field.

Usage:
    python scripts/generate_bundle.py OUTPUT_DIR
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from generate_pack import collect_spec_paths
from validate_specs import REPO_ROOT

FORMAT = 1
POINTER_NAME = "bundle.json"


def build_payload(paths: list[str]) -> bytes:
    """The compressed payload; identical specs give identical bytes."""
    specs = {p: (REPO_ROOT / p).read_text(encoding="utf-8") for p in paths}
    text = json.dumps({"format": FORMAT, "specs": specs}, ensure_ascii=False)
    # mtime=0: gzip otherwise stamps the wall clock into its header.
    return gzip.compress(text.encode("utf-8"), compresslevel=9, mtime=0)


def build_pointer(payload: bytes, count: int, commit: str, built_at: datetime) -> dict:
    version = f"{built_at:%Y.%m.%d}-{commit[:7]}"
    return {
        "format": FORMAT,
        "version": version,
        "commit": commit,
        "built_at": f"{built_at:%Y-%m-%dT%H:%M:%SZ}",
        "file": f"specs-{version}.json.gz",
        "sha256": hashlib.sha256(payload).hexdigest(),
        "bytes": len(payload),
        "spec_count": count,
    }


def head_commit() -> str:
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True
    ).strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args(argv)

    paths, invalid = collect_spec_paths()
    if invalid or not paths:
        print(
            f"ERROR: {invalid} invalid of {invalid + len(paths)} spec(s); "
            "refusing to build a bundle.",
            file=sys.stderr,
        )
        return 1

    payload = build_payload(paths)
    pointer = build_pointer(
        payload, len(paths), head_commit(), datetime.now(timezone.utc)
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / pointer["file"]).write_bytes(payload)
    (args.output_dir / POINTER_NAME).write_text(
        json.dumps(pointer, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Wrote {pointer['file']}: {len(paths)} spec(s), {len(payload)} bytes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
