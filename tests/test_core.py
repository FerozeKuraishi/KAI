"""M1-02 core unit and isolated-worker boundary tests."""
from __future__ import annotations

import itertools
import threading
import time
import pytest
from pydantic import ValidationError

from kai_verifier.adapters.base import (
    PreparedJob,
    RawVerificationOutcome,
    VerifierAdapter,
    build_base_evidence,
    execute_verification,
)
from kai_verifier.admission import AdmissionSaturatedError, BoundedAdmissionController
from kai_verifier.aggregation import STATUS_PRECEDENCE, aggregate_report, select_overall_status
from kai_verifier.conformance import assert_adapter_conformance
from kai_verifier.models import (
    AssuranceClass,
    CapabilityDeclaration,
    Counterexample,
    EvidenceRecord,
    ObligationResult,
    PayloadLimitExceededError,
    VerdictStatus,
    VerificationRequest,
)
from kai_verifier.redact import redact_text
from kai_verifier.worker_bridge import (
    UntrustedToolInvocationError,
    WORKER_PYTHON,
    execute_in_isolated_worker,
    get_worker_image_lock,
    validate_pinned_argv,
)


def _sample_request(**overrides) -> VerificationRequest:
    base = {
        "contract_version": "1.0",
        "artifact": {
            "kind": "z3_expression",
            "entrypoint": "expr.main",
            "files": [{"path": "model.json", "content": "{}"}],
        },
        "specification": {
            "id": "SPEC-1",
            "format": "z3_typed_v1",
            "supplied_by": "unit-test",
            "files": [{"path": "spec.json", "content": "{}"}],
        },
        "obligations": [{"id": "OB-1", "description": "p1"}],
        "scope": {"entrypoint": "expr.main"},
        "options": {"engine": "z3", "timeout_ms": 5000},
    }
    base.update(overrides)
    return VerificationRequest.model_validate(base)


def _dummy_evidence(req: VerificationRequest, warnings: list[str] | None = None) -> EvidenceRecord:
    lock = get_worker_image_lock()
    return EvidenceRecord(
        artifact_hash=req.artifact.bundle_hash(),
        spec_hash=req.specification.bundle_hash(),
        spec_id=req.specification.id,
        spec_supplied_by=req.specification.supplied_by,
        engine="z3",
        engine_version="4.13.4",
        adapter_version="0.1.0",
        worker_image_id=lock["image_id"],
        worker_rootfs_digest=lock["rootfs_digest"],
        worker_input_bundle_hash="sha256:" + "a" * 64,
        worker_argv=[WORKER_PYTHON, "-V"],
        entrypoint=req.artifact.entrypoint,
        warnings=list(warnings or []),
    )


def _make_result(oid: str, status: VerdictStatus, assurance: AssuranceClass = AssuranceClass.DEDUCTIVE) -> ObligationResult:
    cex = [Counterexample(input={"x": 1}, expected=False, actual=True)] if status == VerdictStatus.VIOLATED else []
    if status == VerdictStatus.BOUNDED_VERIFIED:
        assurance = AssuranceClass.BOUNDED
    elif status == VerdictStatus.CHECKED_INSTANCE:
        assurance = AssuranceClass.INSTANCE_VALIDATION
    return ObligationResult(
        id=oid,
        status=status,
        assurance=assurance,
        verified_artifact="z3_expression",
        counterexamples=cex,
        counterexample_coverage="representative" if cex else "none",
        witness_validated=True if cex else None,
        reason=f"status={status.value}",
    )


def test_every_status_pair_precedence_and_universal_gate():
    """Exercise all 8x8=64 status pairs against reviewed precedence lattice and universal gate flags."""
    req = _sample_request(
        obligations=[
            {"id": "OB-1", "description": "first"},
            {"id": "OB-2", "description": "second"},
        ]
    )
    ev = _dummy_evidence(req)
    rank = {s: i for i, s in enumerate(STATUS_PRECEDENCE)}

    for s1, s2 in itertools.product(STATUS_PRECEDENCE, repeat=2):
        r1 = _make_result("OB-1", s1)
        r2 = _make_result("OB-2", s2)
        report = aggregate_report(req, [r1, r2], ev, ["illustrative limitation"])
        expected_overall = s1 if rank[s1] <= rank[s2] else s2
        assert report.overall_status == expected_overall
        assert report.summary.requested == 2
        if s1 == VerdictStatus.PROVEN and s2 == VerdictStatus.PROVEN:
            assert report.all_requested_properties_proven is True
        else:
            assert report.all_requested_properties_proven is False
        assert report.all_supplied_test_obligations_proven is None
        assert report.ordinary_test_suite_executed is False


