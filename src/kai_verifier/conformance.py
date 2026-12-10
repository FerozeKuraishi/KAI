"""Adapter conformance checks shared with M1 and M2 adapter owners (M1-02)."""
from __future__ import annotations

from kai_verifier.adapters.base import PreparedJob, RawVerificationOutcome, VerifierAdapter
from kai_verifier.models import AssuranceClass, VerdictStatus, VerificationRequest
from worker.runner import WorkerResult


def assert_adapter_conformance(
    adapter: VerifierAdapter,
    sample_request: VerificationRequest,
) -> None:
    """Verify that an adapter implements all 6 operations, pins digests, and fails closed on worker failure."""
    for method_name in (
        "capabilities",
        "validate_request",
        "prepare",
        "verify",
        "normalize",
        "collect_evidence",
    ):
        fn = getattr(adapter, method_name, None)
        assert callable(fn), f"Adapter missing callable operation {method_name}()"

    cap = adapter.capabilities()
    assert cap.capability_id
    assert cap.engine
    assert cap.engine_version
    assert cap.adapter_version
    assert cap.worker_image_id
    assert cap.worker_rootfs_digest.startswith("sha256:")
    assert cap.assurance_class in (
        AssuranceClass.DEDUCTIVE,
        AssuranceClass.BOUNDED,
        AssuranceClass.INSTANCE_VALIDATION,
    )
    assert len(cap.limitations) >= 1, "Capability must disclose explicit limitations"

    adapter.validate_request(sample_request)
    prepared: PreparedJob = adapter.prepare(sample_request)
    assert prepared.artifact_hash == sample_request.artifact.bundle_hash()
    assert prepared.spec_hash == sample_request.specification.bundle_hash()
    assert prepared.worker_argv and prepared.worker_argv[0].startswith("/")

    # Simulated worker crash (exit 127 missing binary) must normalize to non-pass
    failed_wr = WorkerResult(
        argv=prepared.worker_argv,
        input_bundle_hash="sha256:" + "0" * 64,
        image_id=cap.worker_image_id,
        rootfs_digest=cap.worker_rootfs_digest,
        exit_code=127,
        timed_out=False,
        stdout="",
        stderr="missing binary",
        stdout_truncated=False,
        stderr_truncated=False,
        elapsed_ms=5,
    )
    crash_results = adapter.normalize(
        sample_request,
        prepared,
        RawVerificationOutcome(worker_result=failed_wr, adapter_error="missing tool"),
    )
    assert len(crash_results) == len(sample_request.obligations)
    for r in crash_results:
        assert r.status not in (
            VerdictStatus.PROVEN,
            VerdictStatus.BOUNDED_VERIFIED,
            VerdictStatus.CHECKED_INSTANCE,
        ), f"Worker crash must never normalize to pass status, got {r.status}"

    # Simulated worker timeout must normalize to INCONCLUSIVE (never pass)
    timeout_wr = WorkerResult(
        argv=prepared.worker_argv,
        input_bundle_hash="sha256:" + "0" * 64,
        image_id=cap.worker_image_id,
        rootfs_digest=cap.worker_rootfs_digest,
        exit_code=124,
        timed_out=True,
        stdout="",
        stderr="timed out",
        stdout_truncated=False,
        stderr_truncated=False,
        elapsed_ms=sample_request.options.timeout_ms,
    )
    timeout_results = adapter.normalize(
        sample_request,
        prepared,
        RawVerificationOutcome(worker_result=timeout_wr),
    )
    for r in timeout_results:
        assert r.status == VerdictStatus.INCONCLUSIVE, f"Timeout must normalize to INCONCLUSIVE, got {r.status}"
