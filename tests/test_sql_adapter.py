"""M2-01 tests for SQLAdapter: tenant isolation proof, missing filter, OR-precedence
public-row tenant bypass, witness validation, and fail-closed unsupported SQL constructs.
"""
from __future__ import annotations

import json

from kai_verifier.adapters.base import execute_verification
from kai_verifier.adapters.sql import SQLAdapter
from kai_verifier.admission import BoundedAdmissionController
from kai_verifier.conformance import assert_adapter_conformance
from kai_verifier.models import VerdictStatus, VerificationRequest


def _sql_req(sql: str, spec_overrides: dict | None = None) -> VerificationRequest:
    spec = {
        "dialect": "postgres",
        "table": "documents",
        "columns": {
            "id": "int",
            "tenant_id": "string",
            "is_public": "bool",
            "amount": "int",
        },
        "tenant_column": "tenant_id",
        "parameters": {"t": "string"},
        "caller_tenant_param": "t",
        "non_null_columns": True,
        "obligations": {"SQL-ISO-1": {"kind": "tenant_isolation"}},
    }
    if spec_overrides:
        spec.update(spec_overrides)

    return VerificationRequest.model_validate(
        {
            "contract_version": "1.0",
            "artifact": {
                "kind": "sql",
                "entrypoint": "documents.list_for_tenant",
                "files": [{"path": "query.sql", "content": sql}],
            },
            "specification": {
                "id": "DOC-TENANT-V1",
                "format": "sql_isolation_v1",
                "supplied_by": "security-spec",
                "files": [{"path": "isolation.json", "content": json.dumps(spec)}],
            },
            "obligations": [{"id": "SQL-ISO-1", "description": "Selected rows belong to caller tenant"}],
            "scope": {"entrypoint": "documents.list_for_tenant"},
            "options": {"engine": "sql", "timeout_ms": 15_000},
        }
    )


def test_sql_conformance_proven_missing_filter_and_or_precedence_bypass():
    adapter = SQLAdapter()
    ctrl = BoundedAdmissionController()

    # 1. Properly parenthesized tenant filter -> PROVEN
    req_ok = _sql_req("SELECT id, amount FROM documents WHERE tenant_id = :t AND (is_public = true OR amount > 0)")
    assert_adapter_conformance(adapter, req_ok)
    rep_ok = execute_verification(adapter, req_ok, ctrl)
    assert rep_ok.overall_status == VerdictStatus.PROVEN
    assert rep_ok.all_requested_properties_proven is True

    # 2. Classic OR-precedence tenant bypass (`WHERE tenant_id = :t OR is_public = true`) -> VIOLATED!
    req_bypass = _sql_req("SELECT id, amount FROM documents WHERE tenant_id = :t OR is_public = true")
    rep_bypass = execute_verification(adapter, req_bypass, ctrl)
    assert rep_bypass.overall_status == VerdictStatus.VIOLATED
    assert rep_bypass.results[0].witness_validated is True
    w = rep_bypass.results[0].counterexamples[0].input
    assert w["selected_row"]["is_public"] is True
    assert w["selected_row"]["tenant_id"] != w["caller_tenant"]
    assert w["bound_parameters"]["t"] == w["caller_tenant"]

    # 3. Missing tenant filter completely -> VIOLATED with witness
    rep_missing = execute_verification(adapter, _sql_req("SELECT id FROM documents WHERE amount > 10"), ctrl)
    assert rep_missing.overall_status == VerdictStatus.VIOLATED
    assert rep_missing.results[0].witness_validated is True

    # 4. Contradictory WHERE predicate -> INCONCLUSIVE (vacuous query guard)
    rep_vac = execute_verification(
        adapter,
        _sql_req("SELECT id FROM documents WHERE tenant_id = :t AND amount > 10 AND amount < 5"),
        ctrl,
    )
    assert rep_vac.overall_status == VerdictStatus.INCONCLUSIVE


def test_sql_rejects_null_joins_aggregates_and_unsupported_operators():
    adapter = SQLAdapter()
    ctrl = BoundedAdmissionController()

    for unsup_sql in [
        "SELECT id FROM documents WHERE tenant_id = :t OR tenant_id IS NULL",
        "SELECT d.id FROM documents d JOIN tenants t ON d.tenant_id = t.id WHERE d.tenant_id = :t",
        "SELECT COUNT(*) FROM documents WHERE tenant_id = :t",
        "SELECT DISTINCT id FROM documents WHERE tenant_id = :t",
        "SELECT id FROM documents WHERE tenant_id LIKE :t",
    ]:
        rep = execute_verification(adapter, _sql_req(unsup_sql), ctrl)
        assert rep.overall_status == VerdictStatus.UNSUPPORTED, f"Expected UNSUPPORTED for {unsup_sql}"
        assert rep.all_requested_properties_proven is False
