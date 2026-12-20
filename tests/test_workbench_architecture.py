"""Consistency tests for the interactive KAI Architecture Explorer."""
from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from kai_verifier.registry import build_default_registry
from tools.workbench import server as wb_server

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCH_DATA_PATH = REPO_ROOT / "tools" / "workbench" / "static" / "architecture_data.json"
STANDALONE_HTML = REPO_ROOT / "docs" / "KAI_INTERACTIVE_ARCHITECTURE.html"


def test_architecture_assets_served_by_workbench() -> None:
    client = TestClient(wb_server.app)
    home = client.get("/")
    assert home.status_code == 200
    for marker in ('id="nav-arch"', 'id="mode-arch"', "/static/architecture.css", "/static/architecture.js"):
        assert marker in home.text, marker

    data_resp = client.get("/static/architecture_data.json")
    assert data_resp.status_code == 200
    data = data_resp.json()
    assert data["schema_version"] == "kai-architecture-v1"
    assert len(data["overview"]["stages"]) == 4
    assert len(data["overview"]["verdicts"]) == 8
    assert len(data["verifiers"]) == 7


def test_architecture_data_matches_live_registry_and_corpus() -> None:
    data = json.loads(ARCH_DATA_PATH.read_text(encoding="utf-8"))
    live_caps = {c.capability_id: c.model_dump(mode="json") for c in build_default_registry().list_capabilities()}
    manifest = json.loads((REPO_ROOT / "evaluation" / "corpus_manifest.json").read_text(encoding="utf-8"))
    manifest_ids = {c["case_id"] for c in manifest["cases"]}

    doc_verifiers = {v["capability_id"]: v for v in data["verifiers"]}
    assert set(doc_verifiers.keys()) == set(live_caps.keys())

    for cid, cap in live_caps.items():
        v = doc_verifiers[cid]
        for field in (
            "capability_id",
            "engine",
            "artifact_kind",
            "accepted_spec_format",
            "worker_image_id",
            "assurance_class",
        ):
            assert v[field] == cap[field], f"{cid}.{field}: {v[field]!r} != {cap[field]!r}"

        trio = v["example_trio"]
        for slot in ("safe", "buggy", "fail_closed"):
            assert trio[slot]["case_id"] in manifest_ids, f"{cid}.example_trio.{slot} unknown case_id"


def test_standalone_architecture_html_is_offline_and_complete() -> None:
    assert STANDALONE_HTML.is_file()
    html = STANDALONE_HTML.read_text(encoding="utf-8")
    assert not re.search(r'<(?:script|link)[^>]+(?:src|href)="https?://', html, re.IGNORECASE)
    assert "window.KAI_ARCH_DATA" in html
    for cid in ("openjml", "z3_constraints", "sql", "orm_capture", "configuration", "terraform", "rego"):
        assert f'"{cid}"' in html, cid
