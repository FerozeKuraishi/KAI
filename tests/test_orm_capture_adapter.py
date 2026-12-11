"""M2-05 tests for ORMCaptureAdapter: correct tenant binding (PROVEN over captured path),
another tenant's binding (VIOLATED with witness), and missing identity provenance (INCONCLUSIVE).
"""
from __future__ import annotations

import json

from kai_verifier.adapters.base import execute_verification
from kai_verifier.adapters.orm_capture import ORMCaptureAdapter
from kai_verifier.admission import BoundedAdmissionController
from kai_verifier.conformance import assert_adapter_conformance
from kai_verifier.models import VerdictStatus, VerificationRequest


def _orm_req(bound_tenant: str, provenance: dict | None, sql: str | None = None) -> VerificationRequest:
    capture = {
        "captured_path": "InvoiceRepository.findActiveByTenant(String)#L48",
        "emitted_sql": sql or "SELECT id, total_cents FROM invoices WHERE tenant_id = :t_param AND total_cents > 0",
        "bound_parameters": {"t_param": bound_tenant},
        "identity_provenance": provenance,
    }
    spec = {
        "dialect": "postgres",
        "table": "invoices",
        "columns": {"id": "int", "tenant_id": "string", "total_cents": "int"},
        "tenant_column": "tenant_id",
        "parameters": {"t_param": "string"},
        "required_tenant_parameter": "t_param",
        "non_null_columns": True,
    }
    return VerificationRequest.model_validate(
        {
            "contract_version": "1.0",
            "artifact": {
                "kind": "orm_capture",
                "entrypoint": "InvoiceRepository.findActiveByTenant",
                "files": [{"path": "capture.json", "content": json.dumps(capture)}],
            },
            "specification": {
                "id": "ORM-INVOICE-V1",
                "format": "orm_binding_v1",
                "supplied_by": "app-sec",
                "files": [{"path": "binding_spec.json", "content": json.dumps(spec)}],
            },
            "obligations": [{"id": "ORM-ISO-1", "description": "Captured ORM query tenant isolation"}],
            "scope": {"entrypoint": "InvoiceRepository.findActiveByTenant"},
            "options": {"engine": "orm_capture", "timeout_ms": 15_000},
        }
    )


def test_orm_capture_conformance_correct_binding_wrong_tenant_and_missing_provenance():
    adapter = ORMCaptureAdapter()
    ctrl = BoundedAdmissionController()

    valid_prov = {
        "authenticated_tenant": "tenant_alpha",
        "source": "SecurityContext.jwt.tid",
        "verified_binding_chain": True,
    }

    # 1. Correct tenant binding matching authenticated principal -> PROVEN (scoped to captured path)
    req_ok = _orm_req("tenant_alpha", valid_prov)
    assert_adapter_conformance(adapter, req_ok)
    rep_ok = execute_verification(adapter, req_ok, ctrl)
    assert rep_ok.overall_status == VerdictStatus.PROVEN
    assert rep_ok.results[0].verified_artifact == "orm_captured_query_path"
    assert "InvoiceRepository.findActiveByTenant(String)#L48" in rep_ok.results[0].scope
    assert any("does not prove end-to-end" in lim.lower() for lim in rep_ok.limitations)

    # 2. Bound parameter holds ANOTHER tenant's ID ('tenant_beta' while caller is 'tenant_alpha') -> VIOLATED!
    rep_cross = execute_verification(adapter, _orm_req("tenant_beta", valid_prov), ctrl)
    assert rep_cross.overall_status == VerdictStatus.VIOLATED
    assert rep_cross.results[0].witness_validated is True
    w = rep_cross.results[0].counterexamples[0].input
    assert w["caller_tenant"] == "tenant_alpha"
    assert w["selected_row"]["tenant_id"] == "tenant_beta"

    # 3. Missing identity provenance -> INCONCLUSIVE (note: execute_verification enforces non-pass when worker is skipped!)
    req_noprov = _orm_req("tenant_alpha", None)
    # Call prepare + verify + normalize or execute_verification:
    # Note in execute_verification, when worker_result is None because provenance was missing, ensure status is INCONCLUSIVE!
    rep_noprov = execute_verification(adapter, req_noprov, ctrl)
    assert rep_noprov.overall_status == VerdictStatus.INCONCLUSIVE
    assert rep_noprov.all_requested_properties_proven is False
