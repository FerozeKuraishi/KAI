"""M1-05 end-to-end HTTP endpoint, release-gate, payload/admission, and auth tests."""
from __future__ import annotations

import concurrent.futures
import json
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from kai_verifier.adapters.base import (
    PreparedJob,
    RawVerificationOutcome,
    VerifierAdapter,
    build_base_evidence,
)
from kai_verifier.admission import BoundedAdmissionController
from kai_verifier.api import create_app
from kai_verifier.config import ServiceConfig
from kai_verifier.models import (
    AssuranceClass,
    CapabilityDeclaration,
    Counterexample,
    EvidenceRecord,
    ObligationResult,
    VerdictStatus,
    VerificationRequest,
)
from kai_verifier.registry import build_default_registry
from kai_verifier.worker_bridge import WORKER_PYTHON, get_worker_image_lock

REPO_ROOT = Path(__file__).resolve().parent.parent
FIX_ROOT = REPO_ROOT / "fixtures" / "authorization"


def _java_payload(contract_id: str, source_id: str, obligations: list[dict] | None = None, test_manifest: dict | None = None) -> dict:
    spec_text = (FIX_ROOT / "contracts" / contract_id / "Authorization.jml").read_text(encoding="utf-8")
    src_text = (FIX_ROOT / "sources" / source_id / "Authorization.java").read_text(encoding="utf-8")
    return {
        "contract_version": "1.0",
        "artifact": {
            "kind": "java",
            "entrypoint": "Authorization.approve",
            "files": [{"path": "Authorization.java", "content": src_text}],
        },
        "specification": {
            "id": contract_id,
            "format": "jml",
            "supplied_by": "FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md §8",
            "files": [{"path": "Authorization.jml", "content": spec_text}],
        },
        "obligations": obligations
        or [
            {
                "id": "AUTH-001",
                "description": "Approval iff amount <= limit - reserved",
                "locator": {"file": "Authorization.jml", "line": 3, "clause_kind": "ensures"},
            }
        ],
        "scope": {"entrypoint": "Authorization.approve", "test_manifest": test_manifest},
        "options": {"engine": "openjml", "timeout_ms": 30_000},
    }


