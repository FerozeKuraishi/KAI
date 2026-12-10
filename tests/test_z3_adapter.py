"""M1-03 tests for Z3ConstraintAdapter: M0 expression models, numeric sort boundaries,
intermediate int32 overflow, unsupported constructs, unknown/timeout, and witness validation.
"""
from __future__ import annotations

import json

from kai_verifier.adapters.base import RawVerificationOutcome, execute_verification
from kai_verifier.adapters.z3_constraints import Z3ConstraintAdapter
from kai_verifier.admission import BoundedAdmissionController
from kai_verifier.conformance import assert_adapter_conformance
from kai_verifier.models import VerdictStatus, VerificationRequest
from worker.runner import WorkerResult


def _build_z3_request(
    model_doc: dict,
    spec_doc: dict,
    obligation_ids: list[str] | None = None,
    formal_assumptions: list[dict] | None = None,
    timeout_ms: int = 10_000,
) -> VerificationRequest:
    oids = obligation_ids or list(spec_doc.get("assertions", {}).keys()) or ["AUTH-001"]
    payload = {
        "contract_version": "1.0",
        "artifact": {
            "kind": "z3_expression",
            "entrypoint": "Authorization.approve_expr",
            "files": [{"path": "model.json", "content": json.dumps(model_doc)}],
        },
        "specification": {
            "id": "AUTH-EXPR-V1",
            "format": "z3_typed_v1",
            "supplied_by": "FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md §8",
            "files": [{"path": "spec.json", "content": json.dumps(spec_doc)}],
        },
        "obligations": [{"id": oid, "description": f"Obligation {oid}"} for oid in oids],
        "scope": {
            "entrypoint": "Authorization.approve_expr",
            "formal_assumptions": formal_assumptions or [],
        },
        "options": {"engine": "z3", "timeout_ms": timeout_ms},
    }
    return VerificationRequest.model_validate(payload)


def _m0_spec(contradictory: bool = False) -> dict:
    c0 = {"const": 0, "type": "int32"}
    pre = [
        {"op": "le", "args": [c0, {"var": "reserved"}]},
        {"op": "le", "args": [{"var": "reserved"}, {"var": "limit"}]},
        {"op": "lt", "args": [c0, {"var": "amount"}]},
    ]
    if contradictory:
        pre.append({"op": "le", "args": [{"var": "amount"}, c0]})
    return {
        "preconditions": pre,
        "assertions": {
            "AUTH-001": {
                "property": {
                    "op": "iff",
                    "args": [
                        {"var": "result"},
                        {
                            "op": "le",
                            "args": [
                                {"var": "amount"},
                                {"op": "sub", "args": [{"var": "limit"}, {"var": "reserved"}]},
                            ],
                        },
                    ],
                }
            }
        },
    }


def test_z3_adapter_conformance_and_m0_models():
    adapter = Z3ConstraintAdapter()
    ctrl = BoundedAdmissionController()

    corrected_model = {
        "variables": [
            {"name": "limit", "type": "int32"},
            {"name": "reserved", "type": "int32"},
            {"name": "amount", "type": "int32"},
        ],
        "numeric_mode": {"int32_overflow": "checked"},
        "definitions": {
            "result": {
                "op": "le",
                "args": [
                    {"var": "amount"},
                    {"op": "sub", "args": [{"var": "limit"}, {"var": "reserved"}]},
                ],
            }
        },
    }
    req_ok = _build_z3_request(corrected_model, _m0_spec())
    assert_adapter_conformance(adapter, req_ok)

    rep_ok = execute_verification(adapter, req_ok, ctrl)
    assert rep_ok.overall_status == VerdictStatus.PROVEN
    assert rep_ok.all_requested_properties_proven is True
    assert rep_ok.results[0].verified_artifact == "z3_expression_model"
    assert rep_ok.evidence.extra["verified_artifact"] == "z3_expression_model"

    defective_model = {
        **corrected_model,
        "definitions": {
            "result": {"op": "le", "args": [{"var": "amount"}, {"var": "limit"}]}
        },
    }
    req_bad = _build_z3_request(defective_model, _m0_spec())
    rep_bad = execute_verification(adapter, req_bad, ctrl)
    assert rep_bad.overall_status == VerdictStatus.VIOLATED
    assert rep_bad.all_requested_properties_proven is False
    assert rep_bad.results[0].witness_validated is True
    w = rep_bad.results[0].counterexamples[0].input
    assert 0 <= w["reserved"] <= w["limit"] and w["amount"] > 0
    assert (w["amount"] <= w["limit"]) != (w["amount"] <= w["limit"] - w["reserved"])

    # Contradictory domain vacuity control -> INCONCLUSIVE
    req_vac = _build_z3_request(defective_model, _m0_spec(contradictory=True))
    rep_vac = execute_verification(adapter, req_vac, ctrl)
    assert rep_vac.overall_status == VerdictStatus.INCONCLUSIVE
    assert rep_vac.all_requested_properties_proven is False


