"""Tests for persistent Measurement Dashboard, CSV/JSON export, and Custom Case Library."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tools.workbench import server as wb_server
from tools.workbench.storage import VERDICT_ORDER, WorkbenchStore, validate_case_id


@pytest.fixture
def isolated_wb_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("KAI_WORKBENCH_DATA_DIR", str(tmp_path))
    return TestClient(wb_server.app)


def test_workbench_store_persistence_and_clear(tmp_path: Path) -> None:
    store = WorkbenchStore(tmp_path)
    req = {
        "artifact": {"kind": "sql", "entrypoint": "orders.select", "files": []},
        "specification": {"format": "sql_isolation_v1", "files": []},
        "obligations": [{"id": "OB-1", "description": "Tenant check"}],
        "options": {"engine": "sql"},
    }
    store.append_run(
        req,
        200,
        120.5,
        "MISS",
        "key1",
        {
            "overall_status": "PROVEN",
            "all_requested_properties_proven": True,
            "results": [{"id": "OB-1", "status": "PROVEN", "assurance": "deductive", "reason": "ok"}],
            "evidence": {"engine": "sql", "elapsed_ms": 80, "artifact_hash": "sha256:a", "spec_hash": "sha256:b"},
        },
        label="Tenant OK",
        case_id="c1",
        source="live",
    )
    store.save_custom_case("My Custom SQL", "sql", req, notes="Checks tenant filter", case_id="my_custom_sql")

    reloaded = WorkbenchStore(tmp_path)
    runs = reloaded.list_runs()
    assert len(runs) == 1
    assert runs[0]["overall_status"] == "PROVEN"
    assert runs[0]["worker_ms"] == 80.0

    cases = reloaded.list_custom_cases()
    assert len(cases) == 1
    assert cases[0]["case_id"] == "my_custom_sql"
    assert cases[0]["title"] == "My Custom SQL"

    assert reloaded.clear_runs() == 1
    assert reloaded.list_runs() == []


def test_compute_metrics_empty_single_and_mixed(tmp_path: Path) -> None:
    store = WorkbenchStore(tmp_path)
    empty = store.compute_metrics([])
    assert empty["total_runs"] == 0
    assert empty["verdict_counts"] == {st: 0 for st in VERDICT_ORDER}
    assert empty["witness_valid_rate"] is None
    assert empty["http_latency_ms"]["p50"] is None
    assert empty["worker_latency_ms"]["p95"] is None
    assert empty["by_capability"] == {}

    store.append_run(
        {"options": {"engine": "sql"}},
        200,
        100.0,
        "MISS",
        "k1",
        {
            "overall_status": "PROVEN",
            "results": [{"assurance": "deductive", "reason": "ok"}],
            "evidence": {"engine": "sql", "elapsed_ms": 60},
        },
        label="run-1",
    )
    single = store.compute_metrics(store.list_runs())
    assert single["http_latency_ms"] == {"count": 1, "p50": 100.0, "p95": 100.0, "max": 100.0, "mean": 100.0}

    store.append_run(
        {"options": {"engine": "sql"}},
        200,
        300.0,
        "HIT",
        "k2",
        {
            "overall_status": "VIOLATED",
            "results": [{"assurance": "deductive", "witness_validated": True, "reason": "leak"}],
            "evidence": {"engine": "sql", "elapsed_ms": 200},
        },
        label="run-2",
    )
    mixed = store.compute_metrics(store.list_runs())
    assert mixed["total_runs"] == 2
    assert mixed["verdict_counts"]["PROVEN"] == 1
    assert mixed["verdict_counts"]["VIOLATED"] == 1
    assert mixed["cache_hits"] == 1
    assert mixed["cache_hit_rate"] == 0.5
    assert mixed["violated_count"] == 1
    assert mixed["witnesses_validated"] == 1
    assert mixed["witness_valid_rate"] == 1.0
    assert mixed["http_latency_ms"]["p50"] == 100.0
    assert mixed["http_latency_ms"]["p95"] == 300.0
    assert mixed["worker_latency_ms"]["p50"] == 60.0
    assert mixed["worker_latency_ms"]["p95"] == 200.0
    assert mixed["by_capability"]["sql"]["proven"] == 1
    assert mixed["by_capability"]["sql"]["violated"] == 1
    assert [t["label"] for t in mixed["timeline"]] == ["run-1", "run-2"]


def test_export_runs_csv_quoting(tmp_path: Path) -> None:
    store = WorkbenchStore(tmp_path)
    store.append_run(
        {"options": {"engine": "sql"}},
        200,
        55.0,
        "MISS",
        "k",
        {"overall_status": "VIOLATED", "results": [{"reason": 'Quote "A", and comma'}], "evidence": {"engine": "sql", "elapsed_ms": 20}},
        label='Label, "with quote"',
    )
    csv_text = store.export_runs_csv(store.list_runs())
    rows = list(csv.reader(io.StringIO(csv_text)))
    assert rows[0][0] == "run_id"
    assert rows[0][-1] == "reason"
    assert rows[1][4] == 'Label, "with quote"'
    assert rows[1][-1] == 'Quote "A", and comma'


def test_rejected_requests_are_not_counted_as_verdicts(tmp_path: Path) -> None:
    store = WorkbenchStore(tmp_path)
    store.append_run(
        {"options": {"engine": "sql"}},
        422,
        5.0,
        "NONE",
        "",
        {"error": "validation_error", "detail": "obligations must contain at least one unique obligation ID"},
    )
    store.append_run({"options": {"engine": "sql"}}, 502, 5.0, "NONE", "", {"error": "upstream unreachable"})
    store.append_run({"options": {"engine": "sql"}}, 200, 5.0, "NONE", "", {"no": "overall_status"})
    runs = store.list_runs()
    assert [r["overall_status"] for r in runs] == ["ERROR", "ERROR", "REJECTED"]
    assert runs[2]["reason"] == "obligations must contain at least one unique obligation ID"
    metrics = store.compute_metrics(runs)
    assert metrics["verdict_counts"]["REJECTED"] == 1
    assert metrics["verdict_counts"]["ERROR"] == 2
    assert metrics["by_capability"]["sql"]["rejected"] == 1
    assert metrics["gate_pass_count"] == 0


def test_multi_obligation_run_records_the_deciding_obligation(tmp_path: Path) -> None:
    store = WorkbenchStore(tmp_path)
    rec = store.append_run(
        {"options": {"engine": "openjml"}},
        200,
        40.0,
        "MISS",
        "k",
        {
            "overall_status": "VIOLATED",
            "all_requested_properties_proven": False,
            "results": [
                {"id": "OB-1", "status": "PROVEN", "assurance": "deductive", "reason": "fine"},
                {"id": "OB-2", "status": "VIOLATED", "assurance": "deductive", "witness_validated": True, "reason": "overflow"},
            ],
            "evidence": {"engine": "openjml", "elapsed_ms": 30},
        },
    )
    assert rec["reason"] == "overflow"
    assert rec["witness_validated"] is True
    assert rec["obligation_count"] == 2


def test_metrics_never_hide_weaker_verdicts(tmp_path: Path) -> None:
    store = WorkbenchStore(tmp_path)
    for st in ("PROVEN", "POTENTIAL_VIOLATION", "BOUNDED_VERIFIED", "UNSUPPORTED"):
        store.append_run(
            {"options": {"engine": "z3"}},
            200,
            10.0,
            "MISS",
            "k",
            {
                "overall_status": st,
                "all_requested_properties_proven": st == "PROVEN",
                "results": [{"status": st, "witness_validated": False}],
                "evidence": {"engine": "z3"},
            },
        )
    m = store.compute_metrics(store.list_runs())
    cap = m["by_capability"]["z3"]
    assert cap["count"] == 4
    assert cap["proven"] + cap["violations"] + cap["not_proven"] + cap["rejected"] == 4
    assert m["gate_pass_count"] == 1
    assert m["witnesses_validated"] == 0


def test_verify_accepts_non_latin1_run_label_in_query_string(
    isolated_wb_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        wb_server,
        "_upstream_request",
        lambda *a, **k: (200, {}, {"overall_status": "PROVEN", "results": [{"status": "PROVEN"}], "evidence": {}}, 1.0),
    )
    label = "Credit Approval — amount ≤ limit"
    resp = isolated_wb_client.post(
        "/api/verify",
        params={"label": label, "case_id": "dev_oj_01_auth_ok", "source": "batch"},
        json={"options": {"engine": "openjml"}},
    )
    assert resp.status_code == 200
    run = isolated_wb_client.get("/api/history").json()["runs"][0]
    assert run["label"] == label
    assert run["case_id"] == "dev_oj_01_auth_ok"
    assert run["source"] == "batch"


@pytest.mark.parametrize("bad", ["../bad", "a/b", "CON", "x.", ""])
def test_validate_case_id_rejects_unsafe_names(bad: str) -> None:
    with pytest.raises(ValueError):
        validate_case_id(bad)


def test_dashboard_http_endpoints_and_custom_cases(
    isolated_wb_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    ok_req = json.loads((repo_root / "evaluation" / "cases" / "dev_sql_01_tenant_ok.json").read_text(encoding="utf-8"))
    bad_req = json.loads((repo_root / "evaluation" / "cases" / "dev_sql_02_or_public_bypass.json").read_text(encoding="utf-8"))

    calls = {"n": 0}

    def fake_upstream(method: str, path: str, raw_body: bytes | None = None, timeout_s: float = 65.0) -> Any:
        assert method == "POST" and path == "/v1/verifications"
        calls["n"] += 1
        if calls["n"] == 1:
            return (
                200,
                {"x-kai-cache": "MISS", "x-kai-provenance-key": "sha256:p1"},
                {
                    "overall_status": "PROVEN",
                    "all_requested_properties_proven": True,
                    "results": [{"id": "OB-1", "status": "PROVEN", "assurance": "deductive", "reason": "Isolated"}],
                    "evidence": {"engine": "sql", "elapsed_ms": 95, "artifact_hash": "sha256:1", "spec_hash": "sha256:s"},
                },
                115.0,
            )
        return (
            200,
            {"x-kai-cache": "HIT", "x-kai-provenance-key": "sha256:p2"},
            {
                "overall_status": "VIOLATED",
                "all_requested_properties_proven": False,
                "results": [
                    {
                        "id": "OB-1",
                        "status": "VIOLATED",
                        "assurance": "deductive",
                        "witness_validated": True,
                        "reason": "Cross-tenant row leaked",
                        "counterexamples": [{"input": {"caller_tenant": "A"}, "expected": "A", "actual": "B"}],
                    }
                ],
                "evidence": {"engine": "sql", "elapsed_ms": 110, "artifact_hash": "sha256:2", "spec_hash": "sha256:s"},
            },
            135.0,
        )

    monkeypatch.setattr(wb_server, "_upstream_request", fake_upstream)

    js_resp = isolated_wb_client.get("/static/dashboard.js")
    assert js_resp.status_code == 200
    assert "KaiDashboard" in js_resp.text

    # Save, list, reject invalid delete, and delete custom case
    save_resp = isolated_wb_client.post(
        "/api/custom-cases",
        json={"title": "Custom SQL Probe", "capability": "sql", "notes": "note", "request": ok_req},
    )
    assert save_resp.status_code == 200
    cid = save_resp.json()["case"]["case_id"]
    assert isolated_wb_client.get("/api/custom-cases").json()["total"] == 1
    assert isolated_wb_client.delete("/api/custom-cases/CON").status_code == 422
    assert isolated_wb_client.delete("/api/custom-cases/does_not_exist").status_code == 404
    assert isolated_wb_client.delete(f"/api/custom-cases/{cid}").json()["deleted"] is True

    # Verify two requests and check history, metrics, CSV/JSON export, and clear
    v1 = isolated_wb_client.post("/api/verify", json=ok_req, headers={"X-KAI-Run-Label": "SQL Safe"})
    v2 = isolated_wb_client.post("/api/verify", json=bad_req, headers={"X-KAI-Run-Label": "SQL Bypass"})
    assert v1.status_code == 200 and v1.json()["run_id"].startswith("run-")
    assert v2.status_code == 200 and v2.json()["run_id"].startswith("run-")

    hist = isolated_wb_client.get("/api/history").json()
    assert hist["total"] == 2
    assert hist["runs"][0]["overall_status"] == "VIOLATED"

    metrics = isolated_wb_client.get("/api/metrics").json()
    assert metrics["total_runs"] == 2
    assert metrics["verdict_counts"]["PROVEN"] == 1
    assert metrics["verdict_counts"]["VIOLATED"] == 1
    assert metrics["witness_valid_rate"] == 1.0

    csv_exp = isolated_wb_client.get("/api/history/export?format=csv")
    assert csv_exp.status_code == 200
    assert csv_exp.headers["content-type"].startswith("text/csv")
    assert "SQL Bypass" in csv_exp.text

    json_exp = isolated_wb_client.get("/api/history/export?format=json")
    assert json_exp.status_code == 200
    assert json_exp.json()["total"] == 2

    cleared = isolated_wb_client.delete("/api/history")
    assert cleared.status_code == 200
    assert cleared.json() == {"cleared": 2}
    assert isolated_wb_client.get("/api/history").json()["total"] == 0
