"""Malformed embedded documents are caller errors (HTTP 422), never an unhandled HTTP 500."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai_verifier.api import create_app

CASES = Path(__file__).resolve().parents[1] / "evaluation" / "cases"


def _request(case_id: str) -> dict:
    return json.loads((CASES / f"{case_id}.json").read_text(encoding="utf-8"))


def _json_file(bundle: dict) -> dict:
    return next(f for f in bundle["files"] if f["path"].endswith(".json"))


def _post(request: dict):
    # Without this flag TestClient re-raises, hiding the status a real caller would see.
    return TestClient(create_app(), raise_server_exceptions=False).post("/v1/verifications", json=request)


@pytest.mark.parametrize(
    ("case_id", "part"),
    [
        ("dev_sql_01_tenant_ok", "specification"),
        ("ho_orm_01_filtered_ledger_ok", "specification"),
        ("ho_orm_01_filtered_ledger_ok", "artifact"),
        ("dev_cfg_01_yaml12_ok", "specification"),
        ("dev_tf_01_private_db_ok", "specification"),
        ("ho_rego_01_same_tenant_admin_ok", "specification"),
    ],
)
@pytest.mark.parametrize("content", ['{"unterminated": ', "[]"], ids=["malformed", "wrong_root"])
def test_bad_embedded_json_is_rejected_with_422(case_id: str, part: str, content: str) -> None:
    request = _request(case_id)
    _json_file(request[part])["content"] = content
    response = _post(request)
    assert response.status_code == 422, response.text
    assert response.json()["error"] == "adapter_validation_error"
    assert response.json()["detail"]


@pytest.mark.parametrize(
    ("case_id", "key"),
    [
        ("dev_sql_01_tenant_ok", "tenant_column"),
        ("ho_orm_01_filtered_ledger_ok", "tenant_column"),
        ("ho_rego_01_same_tenant_admin_ok", "decision_path"),
    ],
)
def test_missing_required_spec_key_is_rejected_with_422(case_id: str, key: str) -> None:
    request = _request(case_id)
    spec_file = _json_file(request["specification"])
    spec = json.loads(spec_file["content"])
    del spec[key]
    spec_file["content"] = json.dumps(spec)
    response = _post(request)
    assert response.status_code == 422, response.text
    assert key in response.json()["detail"]