def test_z3_numeric_boundaries_and_intermediate_overflow():
    adapter = Z3ConstraintAdapter()
    ctrl = BoundedAdmissionController()

    # 1. math_int: unbounded addition a + b >= a for a >= 0, b >= 0 is PROVEN
    math_model = {
        "variables": [{"name": "a", "type": "math_int"}, {"name": "b", "type": "math_int"}],
        "definitions": {"sum_ab": {"op": "add", "args": [{"var": "a"}, {"var": "b"}]}},
    }
    math_spec = {
        "preconditions": [
            {"op": "le", "args": [{"const": 0, "type": "math_int"}, {"var": "a"}]},
            {"op": "le", "args": [{"const": 0, "type": "math_int"}, {"var": "b"}]},
        ],
        "assertions": {
            "SUM-1": {"property": {"op": "ge", "args": [{"var": "sum_ab"}, {"var": "a"}]}}
        },
    }
    rep_math = execute_verification(adapter, _build_z3_request(math_model, math_spec), ctrl)
    assert rep_math.overall_status == VerdictStatus.PROVEN

    # 2. int32 checked mode: intermediate overflow (a + b) - b == a fails when a + b > 2147483647!
    int32_checked_model = {
        "variables": [{"name": "a", "type": "int32"}, {"name": "b", "type": "int32"}],
        "numeric_mode": {"int32_overflow": "checked"},
        "definitions": {
            "roundtrip": {
                "op": "sub",
                "args": [{"op": "add", "args": [{"var": "a"}, {"var": "b"}]}, {"var": "b"}],
            }
        },
    }
    int32_spec = {
        "preconditions": [
            {"op": "le", "args": [{"const": 0, "type": "int32"}, {"var": "a"}]},
            {"op": "le", "args": [{"const": 0, "type": "int32"}, {"var": "b"}]},
        ],
        "assertions": {
            "RT-1": {"property": {"op": "eq", "args": [{"var": "roundtrip"}, {"var": "a"}]}}
        },
    }
    rep_ovf = execute_verification(adapter, _build_z3_request(int32_checked_model, int32_spec), ctrl)
    assert rep_ovf.overall_status == VerdictStatus.VIOLATED
    assert rep_ovf.results[0].witness_validated is True
    assert rep_ovf.results[0].counterexamples[0].actual == "int32_overflow"

    # 3. int32 wrap32 BitVec mode: (a + b) - b == a DOES hold modulo 2^32, while (a + b) >= a is VIOLATED!
    int32_wrap_model = {
        **int32_checked_model,
        "numeric_mode": {"int32_overflow": "wrap32"},
        "definitions": {
            "sum_ab": {"op": "add", "args": [{"var": "a"}, {"var": "b"}]},
            "roundtrip": {
                "op": "sub",
                "args": [{"op": "add", "args": [{"var": "a"}, {"var": "b"}]}, {"var": "b"}],
            },
        },
    }
    wrap_spec = {
        "preconditions": int32_spec["preconditions"],
        "assertions": {
            "WRAP-EQ": {"property": {"op": "eq", "args": [{"var": "roundtrip"}, {"var": "a"}]}},
            "WRAP-MONO": {"property": {"op": "ge", "args": [{"var": "sum_ab"}, {"var": "a"}]}},
        },
    }
    rep_wrap = execute_verification(
        adapter,
        _build_z3_request(int32_wrap_model, wrap_spec, obligation_ids=["WRAP-EQ", "WRAP-MONO"]),
        ctrl,
    )
    by_id = {r.id: r for r in rep_wrap.results}
    assert by_id["WRAP-EQ"].status == VerdictStatus.PROVEN
    assert by_id["WRAP-MONO"].status == VerdictStatus.VIOLATED
    assert by_id["WRAP-MONO"].witness_validated is True


