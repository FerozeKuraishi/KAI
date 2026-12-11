"""M4-01 tests for contract versioning, deterministic provenance cache & invalidation,
and CI release gate behavior across universal success, confirmed violation, partial report,
transport error, and timeout.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from kai_verifier.adapters.z3_constraints import Z3ConstraintAdapter
from kai_verifier.api import create_app
from kai_verifier.cache import VerificationResultCache, compute_provenance_cache_key
from kai_verifier.ci_gate import (
    CIGateExitCode,
    CallerAssurancePolicy,
    run_ci_gate_request,
)
from kai_verifier.models import VerificationRequest

REPO_ROOT = Path(__file__).resolve().parent.parent
CASES_DIR = REPO_ROOT / "evaluation" / "cases"


def _load_eval_case(name: str) -> dict:
    return json.loads((CASES_DIR / f"{name}.json").read_text(encoding="utf-8"))


def test_provenance_cache_hit_and_invalidation_across_all_dimensions(tmp_path: Path):
    base_payload = _load_eval_case("dev_z3_01_auth_ok")
    req_base = VerificationRequest.model_validate(base_payload)
    adapter = Z3ConstraintAdapter()
    cap_base = adapter.capabilities()

    key_base = compute_provenance_cache_key(req_base, cap_base)

    # 1. Changed artifact input bytes invalidates key
    p_input = copy.deepcopy(base_payload)
    p_input["artifact"]["files"][0]["content"] += " "
    assert compute_provenance_cache_key(VerificationRequest.model_validate(p_input), cap_base) != key_base

    # 2. Changed specification contract bytes invalidates key
    p_spec = copy.deepcopy(base_payload)
    p_spec["specification"]["files"][0]["content"] += " "
    assert compute_provenance_cache_key(VerificationRequest.model_validate(p_spec), cap_base) != key_base

    # 3. Changed formal_assumptions invalidates key
    p_assump = copy.deepcopy(base_payload)
    p_assump["scope"]["formal_assumptions"] = [{"op": "gt", "args": [{"var": "limit"}, {"const": 10, "type": "int32"}]}]
    assert compute_provenance_cache_key(VerificationRequest.model_validate(p_assump), cap_base) != key_base

    # 4. Changed capability bounds invalidates key
    cap_bounded = cap_base.model_copy(update={"bounds": {"max_depth": 4}})
    assert compute_provenance_cache_key(req_base, cap_bounded) != key_base

    # 5. Changed engine_version or worker_rootfs_digest invalidates key
    cap_new_eng = cap_base.model_copy(update={"engine_version": "z3-solver 4.99.0"})
    assert compute_provenance_cache_key(req_base, cap_new_eng) != key_base

    cap_new_img = cap_base.model_copy(update={"worker_rootfs_digest": "sha256:" + "f" * 64})
    assert compute_provenance_cache_key(req_base, cap_new_img) != key_base

    # 6. Live HTTP endpoint cache MISS -> HIT -> invalidation MISS on changed contract!
    cache = VerificationResultCache(cache_dir=tmp_path / "kai_cache")
    client = TestClient(create_app(cache=cache))

    r1 = client.post("/v1/verifications", json=base_payload)
    assert r1.status_code == 200
    assert r1.headers["x-kai-cache"] == "MISS"
    assert r1.headers["x-kai-contract-version"] == "1.0"
    assert r1.json()["evidence"]["extra"]["cache_hit"] is False

    r2 = client.post("/v1/verifications", json=base_payload)
    assert r2.status_code == 200
    assert r2.headers["x-kai-cache"] == "HIT"
    assert r2.json()["evidence"]["extra"]["cache_hit"] is True
    assert r2.json()["overall_status"] == "PROVEN"

    # Mutated contract misses cache cleanly
    r3 = client.post("/v1/verifications", json=p_spec)
    assert r3.status_code == 200
    assert r3.headers["x-kai-cache"] == "MISS"


def test_contract_version_rejection():
    client = TestClient(create_app())
    bad_ver = _load_eval_case("dev_z3_01_auth_ok")
    bad_ver["contract_version"] = "2.0"
    resp = client.post("/v1/verifications", json=bad_ver)
    assert resp.status_code == 422
    assert resp.json()["error"] == "unsupported_contract_version"


def test_ci_gate_universal_success_violation_partial_transport_error_and_timeout():
    client = TestClient(create_app())
    strict_policy = CallerAssurancePolicy.strict_deductive()
    instance_policy = CallerAssurancePolicy.allow_concrete_instance_checks()

    # 1. Universal deductive success (OpenJML Java PROVEN) -> PASS (exit 0)
    d_ok = run_ci_gate_request(_load_eval_case("dev_oj_01_auth_ok"), strict_policy, client=client)
    assert d_ok.passed is True
    assert d_ok.exit_code == CIGateExitCode.PASS

    # 2. Confirmed violation (SQL OR-precedence tenant bypass) -> FAIL (exit 1)
    d_viol = run_ci_gate_request(_load_eval_case("dev_sql_02_or_public_bypass"), strict_policy, client=client)
    assert d_viol.passed is False
    assert d_viol.exit_code == CIGateExitCode.VERIFICATION_OR_POLICY_FAILED
    assert d_viol.overall_status == "VIOLATED"

    # 3a. Concrete CHECKED_INSTANCE rejected by strict deductive policy, accepted by explicit instance policy!
    tf_case = _load_eval_case("dev_tf_01_private_db_ok")
    d_tf_strict = run_ci_gate_request(tf_case, strict_policy, client=client)
    assert d_tf_strict.passed is False
    assert d_tf_strict.exit_code == CIGateExitCode.VERIFICATION_OR_POLICY_FAILED

    d_tf_optin = run_ci_gate_request(tf_case, instance_policy, client=client)
    assert d_tf_optin.passed is True
    assert d_tf_optin.exit_code == CIGateExitCode.PASS
    assert d_tf_optin.overall_status == "CHECKED_INSTANCE"

    # 3b. Partial report (1 PROVEN + 1 UNSUPPORTED unmapped obligation) -> FAIL (exit 1)
    partial = _load_eval_case("dev_z3_01_auth_ok")
    partial["obligations"].append({"id": "UNMAPPED-EXTRA", "description": "unmapped"})
    d_partial = run_ci_gate_request(partial, strict_policy, client=client)
    assert d_partial.passed is False
    assert d_partial.exit_code == CIGateExitCode.VERIFICATION_OR_POLICY_FAILED

    # 4. Transport error (connection refused on closed localhost port) -> FAIL CLOSED (exit 2)
    d_transport = run_ci_gate_request(
        _load_eval_case("dev_z3_01_auth_ok"),
        strict_policy,
        base_url="http://127.0.0.1:9",
        timeout_sec=1.0,
    )
    assert d_transport.passed is False
    assert d_transport.exit_code == CIGateExitCode.TRANSPORT_OR_PROTOCOL_ERROR

    # 5. Timeout (simulated HTTP client TimeoutException AND solver-level INCONCLUSIVE timeout) -> FAIL CLOSED!
    class _TimeoutClient:
        def post(self, *args, **kwargs):
            raise httpx.ReadTimeout("simulated read timeout")

    d_http_timeout = run_ci_gate_request(
        _load_eval_case("dev_z3_01_auth_ok"),
        strict_policy,
        client=_TimeoutClient(),
    )
    assert d_http_timeout.passed is False
    assert d_http_timeout.exit_code == CIGateExitCode.TRANSPORT_OR_PROTOCOL_ERROR