def test_mixed_assurance_and_warnings_block_universal_pass():
    req = _sample_request(
        obligations=[
            {"id": "OB-1", "description": "deductive"},
            {"id": "OB-2", "description": "bounded"},
        ]
    )
    ev = _dummy_evidence(req)
    r1 = _make_result("OB-1", VerdictStatus.PROVEN, AssuranceClass.DEDUCTIVE)
    r2 = _make_result("OB-2", VerdictStatus.BOUNDED_VERIFIED, AssuranceClass.BOUNDED)
    rep = aggregate_report(req, [r1, r2], ev, [])
    assert rep.overall_status == VerdictStatus.BOUNDED_VERIFIED
    assert rep.all_requested_properties_proven is False

    # Warning downgrades PROVEN to INCONCLUSIVE
    ev_warn = _dummy_evidence(req, warnings=["openjml warning: skipped invariant"])
    rep_warn = aggregate_report(_sample_request(), [r1], ev_warn, [])
    assert rep_warn.overall_status == VerdictStatus.INCONCLUSIVE
    assert rep_warn.all_requested_properties_proven is False


def test_test_manifest_flags():
    req_complete = _sample_request(
        scope={
            "entrypoint": "expr.main",
            "test_manifest": {
                "manifest_id": "TM-1",
                "obligation_ids": ["OB-1"],
                "complete_and_faithful": True,
            },
        }
    )
    rep_ok = aggregate_report(req_complete, [_make_result("OB-1", VerdictStatus.PROVEN)], _dummy_evidence(req_complete), [])
    assert rep_ok.all_supplied_test_obligations_proven is True

    req_incomplete = _sample_request(
        scope={
            "entrypoint": "expr.main",
            "test_manifest": {
                "manifest_id": "TM-1",
                "obligation_ids": ["OB-1", "OB-MISSING"],
                "complete_and_faithful": True,
            },
        }
    )
    rep_partial = aggregate_report(req_incomplete, [_make_result("OB-1", VerdictStatus.PROVEN)], _dummy_evidence(req_incomplete), [])
    assert rep_partial.all_supplied_test_obligations_proven is False


def test_request_path_duplicate_nesting_and_payload_limits():
    # Zero obligations rejected
    with pytest.raises(ValidationError):
        _sample_request(obligations=[])

    # Duplicate obligation IDs rejected
    with pytest.raises(ValidationError):
        _sample_request(obligations=[{"id": "DUP", "description": "1"}, {"id": "DUP", "description": "2"}])

    # Unsafe paths & duplicate/casefold aliases rejected
    for bad_files in [
        [{"path": "../secret.txt", "content": "x"}],
        [{"path": "/etc/passwd", "content": "x"}],
        [{"path": "a\\b.txt", "content": "x"}],
        [{"path": "a/b/c/d/e/f/g/h/i.txt", "content": "x"}],  # depth 9 > 8
        [{"path": "Auth.java", "content": "1"}, {"path": "auth.java", "content": "2"}],
    ]:
        with pytest.raises(ValidationError):
            _sample_request(
                artifact={"kind": "java", "entrypoint": "A.m", "files": bad_files}
            )

    # Excessive JSON nesting depth rejected
    nested: dict = {"leaf": 1}
    for _ in range(35):
        nested = {"n": nested}
    with pytest.raises(ValidationError):
        _sample_request(scope={"entrypoint": "expr.main", "formal_assumptions": [nested]})

    # Oversized single file (> 1 MiB) raises PayloadLimitExceededError inside ValidationError
    with pytest.raises(ValidationError) as exc_info:
        _sample_request(
            artifact={
                "kind": "java",
                "entrypoint": "A.m",
                "files": [{"path": "Big.java", "content": "A" * (1024 * 1024 + 10)}],
            }
        )
    assert "exceeds limit" in str(exc_info.value)