def test_z3_unsupported_unknown_unreachable_and_witness_disagreement():
    adapter = Z3ConstraintAdapter()
    ctrl = BoundedAdmissionController()

    # Unsupported operator 'div' -> UNSUPPORTED
    bad_op_model = {
        "variables": [{"name": "x", "type": "math_int"}],
        "definitions": {"y": {"op": "div", "args": [{"var": "x"}, {"const": 2}]}},
    }
    spec_simple = {"preconditions": [], "assertions": {"OB-1": {"property": {"const": True}}}}
    rep_unsup = execute_verification(adapter, _build_z3_request(bad_op_model, spec_simple), ctrl)
    assert rep_unsup.overall_status == VerdictStatus.UNSUPPORTED

    # Unmapped obligation ID -> UNSUPPORTED
    valid_model = {"variables": [{"name": "x", "type": "math_int"}], "definitions": {}}
    rep_unmapped = execute_verification(
        adapter,
        _build_z3_request(valid_model, spec_simple, obligation_ids=["UNMAPPED-99"]),
        ctrl,
    )
    assert rep_unmapped.overall_status == VerdictStatus.UNSUPPORTED

    # Controlled unknown solver outcome -> INCONCLUSIVE
    unknown_model = {**valid_model, "simulate_solver_unknown": True}
    rep_unk = execute_verification(adapter, _build_z3_request(unknown_model, spec_simple), ctrl)
    assert rep_unk.overall_status == VerdictStatus.INCONCLUSIVE

    # Witness disagreement test: forge a bogus SAT witness where P(w) is actually True -> must emit ERROR!
    req_ok = _build_z3_request(
        {
            "variables": [
                {"name": "limit", "type": "int32"},
                {"name": "reserved", "type": "int32"},
                {"name": "amount", "type": "int32"},
            ],
            "definitions": {
                "result": {"op": "le", "args": [{"var": "amount"}, {"var": "limit"}]}
            },
        },
        _m0_spec(),
    )
    prepared = adapter.prepare(req_ok)
    bogus_payload = {
        "z3_version": "4.13.4",
        "python_version": "3.12.8",
        "overflow_mode": "checked",
        "domain_check": "sat",
        "results": {
            "AUTH-001": {
                "solver_outcome": "sat",
                # On limit=10, reserved=0, amount=5: amount<=limit is True AND amount<=limit-reserved is True!
                "witness": {"limit": 10, "reserved": 0, "amount": 5},
            }
        },
    }
    forged_wr = WorkerResult(
        argv=prepared.worker_argv,
        input_bundle_hash="sha256:" + "1" * 64,
        image_id="rootfs-m0-v1",
        rootfs_digest="sha256:" + "2" * 64,
        exit_code=0,
        timed_out=False,
        stdout=json.dumps(bogus_payload),
        stderr="",
        stdout_truncated=False,
        stderr_truncated=False,
        elapsed_ms=10,
    )
    norm = adapter.normalize(req_ok, prepared, RawVerificationOutcome(worker_result=forged_wr, parsed_payload=bogus_payload))
    assert norm[0].status == VerdictStatus.ERROR
    assert norm[0].witness_validated is False
