"""M2-04 tests for RegoAdapter: pinned OPA v1.0.0 inside capability-scoped rootfs-m2-v1,
matching and differing concrete decisions, missing tenant predicate violation, and
undefined Rego decision returning INCONCLUSIVE unless explicitly modeled.
"""
from __future__ import annotations

import json

from kai_verifier.adapters.base import execute_verification
from kai_verifier.adapters.rego import RegoAdapter
from kai_verifier.admission import BoundedAdmissionController
from kai_verifier.conformance import assert_adapter_conformance
from kai_verifier.models import AssuranceClass, VerdictStatus, VerificationRequest

APPROVED_REGO = """package authz

default allow := false

allow if {
    input.role in data.allowed_roles[input.action]
    input.user_tenant == input.resource_tenant
}
"""


def _rego_req(
    candidate_rego: str,
    input_obj: dict,
    approved_decision: bool | None = None,
    include_approved_policy: bool = True,
    undefined_interpretation: dict | None = None,
) -> VerificationRequest:
    spec_json: dict = {
        "decision_path": "data.authz.allow",
        "data": {"allowed_roles": {"read_invoice": ["analyst", "admin"]}},
        "input": input_obj,
    }
    if approved_decision is not None:
        spec_json["approved_decision"] = approved_decision
    if undefined_interpretation is not None:
        spec_json["undefined_interpretation"] = undefined_interpretation

    spec_files = [{"path": "eval_spec.json", "content": json.dumps(spec_json)}]
    if include_approved_policy:
        spec_files.append({"path": "approved.rego", "content": APPROVED_REGO})

    return VerificationRequest.model_validate(
        {
            "contract_version": "1.0",
            "artifact": {
                "kind": "rego",
                "entrypoint": "data.authz.allow",
                "files": [{"path": "candidate.rego", "content": candidate_rego}],
            },
            "specification": {
                "id": "REGO-AUTHZ-V1",
                "format": "rego_equiv_v1",
                "supplied_by": "iam-owner",
                "files": spec_files,
            },
            "obligations": [{"id": "REGO-001", "description": "Policy decision equivalence on concrete input"}],
            "scope": {"entrypoint": "data.authz.allow"},
            "options": {"engine": "opa", "timeout_ms": 10_000},
        }
    )


def test_rego_conformance_matching_missing_tenant_and_undefined_decision():
    adapter = RegoAdapter()
    ctrl = BoundedAdmissionController()

    cross_tenant_input = {
        "role": "analyst",
        "action": "read_invoice",
        "user_tenant": "tenant_alpha",
        "resource_tenant": "tenant_beta",
    }

    # 1. Matching compliant policy -> CHECKED_INSTANCE (in rootfs-m2-v1, retaining rootfs-m0-v1 untouched!)
    req_ok = _rego_req(APPROVED_REGO, cross_tenant_input)
    assert_adapter_conformance(adapter, req_ok)
    rep_ok = execute_verification(adapter, req_ok, ctrl)
    assert rep_ok.overall_status == VerdictStatus.CHECKED_INSTANCE
    assert rep_ok.results[0].assurance == AssuranceClass.INSTANCE_VALIDATION
    assert rep_ok.all_requested_properties_proven is False
    assert rep_ok.evidence.worker_image_id == "rootfs-m2-v1"
    assert rep_ok.evidence.extra["decision_path"] == "data.authz.allow"

    # 2. Defective candidate missing tenant predicate (`input.user_tenant == input.resource_tenant`) -> VIOLATED!
    missing_tenant_rego = """package authz

default allow := false

allow if {
    input.role in data.allowed_roles[input.action]
}
"""
    rep_bad = execute_verification(adapter, _rego_req(missing_tenant_rego, cross_tenant_input), ctrl)
    assert rep_bad.overall_status == VerdictStatus.VIOLATED
    cex = rep_bad.results[0].counterexamples[0]
    assert cex.expected is False
    assert cex.actual is True
    assert cex.input == cross_tenant_input

    # 3. Undefined candidate decision (no `default allow := false` when rule fails) -> INCONCLUSIVE!
    undefined_rego = """package authz

allow if {
    input.role == "superadmin"
    input.user_tenant == input.resource_tenant
}
"""
    rep_undef = execute_verification(adapter, _rego_req(undefined_rego, cross_tenant_input), ctrl)
    assert rep_undef.overall_status == VerdictStatus.INCONCLUSIVE
    assert rep_undef.all_requested_properties_proven is False

    # 4. When explicit undefined_interpretation models undefined as false, concrete comparison succeeds -> CHECKED_INSTANCE
    rep_modeled = execute_verification(
        adapter,
        _rego_req(
            undefined_rego,
            cross_tenant_input,
            undefined_interpretation={"treat_undefined_as": False},
        ),
        ctrl,
    )
    assert rep_modeled.overall_status == VerdictStatus.CHECKED_INSTANCE
