"""Complete Bearer authentication test matrix for M5-05 (`KAI_API_TOKEN`)."""
from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai_verifier import api as api_module
from kai_verifier.api import create_app

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_Z3_REQ = json.loads((REPO_ROOT / "evaluation" / "cases" / "dev_z3_01_auth_ok.json").read_text(encoding="utf-8"))


def _fast_app(monkeypatch, env_token: str | None) -> TestClient:
    if env_token is None:
        monkeypatch.delenv("KAI_API_TOKEN", raising=False)
    else:
        monkeypatch.setenv("KAI_API_TOKEN", env_token)
    app = create_app(readiness_probe=lambda: (True, {"status": "READY"}))
    return TestClient(app)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Token secret-token-123"},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer wrong-token-value"},
    ],
)
def test_protected_endpoints_reject_invalid_auth_with_401_and_www_authenticate(monkeypatch, headers):
    client = _fast_app(monkeypatch, "secret-token-123")

    r_cap = client.get("/v1/capabilities", headers=headers)
    assert r_cap.status_code == 401
    assert r_cap.headers.get("www-authenticate") == "Bearer"

    r_ver = client.post("/v1/verifications", json=SAMPLE_Z3_REQ, headers=headers)
    assert r_ver.status_code == 401
    assert r_ver.headers.get("www-authenticate") == "Bearer"


def test_correct_bearer_token_allows_capabilities_and_verifications(monkeypatch):
    client = _fast_app(monkeypatch, "secret-token-123")
    ok_headers = {"Authorization": "Bearer secret-token-123"}

    r_cap = client.get("/v1/capabilities", headers=ok_headers)
    assert r_cap.status_code == 200
    assert len(r_cap.json()["capabilities"]) >= 7

    r_ver = client.post("/v1/verifications", json=SAMPLE_Z3_REQ, headers=ok_headers)
    assert r_ver.status_code == 200
    assert r_ver.json()["overall_status"] == "PROVEN"


def test_health_and_ready_remain_unauthenticated_when_token_is_set(monkeypatch):
    client = _fast_app(monkeypatch, "secret-token-123")
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200


def test_unconfigured_token_allows_unauthenticated_local_calls(monkeypatch):
    client = _fast_app(monkeypatch, None)
    assert client.get("/v1/capabilities").status_code == 200
    r_ver = client.post("/v1/verifications", json=SAMPLE_Z3_REQ)
    assert r_ver.status_code == 200
    assert r_ver.json()["overall_status"] == "PROVEN"


def test_auth_implementation_uses_constant_time_hmac_compare_digest():
    src = inspect.getsource(api_module.create_app)
    assert "hmac.compare_digest(" in src