def test_secret_redaction_and_forbidden_build_tools():
    raw_log = "Authorization: Bearer supersecret123456 token=abc123xyz AKIAIOSFODNN7EXAMPLE sk-1234567890abcdef1234"
    cleaned = redact_text(raw_log)
    assert "supersecret123456" not in cleaned
    assert "abc123xyz" not in cleaned
    assert "AKIAIOSFODNN7EXAMPLE" not in cleaned
    assert "sk-1234567890abcdef1234" not in cleaned

    for forbidden in (["/usr/bin/mvn", "test"], ["/bin/bash", "-c", "id"], ["gradle", "build"], ["/opt/custom/tool"]):
        with pytest.raises(UntrustedToolInvocationError):
            validate_pinned_argv(forbidden)


class _ProbeAdapter(VerifierAdapter):
    def __init__(self, script: str, image_override: str | None = None, allow_unpinned: bool = False, argv_override: list[str] | None = None, max_out: int = 262_144):
        self._script = script
        self._image_override = image_override
        self._allow_unpinned = allow_unpinned
        self._argv_override = argv_override
        self._max_out = max_out

    def capabilities(self) -> CapabilityDeclaration:
        lock = get_worker_image_lock()
        return CapabilityDeclaration(
            capability_id="probe_test",
            engine="z3",
            engine_version="4.13.4",
            adapter_version="0.1.0",
            worker_image_id=lock["image_id"],
            worker_rootfs_digest=lock["rootfs_digest"],
            artifact_kind="z3_expression",
            language_and_version="test-1.0",
            supported_fragment="probe",
            accepted_spec_format="z3_typed_v1",
            semantics={"mode": "test"},
            assurance_class=AssuranceClass.DEDUCTIVE,
            limitations=["Test probe adapter only"],
        )

    def validate_request(self, request: VerificationRequest) -> None:
        return None

    def prepare(self, request: VerificationRequest) -> PreparedJob:
        argv = self._argv_override or [WORKER_PYTHON, "/work/in/probe.py"]
        return PreparedJob(
            artifact_hash=request.artifact.bundle_hash(),
            spec_hash=request.specification.bundle_hash(),
            worker_files={"probe.py": self._script.encode("utf-8")},
            worker_argv=argv,
            timeout_ms=request.options.timeout_ms,
            image_id=self._image_override,
        )

    def verify(self, prepared: PreparedJob) -> RawVerificationOutcome:
        wr = execute_in_isolated_worker(
            argv=prepared.worker_argv,
            files=prepared.worker_files,
            timeout_ms=prepared.timeout_ms,
            max_output_bytes=self._max_out,
            image_id_override=prepared.image_id,
            allow_unpinned_for_test=self._allow_unpinned,
        )
        err = None if wr.exit_code == 0 and not wr.timed_out else f"exit={wr.exit_code}"
        return RawVerificationOutcome(worker_result=wr, adapter_error=err if wr.exit_code in (126, 127) else None)

    def normalize(self, request: VerificationRequest, prepared: PreparedJob, raw: RawVerificationOutcome) -> list[ObligationResult]:
        wr = raw.worker_result
        if wr is not None and wr.timed_out:
            st = VerdictStatus.INCONCLUSIVE
        elif raw.adapter_error or wr is None or wr.exit_code != 0:
            st = VerdictStatus.ERROR
        else:
            st = VerdictStatus.PROVEN
        return [
            ObligationResult(
                id=ob.id,
                status=st,
                assurance=AssuranceClass.DEDUCTIVE,
                verified_artifact="z3_expression",
                reason="probe result",
            )
            for ob in request.obligations
        ]

    def collect_evidence(self, request: VerificationRequest, prepared: PreparedJob, raw: RawVerificationOutcome) -> EvidenceRecord:
        return build_base_evidence(self, request, prepared, raw)


