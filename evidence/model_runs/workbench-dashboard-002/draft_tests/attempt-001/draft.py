import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient
from pytest_mock import MockerFixture

from tools.workbench import server as wb_server
from tools.workbench.storage import WorkbenchStore, VERDICT_ORDER

@pytest.fixture
def client(tmp_path: Path, monkeypatch: MockerFixture) -> TestClient:
    monkeypatch.setenv("KAI_WORKBENCH_DATA_DIR", str(tmp_path))
    return TestClient(wb_server.app)

def test_workbench_store_persistence(client: TestClient, tmp_path: Path) -> None:
    store = WorkbenchStore(tmp_path)
    store.append_run({}, 200, 100, "HIT", "key1", {"overall_status": "PROVEN"})
    store.save_custom_case("Test Case", "engine", {"artifact": {}, "specification": {}, "obligations": {}, "options": {}})

    new_store = WorkbenchStore(tmp_path)
    runs = new_store.list_runs()
    assert len(runs) == 1
    assert runs[0]["overall_status"] == "PROVEN"

    cases = new_store.list_custom_cases()
    assert len(cases) == 1
    assert cases[0]["title"] == "Test Case"

def test_compute_metrics_empty(client: TestClient) -> None:
    store = WorkbenchStore(client.app.state.data_dir)
    metrics = store.compute_metrics([])
    assert metrics == {
        "total_runs": 0,
        "verdict_counts": {st: 0 for st in VERDICT_ORDER},
        "cache_hits": 0,
        "cache_hit_rate": 0.0,
        "violated_count": 0,
        "witnesses_validated": 0,
        "witness_valid_rate": None,
        "http_latency_ms": {
            "count": 0,
            "p50": None,
            "p95": None,
            "max": None,
            "mean": None,
        },
        "worker_latency_ms": {
            "count": 0,
            "p50": None,
            "p95": None,
            "max": None,
            "mean": None,
        },
        "by_capability": {},
        "timeline": [],
    }

def test_compute_metrics_mixed(client: TestClient) -> None:
    store = WorkbenchStore(client.app.state.data_dir)
    store.append_run({}, 200, 100, "HIT", "key1", {"overall_status": "PROVEN", "witness_validated": True})
    store.append_run({}, 200, 200, "MISS", "key2", {"overall_status": "VIOLATED", "witness_validated": True})

    metrics = store.compute_metrics(store.list_runs())
    assert metrics["total_runs"] == 2
    assert metrics["verdict_counts"]["PROVEN"] == 1
    assert metrics["verdict_counts"]["VIOLATED"] == 1
    assert metrics["cache_hits"] == 1
    assert metrics["cache_hit_rate"] == 0.5
    assert metrics["violated_count"] == 1
    assert metrics["witnesses_validated"] == 2
    assert metrics["witness_valid_rate"] == 1.0
    assert metrics["http_latency_ms"]["p50"] == 150
    assert metrics["http_latency_ms"]["p95"] == 200
    assert metrics["worker_latency_ms"]["p50"] == 150
    assert metrics["worker_latency_ms"]["p95"] == 200
    assert "engine" in metrics["by_capability"]

def test_export_runs_csv_quoting(client: TestClient) -> None:
    store = WorkbenchStore(client.app.state.data_dir)
    store.append_run({}, 200, 100, "HIT", "key1", {"overall_status": "PROVEN", "reason": ',"test,"'})

    runs = store.list_runs()
    csv_content = store.export_runs_csv(runs)
    assert csv_content.startswith('run_id,timestamp_utc,source,case_id,label,engine,artifact_kind,entrypoint,overall_status,assurance,all_proven,witness_validated,cache,worker_ms,http_ms,artifact_hash,spec_hash,reason\n')
    assert ',"test,"' in csv_content

def test_validate_case_id(client: TestClient) -> None:
    with pytest.raises(ValueError, match="path traversal or trailing dot not allowed"):
        WorkbenchStore.validate_case_id("../bad")
    with pytest.raises(ValueError, match="path traversal or trailing dot not allowed"):
        WorkbenchStore.validate_case_id("a/b")
    with pytest.raises(ValueError, match="reserved Windows device name"):
        WorkbenchStore.validate_case_id("CON")
    with pytest.raises(ValueError, match="reserved Windows device name"):
        WorkbenchStore.validate_case_id("x.")

def test_http_integration(client: TestClient, mocker: MockerFixture) -> None:
    def mock_upstream_request(method: str, path: str, raw_body: bytes = None, timeout_s: float = 65.0) -> Any:
        if path == "/api/verify":
            return (200, {}, {"overall_status": "PROVEN"}, 100)
        elif path == "/api/verify/another":
            return (200, {}, {"overall_status": "VIOLATED"}, 200)
        else:
            raise ValueError(f"Unexpected path: {path}")

    mocker.patch.object(wb_server, "_upstream_request", side_effect=mock_upstream_request)

    # POST /api/custom-cases
    response = client.post("/api/custom-cases", json={"title": "Test Case", "capability": "engine", "request": {"artifact": {}, "specification": {}, "obligations": {}, "options": {}}})
    assert response.status_code == 200
    case_id = response.json()["case_id"]

    # GET /api/custom-cases
    response = client.get("/api/custom-cases")
    assert response.status_code == 200
    cases = response.json()
    assert len(cases["cases"]) == 1
    assert cases["cases"][0]["title"] == "Test Case"

    # DELETE /api/custom-cases/{case_id}
    response = client.delete(f"/api/custom-cases/{case_id}")
    assert response.status_code == 200
    assert response.json() == {"deleted": True}

    # POST /api/verify
    response = client.post("/api/verify", json={"artifact": {}, "specification": {}, "obligations": {}, "options": {}})
    assert response.status_code == 200
    assert response.json()["overall_status"] == "PROVEN"

    # GET /api/history
    response = client.get("/api/history")
    assert response.status_code == 200
    runs = response.json()
    assert len(runs["runs"]) == 1
    assert runs["runs"][0]["overall_status"] == "PROVEN"

    # GET /api/metrics
    response = client.get("/api/metrics")
    assert response.status_code == 200
    metrics = response.json()
    assert metrics["total_runs"] == 1
    assert metrics["verdict_counts"]["PROVEN"] == 1

    # GET /api/history/export?format=csv
    response = client.get("/api/history/export?format=csv")
    assert response.status_code == 200
    assert response.headers["Content-Type"] == "text/csv"
    assert response.text.startswith('run_id,timestamp_utc,source,case_id,label,engine,artifact_kind,entrypoint,overall_status,assurance,all_proven,witness_validated,cache,worker_ms,http_ms,artifact_hash,spec_hash,reason\n')

    # GET /api/history/export?format=json
    response = client.get("/api/history/export?format=json")
    assert response.status_code == 200
    assert response.headers["Content-Type"] == "application/json"
    assert response.json() == runs

    # DELETE /api/history
    response = client.delete("/api/history")
    assert response.status_code == 200
    assert response.json() == {"cleared": True}
