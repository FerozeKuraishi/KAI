"""M1-04 tests for OpenJMLAdapter across live M0 Java fixtures and fail-closed diagnostics."""
from __future__ import annotations

from pathlib import Path

from kai_verifier.adapters.base import RawVerificationOutcome, execute_verification
from kai_verifier.adapters.openjml import OpenJMLAdapter, openjml_adapter
from kai_verifier.admission import BoundedAdmissionController
from kai_verifier.conformance import assert_adapter_conformance
from kai_verifier.models import VerdictStatus, VerificationRequest
from worker.runner import WorkerResult

REPO_ROOT = Path(__file__).resolve().parent.parent
FIX_ROOT = REPO_ROOT / "fixtures" / "authorization"


def _make_java_request(
    contract_id: str,
    source_id: str,
    class_name: str = "Authorization",
    entrypoint: str = "Authorization.approve",
    obligations: list[dict] | None = None,
) -> VerificationRequest:
    spec_text = (FIX_ROOT / "contracts" / contract_id / f"{class_name}.jml").read_text(encoding="utf-8")
    src_text = (FIX_ROOT / "sources" / source_id / f"{class_name}.java").read_text(encoding="utf-8")
    obs = obligations or [
        {
            "id": "AUTH-001",
            "description": "Approval iff amount <= limit - reserved",
            "locator": {"file": f"{class_name}.jml", "line": 3, "clause_kind": "ensures"},
        }
    ]
    return VerificationRequest.model_validate(
        {
            "contract_version": "1.0",
            "artifact": {
                "kind": "java",
                "entrypoint": entrypoint,
                "files": [{"path": f"{class_name}.java", "content": src_text}],
            },
            "specification": {
                "id": contract_id,
                "format": "jml",
                "supplied_by": "M0-fixture",
                "files": [{"path": f"{class_name}.jml", "content": spec_text}],
            },
            "obligations": obs,
            "scope": {"entrypoint": entrypoint},
            "options": {"engine": "openjml", "timeout_ms": 30_000},
        }
    )


def test_openjml_conformance_and_live_m0_fixtures():
    adapter = OpenJMLAdapter()
    ctrl = BoundedAdmissionController()

    # 1. Corrected Java implementation -> PROVEN
    req_ok = _make_java_request("auth_v1_lightweight", "corrected")
    assert_adapter_conformance(adapter, req_ok)
    rep_ok = execute_verification(adapter, req_ok, ctrl)
    assert rep_ok.overall_status == VerdictStatus.PROVEN
    assert rep_ok.all_requested_properties_proven is True
    assert rep_ok.evidence.extra["pinned_settings"]["code_math"] == "safe"

    # 2. Defective Java implementation under identical spec hash -> VIOLATED with concrete witness
    req_bad = _make_java_request("auth_v1_lightweight", "defective")
    rep_bad = execute_verification(adapter, req_bad, ctrl)
    assert rep_bad.evidence.spec_hash == rep_ok.evidence.spec_hash
    assert rep_bad.overall_status == VerdictStatus.VIOLATED
    assert rep_bad.all_requested_properties_proven is False
    w = rep_bad.results[0].counterexamples[0].input
    assert w == {"limit": 1, "reserved": 1, "amount": 1}

    # 3. Unsupported library call (System.getenv) -> POTENTIAL_VIOLATION (abstract heap return REF!val!)
    req_unsup = _make_java_request("auth_v1_lightweight", "unsupported_call")
    rep_unsup = execute_verification(adapter, req_unsup, ctrl)
    assert rep_unsup.overall_status == VerdictStatus.POTENTIAL_VIOLATION
    assert rep_unsup.all_requested_properties_proven is False

    # 4. Contradictory precondition -> INCONCLUSIVE
    req_contra = _make_java_request("auth_v1_contradictory", "defective")
    rep_contra = execute_verification(adapter, req_contra, ctrl)
    assert rep_contra.overall_status == VerdictStatus.INCONCLUSIVE
    assert rep_contra.all_requested_properties_proven is False

    # 5. Throwing stub: lightweight raw exit 0 caught via missing normal-return feasibility -> INCONCLUSIVE;
    #    normal_behavior contract -> VIOLATED
    req_throw_lw = _make_java_request("auth_v1_lightweight", "throwing_stub")
    rep_throw_lw = execute_verification(adapter, req_throw_lw, ctrl)
    assert rep_throw_lw.evidence.raw_exit_code == 0
    assert rep_throw_lw.overall_status == VerdictStatus.INCONCLUSIVE
    assert rep_throw_lw.all_requested_properties_proven is False

    req_throw_nb = _make_java_request(
        "auth_v1_normal_behavior",
        "throwing_stub",
        obligations=[
            {
                "id": "AUTH-001",
                "description": "Total normal return",
                "locator": {"file": "Authorization.jml", "line": 2, "clause_kind": "normal_behavior"},
            }
        ],
    )
    rep_throw_nb = execute_verification(adapter, req_throw_nb, ctrl)
    assert rep_throw_nb.overall_status == VerdictStatus.VIOLATED

    # 6. Overflow boundary & multi-assertion fixtures
    req_ovf = _make_java_request(
        "overflow_v1",
        "overflow_unchecked",
        class_name="OverflowProbe",
        entrypoint="OverflowProbe.addNonNegative",
        obligations=[
            {"id": "OVF-001", "locator": {"file": "OverflowProbe.jml", "line": 3, "clause_kind": "ensures"}},
            {"id": "OVF-002", "locator": {"file": "OverflowProbe.jml", "line": 4, "clause_kind": "ensures"}},
        ],
    )
    rep_ovf = execute_verification(adapter, req_ovf, ctrl)
    assert rep_ovf.overall_status == VerdictStatus.VIOLATED
    ovf_by_id = {r.id: r for r in rep_ovf.results}
    assert ovf_by_id["OVF-001"].status == VerdictStatus.VIOLATED
    # Sibling OVF-002 must never be claimed PROVEN in a failed method VC!
    assert ovf_by_id["OVF-002"].status != VerdictStatus.PROVEN

    req_ovf_ok = _make_java_request(
        "overflow_v1_bounded",
        "overflow_unchecked",
        class_name="OverflowProbe",
        entrypoint="OverflowProbe.addNonNegative",
        obligations=[
            {"id": "OVF-001", "locator": {"file": "OverflowProbe.jml", "line": 3, "clause_kind": "ensures"}},
            {"id": "OVF-002", "locator": {"file": "OverflowProbe.jml", "line": 4, "clause_kind": "ensures"}},
        ],
    )
    rep_ovf_ok = execute_verification(adapter, req_ovf_ok, ctrl)
    assert rep_ovf_ok.overall_status == VerdictStatus.PROVEN
    assert rep_ovf_ok.all_requested_properties_proven is True


