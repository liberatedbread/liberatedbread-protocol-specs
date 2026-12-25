# Copyright 2026 Pigs Can Fly Labs LLC
# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/generate_bundle.py — the app's weekly one-file spec pull."""
from __future__ import annotations

import gzip
import hashlib
import json
from datetime import datetime
from urllib.parse import urljoin

import generate_bundle
import generate_pack
from validate_specs import REPO_ROOT


def test_bundle_carries_every_pack_spec_verbatim(tmp_path):
    """The bundle must hold exactly what fetching pack.json's list would."""
    assert generate_bundle.main([str(tmp_path)]) == 0
    pointer = json.loads((tmp_path / "bundle.json").read_text(encoding="utf-8"))
    payload = (tmp_path / pointer["file"]).read_bytes()
    assert hashlib.sha256(payload).hexdigest() == pointer["sha256"]
    assert len(payload) == pointer["bytes"]

    bundle = json.loads(gzip.decompress(payload))
    assert bundle["format"] == pointer["format"] == 1
    paths, _ = generate_pack.collect_spec_paths()
    assert sorted(bundle["specs"]) == paths
    assert pointer["spec_count"] == len(paths)
    for path, text in bundle["specs"].items():
        assert text.encode("utf-8") == (REPO_ROOT / path).read_bytes(), path

    # The app judges freshness by this; it must be explicit UTC.
    assert pointer["built_at"].endswith("Z")
    assert datetime.fromisoformat(pointer["built_at"].replace("Z", "+00:00")).tzinfo


def test_payload_is_deterministic():
    paths = generate_pack.collect_spec_paths()[0][:3]
    assert generate_bundle.build_payload(paths) == generate_bundle.build_payload(paths)


def test_pack_points_at_the_published_branch():
    """pack.json's relative reference lands on the branch the job pushes."""
    base = "https://raw.githubusercontent.com/o/r/"
    assert (
        urljoin(base + "main/pack.json", generate_pack.BUNDLE_POINTER)
        == base + "spec-pack/" + generate_bundle.POINTER_NAME
    )
    workflow = REPO_ROOT / ".github" / "workflows" / "weekly-bundle.yml"
    assert "refs/heads/spec-pack" in workflow.read_text(encoding="utf-8")
