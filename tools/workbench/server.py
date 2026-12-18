"""Decoupled local Web Workbench client for headless `kai-verifier`.

Architecture note:
KAI's verification core (`src/kai_verifier`) remains 100% headless and UI-free.
This companion server (`tools/workbench/server.py`) acts strictly as an external
HTTP client to `GET /health`, `GET /ready`, `GET /v1/capabilities`, and
`POST /v1/verifications`, while serving an interactive browser workbench on
`http://127.0.0.1:8080`. Zero LLMs are used anywhere in this server.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import anyio
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from tools.workbench.repair import RepairError, repair_config, run_repair
from tools.workbench.storage import WorkbenchStore

REPO_ROOT = Path(os.environ["KAI_ROOT"]).resolve() if os.environ.get("KAI_ROOT") else Path(__file__).resolve().parents[2]
STATIC_DIR = Path(__file__).resolve().parent / "static"
MANIFEST_PATH = REPO_ROOT / "evaluation" / "corpus_manifest.json"
EVAL_RESULTS_PATH = REPO_ROOT / "evidence" / "m3" / "evaluation_results.json"

_STORE_LOCK = threading.Lock()
_STORE_CACHE: tuple[Path, WorkbenchStore] | None = None


def _data_dir() -> Path:
    env_dir = os.environ.get("KAI_WORKBENCH_DATA_DIR", "").strip()
    return Path(env_dir).resolve() if env_dir else (REPO_ROOT / ".kai_workbench").resolve()


def _get_store() -> WorkbenchStore:
    global _STORE_CACHE
    target = _data_dir()
    with _STORE_LOCK:
        if _STORE_CACHE is None or _STORE_CACHE[0] != target:
            _STORE_CACHE = (target, WorkbenchStore(target))
        return _STORE_CACHE[1]

HUMAN_TITLES: dict[str, str] = {
    "dev_oj_01_auth_ok": "Credit Approval — Deducts Reserved Balance (Safe)",
    "dev_oj_02_auth_bad": "Credit Approval — Ignores Reserved Balance (Bug)",
    "dev_oj_03_auth_vacuous": "Credit Approval — Contradictory JML Precondition (Vacuity Trap)",
    "dev_z3_01_auth_ok": "Credit Formula (int32) — Subtracts Reserved (Safe)",
    "dev_z3_02_auth_bad": "Credit Formula (int32) — Ignores Reserved (Bug)",
    "dev_sql_01_tenant_ok": "Orders Query — Strict Tenant Filter (Safe)",
    "dev_sql_02_or_public_bypass": "Orders Query — `OR is_public = true` Cross-Tenant Leak (Bug)",
    "dev_orm_01_valid_binding": "Ledger ORM Query — Authenticated JWT Tenant Match (Safe)",
    "dev_orm_02_missing_provenance": "Ledger ORM Query — Missing Caller Identity Provenance",
    "dev_cfg_01_yaml12_ok": "Prod Service YAML — TLS Enabled & YAML 1.2 Norway `NO` (Safe)",
    "dev_tf_01_private_db_ok": "AWS RDS Plan — Private Database Instance (Safe)",
    "dev_rego_01_match_ok": "Invoice Policy — Denies Cross-Tenant Viewer (Safe)",
    "ho_oj_01_clamp_ok": "Range Clamp — Bounds `[lo, hi]` Preserved (Safe)",
    "ho_oj_02_clamp_equal_bounds_defect": "Range Clamp — Returns `hi - 1` When `lo == hi` (Bug)",
    "ho_oj_03_fee_overflow_defect": "Fee Calculator — 32-bit `int` Addition Overflow (Bug)",
    "ho_oj_04_fee_bounded_ok": "Fee Calculator — Bounded Inputs Prevent Overflow (Safe)",
    "ho_oj_05_withdraw_strict_lt_defect": "Vault Withdrawal — Off-by-One `<` Rejects Exact Balance (Bug)",
    "ho_oj_06_throwing_todo_stub": "Vault Withdrawal — `throw RuntimeException(\"TODO\")` Stub",
    "ho_oj_07_contradictory_range": "Range Clamp — Contradictory `lo > hi && lo <= hi` Spec",
    "ho_oj_08_unmapped_jml_line": "Range Clamp — Out-of-Range JML Line Locator (Unsupported)",
    "ho_z3_01_quota_ok": "Quota Check (`int32`) — `req <= quota - used` (Safe)",
    "ho_z3_02_high_int32_overflow_defect": "Checked `int32` Sum — Overflow Near `2^31 - 1` (Bug)",
    "ho_z3_03_needle_pin_backdoor_defect": "PIN Backdoor — Hidden `code == 133742` Bypass (Bug)",
    "ho_z3_04_wrap32_increment_max_defect": "Wrap32 Increment — `x + 1` Wraps Negative at `INT32_MAX` (Bug)",
    "ho_z3_05_vacuous_contradiction": "Math Formula — Contradictory `x > 100 && x < 50` Spec",
    "ho_z3_06_unsupported_mod_op": "Math Formula — Modulo `mod` Outside Fragment (Unsupported)",
    "ho_sql_01_compound_status_ok": "Orders Query — Parenthesized `(OPEN OR PAID)` + Tenant Guard (Safe)",
    "ho_sql_02_and_or_precedence_leak": "Orders Query — Unparenthesized `AND / OR` Precedence Leak (Bug)",
    "ho_sql_03_demorgan_negation_leak": "Orders Query — De Morgan `NOT (...)` Public Row Leak (Bug)",
    "ho_sql_04_in_list_tenant_ok": "Orders Query — `status IN ('OPEN', 'PAID')` + Tenant Guard (Safe)",
    "ho_sql_05_vacuous_impossible_total": "Orders Query — Impossible `total > 500 AND total < 100` Filter",
    "ho_sql_06_unsupported_subquery": "Orders Query — Nested Subquery Outside Fragment (Unsupported)",
    "ho_orm_01_filtered_ledger_ok": "Ledger ORM Query — Param Bound to Caller `org_acme` (Safe)",
    "ho_orm_02_cross_org_binding_defect": "Ledger ORM Query — Param Bound to `org_other` Instead of Caller (Bug)",
    "ho_orm_03_unverified_binding_chain": "Ledger ORM Query — Untrusted Header Provenance (`verified: false`)",
    "ho_cfg_01_json_compliant": "Prod Service JSON — TLS Enabled & Valid Node Range (Safe)",
    "ho_cfg_02_prod_tls_off_defect": "Prod Service YAML — `env: prod` With `tls_enabled: false` (Bug)",
    "ho_cfg_03_yaml_dup_key_override_defect": "Prod Service YAML — Duplicate `tls_enabled` Key Masking Bug",
    "ho_cfg_04_yaml_merge_key_defect": "Service YAML — Prohibited YAML Merge Key `<<:` (Bug)",
    "ho_cfg_05_unresolved_unknown_value": "Prod Service JSON — Unresolved `${UNKNOWN}` Region Placeholder",
    "ho_tf_01_ipv6_public_db_ingress_defect": "Terraform Security Group — Public IPv6 `::/0` on Postgres 5432 (Bug)",
    "ho_tf_02_rds_cluster_public_defect": "Terraform RDS Cluster — `publicly_accessible: true` (Bug)",
    "ho_tf_03_computed_cidr_unknown": "Terraform MySQL Rule — Provider-Computed Unknown CIDR",
    "ho_rego_01_same_tenant_admin_ok": "OPA Invoice Policy — Same-Tenant Admin Delete Allowed (Safe)",
    "ho_rego_02_viewer_delete_escalation_defect": "OPA Invoice Policy — Missing Role Check Lets Viewer Delete (Bug)",
    "ho_rego_03_undefined_decision_nonpass": "OPA Invoice Policy — Undefined Rule Without `default allow`",
}


def _verifier_base_url() -> str:
    return os.environ.get("KAI_VERIFIER_URL", "http://127.0.0.1:8000").rstrip("/")


def _auth_headers() -> dict[str, str]:
    token = os.environ.get("KAI_API_TOKEN", "").strip()
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}


def _upstream_request(
    method: str,
    path: str,
    raw_body: bytes | None = None,
    timeout_s: float = 65.0,
) -> tuple[int, dict[str, str], Any, float]:
    url = f"{_verifier_base_url()}{path}"
    headers = {"Accept": "application/json", **_auth_headers()}
    if raw_body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=raw_body, headers=headers, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            data = resp.read().decode("utf-8", errors="replace")
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            try:
                parsed = json.loads(data)
            except ValueError:
                parsed = {"raw": data}
            return resp.status, resp_headers, parsed, elapsed_ms
    except urllib.error.HTTPError as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        raw_err = exc.read().decode("utf-8", errors="replace")
        resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        try:
            parsed = json.loads(raw_err)
        except ValueError:
            parsed = {"error": f"HTTP {exc.code}", "detail": raw_err}
        return exc.code, resp_headers, parsed, elapsed_ms
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return (
            502,
            {},
            {
                "error": "verifier_unreachable",
                "detail": f"Could not reach headless kai-verifier at {url}: {type(exc).__name__}: {exc}",
            },
            elapsed_ms,
        )


def _load_corpus_cases() -> list[dict[str, Any]]:
    if not MANIFEST_PATH.exists():
        return []
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    eval_by_id: dict[str, dict[str, Any]] = {}
    if EVAL_RESULTS_PATH.exists():
        eval_data = json.loads(EVAL_RESULTS_PATH.read_text(encoding="utf-8"))
        for r in eval_data.get("per_case_results", []):
            eval_by_id[r["case_id"]] = r

    items: list[dict[str, Any]] = []
    for m in manifest.get("cases", []):
        cid = m["case_id"]
        req_file = REPO_ROOT / m["request_path"]
        req_json = json.loads(req_file.read_text(encoding="utf-8")) if req_file.exists() else None
        ev = eval_by_id.get(cid, {})
        baseline = ev.get("baseline", {})
        items.append(
            {
                "case_id": cid,
                "title": HUMAN_TITLES.get(cid, m.get("notes") or cid),
                "notes": m.get("notes", ""),
                "split": m.get("split", ""),
                "capability": m.get("capability", ""),
                "ground_truth_class": m.get("ground_truth_class", ""),
                "acceptable_verdicts": m.get("acceptable_verdicts", []),
                "expected_assurance": m.get("expected_assurance", ""),
                "recorded_status": ev.get("kai_status"),
                "recorded_http_ms": ev.get("http_elapsed_ms"),
                "recorded_reason": ev.get("reason"),
                "baseline_detected": baseline.get("defect_detected"),
                "baseline_false_pass": baseline.get("false_pass_on_non_correct"),
                "baseline_outcome": baseline.get("baseline_outcome"),
                "baseline_tested_points": baseline.get("tested_points"),
                "baseline_note": baseline.get("note", ""),
                "request": req_json,
            }
        )
    return items


app = FastAPI(
    title="KAI Workbench (Decoupled HTTP Client)",
    description="Interactive browser workbench talking over HTTP to headless kai-verifier.",
    version="0.1.0",
)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/static/dashboard.js")
async def dashboard_js() -> FileResponse:
    return FileResponse(STATIC_DIR / "dashboard.js", media_type="application/javascript")


@app.get("/api/status")
async def api_status() -> JSONResponse:
    def _probe() -> dict[str, Any]:
        h_code, _, h_body, h_ms = _upstream_request("GET", "/health", timeout_s=5.0)
        c_code, _, c_body, _ = _upstream_request("GET", "/v1/capabilities", timeout_s=5.0)
        return {
            "verifier_url": _verifier_base_url(),
            "online": h_code == 200,
            "health_status": h_code,
            "health": h_body,
            "ping_ms": h_ms,
            "capabilities_status": c_code,
            "capabilities": c_body.get("capabilities", []) if isinstance(c_body, dict) else [],
        }

    payload = await anyio.to_thread.run_sync(_probe)
    return JSONResponse(content=payload)


@app.get("/api/ready")
async def api_ready() -> JSONResponse:
    code, _, body, elapsed_ms = await anyio.to_thread.run_sync(
        lambda: _upstream_request("GET", "/ready", timeout_s=30.0)
    )
    return JSONResponse(status_code=200, content={"http_status": code, "elapsed_ms": elapsed_ms, "body": body})


@app.get("/api/cases")
async def api_cases() -> JSONResponse:
    cases = await anyio.to_thread.run_sync(_load_corpus_cases)
    return JSONResponse(content={"total": len(cases), "cases": cases})


@app.post("/api/verify")
async def api_verify(request: Request) -> JSONResponse:
    raw_body = await request.body()
    req_obj: dict[str, Any] | None = None
    try:
        parsed_req = json.loads(raw_body.decode("utf-8"))
        if isinstance(parsed_req, dict):
            req_obj = parsed_req
    except (UnicodeDecodeError, ValueError):
        req_obj = None

    # Run metadata travels in the query string: browsers refuse non-Latin-1 header values
    # (corpus titles contain "—", obligations may contain "≤"). Headers remain a fallback.
    qp = request.query_params
    label = qp.get("label") or request.headers.get("x-kai-run-label", "")
    case_id = qp.get("case_id") or request.headers.get("x-kai-case-id", "")
    source = qp.get("source") or request.headers.get("x-kai-run-source", "live")
    record_flag = (qp.get("record") or request.headers.get("x-kai-record", "1")).strip()

    code, headers, body, roundtrip_ms = await anyio.to_thread.run_sync(
        lambda: _upstream_request("POST", "/v1/verifications", raw_body=raw_body, timeout_s=130.0)
    )
    cache_val = headers.get("x-kai-cache", "NONE")
    prov_key = headers.get("x-kai-provenance-key", "")
    run_id = ""
    if record_flag != "0":
        rec = await anyio.to_thread.run_sync(
            lambda: _get_store().append_run(
                req_obj,
                code,
                roundtrip_ms,
                cache_val,
                prov_key,
                body,
                label=label,
                case_id=case_id,
                source=source,
            )
        )
        run_id = rec["run_id"]

    return JSONResponse(
        status_code=200,
        content={
            "http_status": code,
            "roundtrip_ms": roundtrip_ms,
            "cache": cache_val,
            "provenance_key": prov_key,
            "contract_version": headers.get("x-kai-contract-version", "1.0"),
            "run_id": run_id,
            "report": body,
        },
    )


@app.get("/api/custom-cases")
async def api_list_custom_cases() -> JSONResponse:
    cases = await anyio.to_thread.run_sync(lambda: _get_store().list_custom_cases())
    return JSONResponse(content={"total": len(cases), "cases": cases})


@app.post("/api/custom-cases")
async def api_save_custom_case(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except ValueError as exc:
        return JSONResponse(status_code=422, content={"error": "invalid_json", "detail": str(exc)})
    if not isinstance(payload, dict):
        return JSONResponse(status_code=422, content={"error": "validation_error", "detail": "Expected JSON object"})

    title = payload.get("title", "")
    capability = payload.get("capability", "")
    notes = payload.get("notes", "")
    req_obj = payload.get("request")
    case_id = payload.get("case_id")
    try:
        saved = await anyio.to_thread.run_sync(
            lambda: _get_store().save_custom_case(title, capability, req_obj, notes=notes, case_id=case_id)
        )
    except ValueError as exc:
        return JSONResponse(status_code=422, content={"error": "validation_error", "detail": str(exc)})
    return JSONResponse(status_code=200, content={"case": saved})


@app.delete("/api/custom-cases/{case_id}")
async def api_delete_custom_case(case_id: str) -> JSONResponse:
    try:
        deleted = await anyio.to_thread.run_sync(lambda: _get_store().delete_custom_case(case_id))
    except ValueError as exc:
        return JSONResponse(status_code=422, content={"error": "validation_error", "detail": str(exc)})
    if not deleted:
        return JSONResponse(status_code=404, content={"error": "not_found", "detail": f"Unknown custom case {case_id!r}"})
    return JSONResponse(status_code=200, content={"deleted": True, "case_id": case_id})


@app.get("/api/repair/config")
async def api_repair_config() -> JSONResponse:
    return JSONResponse(content=repair_config())


@app.post("/api/repair")
async def api_repair(request: Request) -> JSONResponse:
    """Draft a repair for a VIOLATED artifact. The draft is PROPOSED only; KAI must re-verify it."""
    try:
        payload = await request.json()
    except ValueError as exc:
        return JSONResponse(status_code=422, content={"error": "invalid_json", "detail": str(exc)})
    if not isinstance(payload, dict):
        return JSONResponse(status_code=422, content={"error": "validation_error", "detail": "Expected JSON object"})
    try:
        result = await anyio.to_thread.run_sync(
            lambda: run_repair(
                payload.get("request"),
                payload.get("report"),
                repo_root=REPO_ROOT,
                data_dir=_data_dir(),
            )
        )
    except RepairError as exc:
        return JSONResponse(status_code=422, content={"error": "not_repairable", "detail": str(exc)})
    return JSONResponse(status_code=200, content=result)


@app.get("/api/history")
async def api_list_history(
    limit: int = 200,
    engine: str | None = None,
    status: str | None = None,
    source: str | None = None,
) -> JSONResponse:
    runs = await anyio.to_thread.run_sync(
        lambda: _get_store().list_runs(limit=limit, engine=engine, status=status, source=source)
    )
    return JSONResponse(content={"total": len(runs), "runs": runs})


@app.delete("/api/history")
async def api_clear_history() -> JSONResponse:
    cleared = await anyio.to_thread.run_sync(lambda: _get_store().clear_runs())
    return JSONResponse(status_code=200, content={"cleared": cleared})


@app.get("/api/metrics")
async def api_metrics(engine: str | None = None, source: str | None = None) -> JSONResponse:
    def _compute() -> dict[str, Any]:
        store = _get_store()
        runs = store.list_runs(limit=0, engine=engine, source=source)
        return store.compute_metrics(runs)

    metrics = await anyio.to_thread.run_sync(_compute)
    return JSONResponse(status_code=200, content=metrics)


@app.get("/api/history/export")
async def api_export_history(
    format: str = "csv",
    engine: str | None = None,
    status: str | None = None,
    source: str | None = None,
) -> Response:
    fmt = format.strip().lower()
    if fmt not in ("csv", "json"):
        return JSONResponse(status_code=422, content={"error": "validation_error", "detail": "format must be csv or json"})

    def _export() -> tuple[str, str]:
        store = _get_store()
        runs = store.list_runs(limit=0, engine=engine, status=status, source=source)
        if fmt == "json":
            return json.dumps({"total": len(runs), "runs": runs}, indent=2, ensure_ascii=False) + "\n", "application/json"
        return store.export_runs_csv(runs), "text/csv; charset=utf-8"

    content, media_type = await anyio.to_thread.run_sync(_export)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="kai_runs.{fmt}"'},
    )