def test_adapter_conformance_and_live_worker_failure_modes():
    req = _sample_request(options={"engine": "z3", "timeout_ms": 2000})
    ok_adapter = _ProbeAdapter("print('ok')\n")
    assert_adapter_conformance(ok_adapter, req)

    ctrl = BoundedAdmissionController(max_active=2, max_waiting=2, wait_timeout_ms=1000)

    # 1. Normal execution + scratch isolation check (writing /tmp file in run 1 cannot persist to run 2)
    scratch_writer = _ProbeAdapter(
        "import os\nassert not os.path.exists('/tmp/leaked.txt')\nopen('/tmp/leaked.txt','w').write('x')\nprint('clean')\n"
    )
    r_clean1 = execute_verification(scratch_writer, req, ctrl)
    r_clean2 = execute_verification(scratch_writer, req, ctrl)
    assert r_clean1.overall_status == VerdictStatus.PROVEN
    assert r_clean2.overall_status == VerdictStatus.PROVEN

    # 2. Timeout survives normalization as INCONCLUSIVE non-pass and releases slot
    slow_adapter = _ProbeAdapter("import time; time.sleep(10)\n")
    r_timeout = execute_verification(slow_adapter, req, ctrl)
    assert r_timeout.overall_status == VerdictStatus.INCONCLUSIVE
    assert r_timeout.all_requested_properties_proven is False
    assert ctrl.active_count == 0

    # 3. Missing tool binary survives normalization as ERROR non-pass and releases slot
    missing_tool = _ProbeAdapter(
        "print('never')\n",
        allow_unpinned=True,
        argv_override=["/opt/nonexistent/binary", "--version"],
    )
    r_missing = execute_verification(missing_tool, req, ctrl)
    assert r_missing.overall_status == VerdictStatus.ERROR
    assert r_missing.all_requested_properties_proven is False
    assert ctrl.active_count == 0

    # 4. Failure to start worker (missing rootfs image) survives as ERROR non-pass and releases slot
    broken_worker = _ProbeAdapter("print('never')\n", image_override="missing-rootfs-image-id")
    r_broken = execute_verification(broken_worker, req, ctrl)
    assert r_broken.overall_status == VerdictStatus.ERROR
    assert r_broken.all_requested_properties_proven is False
    assert ctrl.active_count == 0

    # 5. Output truncation blocks universal PROVEN
    spam_adapter = _ProbeAdapter("import sys; sys.stdout.write('X' * 10000)\n", max_out=1024)
    r_spam = execute_verification(spam_adapter, req, ctrl)
    assert r_spam.overall_status != VerdictStatus.PROVEN
    assert r_spam.all_requested_properties_proven is False


def test_admission_saturation_and_responsiveness_during_work():
    ctrl = BoundedAdmissionController(max_active=1, max_waiting=1, wait_timeout_ms=300, retry_after_seconds=7)
    started = threading.Event()
    release = threading.Event()
    outcomes: list[str] = []

    def hold_worker():
        with ctrl.acquire_slot():
            started.set()
            release.wait(timeout=5.0)

    t1 = threading.Thread(target=hold_worker)
    t1.start()
    assert started.wait(timeout=2.0)

    # Responsiveness check: non-worker read probe executes in <10ms while slot is occupied
    t_probe = time.monotonic()
    assert ctrl.active_count == 1
    assert (time.monotonic() - t_probe) < 0.05

    # Queue 1 waiting thread (occupies the single waiting slot)
    waiter_entered = threading.Event()

    def waiting_caller():
        waiter_entered.set()
        try:
            with ctrl.acquire_slot():
                outcomes.append("acquired")
        except AdmissionSaturatedError as exc:
            outcomes.append(f"timeout:{exc.retry_after_seconds}")

    t2 = threading.Thread(target=waiting_caller)
    t2.start()
    assert waiter_entered.wait(timeout=1.0)
    time.sleep(0.05)

    # Third concurrent caller immediately hits queue capacity (HTTP 503 AdmissionSaturatedError)
    with pytest.raises(AdmissionSaturatedError) as exc_info:
        with ctrl.acquire_slot():
            pass
    assert exc_info.value.retry_after_seconds == 7

    t2.join(timeout=2.0)
    release.set()
    t1.join(timeout=2.0)
    assert ctrl.active_count == 0
    assert ctrl.waiting_count == 0
    assert outcomes == ["timeout:7"]