def test_openjml_unmapped_id_warning_on_exit_zero_and_witnessless_failure():
    adapter = OpenJMLAdapter()
    ctrl = BoundedAdmissionController()

    # Missing contract / unmapped locator -> UNSUPPORTED
    req_unmapped = _make_java_request(
        "auth_v1_lightweight",
        "corrected",
        obligations=[
            {"id": "BAD-LINE", "locator": {"file": "Authorization.jml", "line": 99, "clause_kind": "ensures"}},
            {"id": "NO-LOC", "description": "no locator supplied"},
        ],
    )
    rep_unmapped = execute_verification(adapter, req_unmapped, ctrl)
    assert rep_unmapped.overall_status == VerdictStatus.UNSUPPORTED
    assert all(r.status == VerdictStatus.UNSUPPORTED for r in rep_unmapped.results)

    # Nominally successful exit_code == 0 with a warning or skipped assertion MUST block PROVEN!
    req_ok = _make_java_request("auth_v1_lightweight", "corrected")
    prepared = adapter.prepare(req_ok)
    warn_stdout = (
        "Starting proof of Authorization.approve(int,int,int) with prover z3-5.1.0\n"
        "Method assertions are validated [0.05 secs]\n"
        "/work/in/src/Authorization.java:2:Feasibility check #9 - end of preconditions : OK [0.01 secs]\n"
        "/work/in/src/Authorization.java:3:Feasibility check #10 - at return statement : OK [0.01 secs]\n"
        "/work/in/specs/Authorization.jml:3: warning: Ignoring unsupported JML annotation\n"
        "Completed proof of Authorization.approve(int,int,int) with prover z3-5.1.0 - no warnings [0.10 secs]\n"
        "Summary:\n  Valid:        1\n  Invalid:      0\n  Infeasible:   0\n  Timeout:      0\n  Error:        0\n  Skipped:      0\n"
    )
    parsed_warn = openjml_adapter.parse_openjml_output(warn_stdout, "", "Authorization.approve")
    wr_warn = WorkerResult(
        argv=prepared.worker_argv,
        input_bundle_hash="sha256:" + "3" * 64,
        image_id="rootfs-m0-v1",
        rootfs_digest="sha256:" + "4" * 64,
        exit_code=0,
        timed_out=False,
        stdout=warn_stdout,
        stderr="",
        stdout_truncated=False,
        stderr_truncated=False,
        elapsed_ms=100,
    )
    norm_warn = adapter.normalize(
        req_ok,
        prepared,
        RawVerificationOutcome(worker_result=wr_warn, parsed_payload=parsed_warn, warnings=parsed_warn["warnings"]),
    )
    assert norm_warn[0].status == VerdictStatus.INCONCLUSIVE

    # Failed proof (exit 6) without any counterexample trace -> INCONCLUSIVE (not VIOLATED)
    no_witness_stdout = (
        "Starting proof of Authorization.approve(int,int,int) with prover z3-5.1.0\n"
        "Method assertions are INVALID\n"
        "/work/in/src/Authorization.java:3: verify: The prover cannot establish an assertion (Postcondition: /work/in/specs/Authorization.jml:3:) in method approve\n"
        "/work/in/src/Authorization.java:2:Feasibility check #1 - end of preconditions : OK [0.01 secs]\n"
        "Completed proof of Authorization.approve(int,int,int) with prover z3-5.1.0 - with warnings [0.10 secs]\n"
        "Summary:\n  Valid:        0\n  Invalid:      1\n  Infeasible:   0\n  Timeout:      0\n  Error:        0\n  Skipped:      0\n"
    )
    parsed_nowit = openjml_adapter.parse_openjml_output(no_witness_stdout, "", "Authorization.approve")
    wr_nowit = WorkerResult(
        argv=prepared.worker_argv,
        input_bundle_hash="sha256:" + "5" * 64,
        image_id="rootfs-m0-v1",
        rootfs_digest="sha256:" + "6" * 64,
        exit_code=6,
        timed_out=False,
        stdout=no_witness_stdout,
        stderr="",
        stdout_truncated=False,
        stderr_truncated=False,
        elapsed_ms=100,
    )
    norm_nowit = adapter.normalize(
        req_ok,
        prepared,
        RawVerificationOutcome(worker_result=wr_nowit, parsed_payload=parsed_nowit),
    )
    assert norm_nowit[0].status == VerdictStatus.INCONCLUSIVE