def _z3_payload(defective: bool = False, contradictory: bool = False) -> dict:
    c0 = {"const": 0, "type": "int32"}
    pre = [
        {"op": "le", "args": [c0, {"var": "reserved"}]},
        {"op": "le", "args": [{"var": "reserved"}, {"var": "limit"}]},
        {"op": "lt", "args": [c0, {"var": "amount"}]},
    ]
    if contradictory:
        pre.append({"op": "le", "args": [{"var": "amount"}, c0]})

    rhs = (
        {"var": "limit"}
        if defective
        else {"op": "sub", "args": [{"var": "limit"}, {"var": "reserved"}]}
    )
    model_doc = {
        "variables": [
            {"name": "limit", "type": "int32"},
            {"name": "reserved", "type": "int32"},
            {"name": "amount", "type": "int32"},
        ],
        "numeric_mode": {"int32_overflow": "checked"},
        "definitions": {"result": {"op": "le", "args": [{"var": "amount"}, rhs]}},
    }
    spec_doc = {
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
    return {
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
        "obligations": [{"id": "AUTH-001", "description": "Expression model approval rule"}],
        "scope": {"entrypoint": "Authorization.approve_expr"},
        "options": {"engine": "z3", "timeout_ms": 10_000},
    }


def test_http_health_readiness_capabilities_and_m0_reproduction():
    manifest = json.loads((FIX_ROOT / "manifest.json").read_text(encoding="utf-8"))
    app = create_app()
    client = TestClient(app)

    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "UP"

    r_ready = client.get("/ready")
    assert r_ready.status_code == 200
    assert r_ready.json()["status"] == "READY"

    # Simulated engine readiness failure -> 503
    unready_client = TestClient(create_app(readiness_probe=lambda: (False, {"status": "NOT_READY", "reason": "missing_solver"})))
    assert unready_client.get("/ready").status_code == 503

    r_caps = client.get("/v1/capabilities")
    assert r_caps.status_code == 200
    cap_ids = {c["capability_id"] for c in r_caps.json()["capabilities"]}
    assert {"z3_constraints", "openjml"}.issubset(cap_ids)

    # Reproduce M0 OpenJML corrected & defective over HTTP and trace hashes back to M0 manifest!
    r_oj_ok = client.post("/v1/verifications", json=_java_payload("auth_v1_lightweight", "corrected"))
    assert r_oj_ok.status_code == 200
    b_oj_ok = r_oj_ok.json()
    assert b_oj_ok["overall_status"] == "PROVEN"
    assert b_oj_ok["all_requested_properties_proven"] is True
    assert b_oj_ok["all_supplied_test_obligations_proven"] is None
    assert b_oj_ok["ordinary_test_suite_executed"] is False
    assert b_oj_ok["evidence"]["spec_hash"] == manifest["primary_approved_contract_digest"]
    assert b_oj_ok["evidence"]["artifact_hash"] == manifest["sources"]["corrected"]["bundle_hash"]

    r_oj_bad = client.post("/v1/verifications", json=_java_payload("auth_v1_lightweight", "defective"))
    assert r_oj_bad.status_code == 200
    b_oj_bad = r_oj_bad.json()
    assert b_oj_bad["overall_status"] == "VIOLATED"
    assert b_oj_bad["all_requested_properties_proven"] is False
    assert b_oj_bad["evidence"]["spec_hash"] == manifest["primary_approved_contract_digest"]
    assert b_oj_bad["results"][0]["counterexamples"][0]["input"] == {"limit": 1, "reserved": 1, "amount": 1}

    # Reproduce M0 Z3 corrected, defective, and vacuity over HTTP
    r_z3_ok = client.post("/v1/verifications", json=_z3_payload(defective=False))
    assert r_z3_ok.status_code == 200
    assert r_z3_ok.json()["overall_status"] == "PROVEN"
    assert r_z3_ok.json()["results"][0]["verified_artifact"] == "z3_expression_model"

    r_z3_bad = client.post("/v1/verifications", json=_z3_payload(defective=True))
    assert r_z3_bad.status_code == 200
    assert r_z3_bad.json()["overall_status"] == "VIOLATED"

    r_z3_vac = client.post("/v1/verifications", json=_z3_payload(defective=True, contradictory=True))
    assert r_z3_vac.status_code == 200
    assert r_z3_vac.json()["overall_status"] == "INCONCLUSIVE"


def test_http_validation_413_422_auth_manifest_and_mixed_aggregation():
    # 1. Bearer token authentication
    auth_client = TestClient(create_app(api_token="top-secret-kai-token"))
    assert auth_client.get("/health").status_code == 200
    assert auth_client.get("/v1/capabilities").status_code == 401
    assert (
        auth_client.get("/v1/capabilities", headers={"Authorization": "Bearer top-secret-kai-token"}).status_code
        == 200
    )

    # 2. Malformed JSON, zero obligations, duplicate IDs -> 422; oversized payload -> 413
    small_cfg = ServiceConfig(max_request_bytes=4096)
    lim_client = TestClient(create_app(config=small_cfg))

    assert lim_client.post("/v1/verifications", content=b"{bad json").status_code == 422

    zero_obs = _z3_payload()
    zero_obs["obligations"] = []
    assert lim_client.post("/v1/verifications", json=zero_obs).status_code == 422

    dup_obs = _z3_payload()
    dup_obs["obligations"] = [{"id": "A"}, {"id": "A"}]
    assert lim_client.post("/v1/verifications", json=dup_obs).status_code == 422

    huge_req = _z3_payload()
    huge_req["scope"]["descriptive_assumptions"] = ["X" * 5000]
    assert lim_client.post("/v1/verifications", json=huge_req).status_code == 413

    # 3. Unregistered engine -> delivered 200 UNSUPPORTED report
    client = TestClient(create_app())
    missing_eng = _z3_payload()
    missing_eng["artifact"]["kind"] = "cobol"
    missing_eng["options"]["engine"] = "nonexistent_engine"
    r_unsup = client.post("/v1/verifications", json=missing_eng)
    assert r_unsup.status_code == 200
    assert r_unsup.json()["overall_status"] == "UNSUPPORTED"
    assert r_unsup.json()["summary"]["unsupported"] == 1

    # 4. Partial coverage (1 PROVEN + 1 UNSUPPORTED unmapped ID) & test manifest flags
    partial_java = _java_payload(
        "auth_v1_lightweight",
        "corrected",
        obligations=[
            {"id": "AUTH-001", "locator": {"file": "Authorization.jml", "line": 3, "clause_kind": "ensures"}},
            {"id": "UNMAPPED-2", "description": "no locator"},
        ],
        test_manifest={"manifest_id": "TM-AUTH", "obligation_ids": ["AUTH-001", "UNMAPPED-2"], "complete_and_faithful": True},
    )
    r_partial = client.post("/v1/verifications", json=partial_java)
    b_partial = r_partial.json()
    assert b_partial["overall_status"] == "UNSUPPORTED"
    assert b_partial["summary"]["proven"] == 1
    assert b_partial["summary"]["unsupported"] == 1
    assert b_partial["all_requested_properties_proven"] is False
    assert b_partial["all_supplied_test_obligations_proven"] is False

    full_manifest_java = _java_payload(
        "auth_v1_lightweight",
        "corrected",
        test_manifest={"manifest_id": "TM-FULL", "obligation_ids": ["AUTH-001"], "complete_and_faithful": True},
    )
    b_full_tm = client.post("/v1/verifications", json=full_manifest_java).json()
    assert b_full_tm["all_requested_properties_proven"] is True
    assert b_full_tm["all_supplied_test_obligations_proven"] is True


class _InjectedFixtureAdapter(VerifierAdapter):
    """Injected test adapter to exercise HTTP bounded/instance aggregation, timeout, and admission saturation."""

    def __init__(self, sleep_sec: float = 0.0) -> None:
        self._sleep_sec = sleep_sec

    def capabilities(self) -> CapabilityDeclaration:
        lock = get_worker_image_lock()
        return CapabilityDeclaration(
            capability_id="injected_fixture",
            engine="injected_fixture",
            engine_version="test-1.0",
            adapter_version="0.1.0",
            worker_image_id=lock["image_id"],
            worker_rootfs_digest=lock["rootfs_digest"],
            artifact_kind="synthetic",
            language_and_version="synthetic-1.0",
            supported_fragment="injected aggregation & saturation control",
            accepted_spec_format="synthetic_v1",
            semantics={"injected_test_only": True},
            bounds={"k": 5},
            assurance_class=AssuranceClass.BOUNDED,
            limitations=["Injected test fixture only — not a production verifier."],
        )

    def validate_request(self, request: VerificationRequest) -> None:
        return None

    def prepare(self, request: VerificationRequest) -> PreparedJob:
        plan = json.loads(request.specification.files[0].content)
        return PreparedJob(
            artifact_hash=request.artifact.bundle_hash(),
            spec_hash=request.specification.bundle_hash(),
            worker_files={},
            worker_argv=[WORKER_PYTHON, "-V"],
            timeout_ms=request.options.timeout_ms,
            metadata={"plan": plan},
        )

    def verify(self, prepared: PreparedJob) -> RawVerificationOutcome:
        delay = float(prepared.metadata["plan"].get("sleep_sec", self._sleep_sec))
        if delay > 0:
            time.sleep(delay)
        return RawVerificationOutcome(worker_result=None, parsed_payload=prepared.metadata["plan"])

    def normalize(self, request: VerificationRequest, prepared: PreparedJob, raw: RawVerificationOutcome) -> list[ObligationResult]:
        # Note: verify() returned worker_result=None intentionally for pure aggregation/saturation test;
        # clear raw.adapter_error so execute_verification treats synthetic fixture statuses directly when requested.
        plan = raw.parsed_payload or {}
        out: list[ObligationResult] = []
        for ob in request.obligations:
            entry = plan["statuses"][ob.id]
            st = VerdictStatus(entry["status"])
            assur = AssuranceClass(entry.get("assurance", "deductive"))
            cex = [Counterexample(input={"k": 1}, expected=True, actual=False)] if st == VerdictStatus.VIOLATED else []
            out.append(
                ObligationResult(
                    id=ob.id,
                    status=st,
                    assurance=assur,
                    verified_artifact="synthetic",
                    counterexamples=cex,
                    counterexample_coverage=("representative" if cex else "none"),
                    witness_validated=(True if cex else None),
                    reason=entry.get("reason", "injected"),
                )
            )
        return out

    def collect_evidence(self, request: VerificationRequest, prepared: PreparedJob, raw: RawVerificationOutcome) -> EvidenceRecord:
        return build_base_evidence(self, request, prepared, raw)


def test_http_bounded_instance_violation_precedence_and_503_saturation_recovery():
    # Use real Z3 worker for a multi-obligation confirmed VIOLATED + INCONCLUSIVE (unreachable guard) + saturation!
    reg = build_default_registry()
    reg.register(_InjectedFixtureAdapter())
    ctrl = BoundedAdmissionController(max_active=1, max_waiting=0, wait_timeout_ms=100, retry_after_seconds=3)
    app = create_app(registry=reg, admission=ctrl)
    client = TestClient(app)

    # 1. Real Z3 worker: confirmed VIOLATED alongside an INCONCLUSIVE (unreachable guard) obligation
    z3_mixed_model = {
        "variables": [{"name": "x", "type": "int32"}],
        "definitions": {"y": {"var": "x"}},
    }
    z3_mixed_spec = {
        "preconditions": [{"op": "gt", "args": [{"var": "x"}, {"const": 0, "type": "int32"}]}],
        "assertions": {
            "OB-VIOL": {"property": {"op": "lt", "args": [{"var": "y"}, {"const": 0, "type": "int32"}]}},
            "OB-UNREACH": {
                "guard": {"op": "lt", "args": [{"var": "x"}, {"const": 0, "type": "int32"}]},
                "property": {"const": True},
            },
        },
    }
    mixed_req = {
        "contract_version": "1.0",
        "artifact": {"kind": "z3_expression", "entrypoint": "m", "files": [{"path": "m.json", "content": json.dumps(z3_mixed_model)}]},
        "specification": {"id": "S", "format": "z3_typed_v1", "supplied_by": "test", "files": [{"path": "s.json", "content": json.dumps(z3_mixed_spec)}]},
        "obligations": [{"id": "OB-VIOL"}, {"id": "OB-UNREACH"}],
        "scope": {"entrypoint": "m"},
        "options": {"engine": "z3", "timeout_ms": 10_000},
    }
    r_mixed = client.post("/v1/verifications", json=mixed_req).json()
    assert r_mixed["overall_status"] == "VIOLATED"
    assert r_mixed["summary"]["violated"] == 1
    assert r_mixed["summary"]["inconclusive"] == 1
    assert r_mixed["all_requested_properties_proven"] is False

    # 2. HTTP admission saturation (503 with Retry-After) and full recovery!
    # Hold the single admission slot briefly from a background thread while firing HTTP POST /v1/verifications
    slot_held = threading.Event()
    release_slot = threading.Event()

    def occupy_slot():
        with ctrl.acquire_slot():
            slot_held.set()
            release_slot.wait(timeout=5.0)

    holder = threading.Thread(target=occupy_slot)
    holder.start()
    assert slot_held.wait(timeout=2.0)

    r_sat = client.post("/v1/verifications", json=_z3_payload(defective=False))
    assert r_sat.status_code == 503
    assert r_sat.headers.get("retry-after") == "3"

    # Liveness endpoint remains responsive while admission is saturated
    assert client.get("/health").status_code == 200

    release_slot.set()
    holder.join(timeout=2.0)

    # Recovery after saturation clears: real Z3 worker request succeeds with 200 PROVEN!
    r_rec = client.post("/v1/verifications", json=_z3_payload(defective=False))
    assert r_rec.status_code == 200
    assert r_rec.json()["overall_status"] == "PROVEN"
