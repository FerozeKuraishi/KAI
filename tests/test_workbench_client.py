"""Tests for the decoupled KAI Workbench client (`tools/workbench/server.py`)."""
from __future__ import annotations

import re

from fastapi.testclient import TestClient

from tools.workbench import server as wb_server


def test_workbench_serves_ui_and_human_titled_cases():
    client = TestClient(wb_server.app)

    home = client.get("/")
    assert home.status_code == 200
    assert "Live Verification Workbench" in home.text
    for marker in (
        'id="validation-summary"',
        'id="entrypoint-error"',
        'id="art-error"',
        'id="spec-error"',
        'id="ob-desc-error"',
    ):
        assert marker in home.text
    assets = re.findall(r'(?:href|src)="(/static/[^"]+)"', home.text)
    assert assets
    for path in assets:
        asset = client.get(path)
        assert asset.status_code == 200, path
        assert asset.content
        assert ("javascript" if path.endswith(".js") else "text/css") in asset.headers["content-type"]

    wb_js = client.get("/static/workbench.js")
    assert "mapServerValidationErrors" in wb_js.text

    cases_resp = client.get("/api/cases")
    assert cases_resp.status_code == 200
    payload = cases_resp.json()
    assert payload["total"] == 46
    first = payload["cases"][0]
    assert first["case_id"] == "dev_oj_01_auth_ok"
    assert "Credit Approval" in first["title"]
    assert first["request"]["contract_version"] == "1.0"
