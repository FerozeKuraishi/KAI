"""Uniform 6-operation VerifierAdapter contract and fail-closed execution pipeline (M1-02)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from kai_verifier import __version__
from kai_verifier.admission import BoundedAdmissionController
from kai_verifier.aggregation import aggregate_report
from kai_verifier.models import (
    CapabilityDeclaration,
    EvidenceRecord,
    ObligationResult,
    VerdictStatus,
    VerificationReport,
    VerificationRequest,
)
from kai_verifier.worker_bridge import get_worker_image_lock
from worker.runner import WorkerResult


class AdapterRequestValidationError(ValueError):
    """Raised by validate_request when artifact/spec kinds or options are invalid for this adapter."""


@dataclass
class PreparedJob:
    artifact_hash: str
    spec_hash: str
    worker_files: dict[str, bytes]
    worker_argv: list[str]
    timeout_ms: int
    image_id: str | None = None
    rootfs_digest: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RawVerificationOutcome:
    worker_result: WorkerResult | None
    parsed_payload: Any = None
    adapter_error: str | None = None
    warnings: list[str] = field(default_factory=list)
    queue_wait_ms: int = 0


class VerifierAdapter(ABC):
    """Uniform 6-method contract implemented by every KAI verifier or concrete validator adapter."""

    @abstractmethod
    def capabilities(self) -> CapabilityDeclaration:
        """Return pinned tool/adapter versions, supported fragment, semantics, bounds, and assurance class."""

    @abstractmethod
    def validate_request(self, request: VerificationRequest) -> None:
        """Validate adapter-specific request structure; raise AdapterRequestValidationError on malformed request."""

    @abstractmethod
    def prepare(self, request: VerificationRequest) -> PreparedJob:
        """Stage immutable worker file map and pinned argv without mutating submitted artifact/spec bytes."""

    @abstractmethod
    def verify(self, prepared: PreparedJob) -> RawVerificationOutcome:
        """Execute verification inside the isolated worker boundary."""

    @abstractmethod
    def normalize(
        self,
        request: VerificationRequest,
        prepared: PreparedJob,
        raw: RawVerificationOutcome,
    ) -> list[ObligationResult]:
        """Map raw worker evidence to per-obligation verdicts conservatively (worker failure -> non-pass)."""

    @abstractmethod
    def collect_evidence(
        self,
        request: VerificationRequest,
        prepared: PreparedJob,
        raw: RawVerificationOutcome,
    ) -> EvidenceRecord:
        """Assemble immutable hashes, tool versions, assumptions, logs, and diagnostics."""


def build_base_evidence(
    adapter: VerifierAdapter,
    request: VerificationRequest,
    prepared: PreparedJob,
    raw: RawVerificationOutcome,
    extra: dict[str, Any] | None = None,
) -> EvidenceRecord:
    cap = adapter.capabilities()
    wr = raw.worker_result
    warnings = list(raw.warnings)
    if wr is not None and (wr.stdout_truncated or wr.stderr_truncated):
        warnings.append("Worker output stream exceeded max_output_bytes and was truncated")

    return EvidenceRecord(
        artifact_hash=prepared.artifact_hash,
        spec_hash=prepared.spec_hash,
        spec_id=request.specification.id,
        spec_supplied_by=request.specification.supplied_by,
        engine=cap.engine,
        engine_version=cap.engine_version,
        adapter_version=cap.adapter_version,
        worker_image_id=(wr.image_id if wr is not None else (prepared.image_id or cap.worker_image_id)),
        worker_rootfs_digest=(
            wr.rootfs_digest if wr is not None else (prepared.rootfs_digest or cap.worker_rootfs_digest)
        ),
        worker_input_bundle_hash=(wr.input_bundle_hash if wr is not None else ""),
        worker_argv=list(prepared.worker_argv),
        entrypoint=request.artifact.entrypoint,
        formal_assumptions=list(request.scope.formal_assumptions),
        descriptive_assumptions=list(request.scope.descriptive_assumptions),
        bounds=cap.bounds,
        unverified_dependencies=list(request.scope.unverified_dependencies),
        queue_wait_ms=raw.queue_wait_ms,
        elapsed_ms=(wr.elapsed_ms if wr is not None else 0),
        raw_exit_code=(wr.exit_code if wr is not None else None),
        timed_out=(wr.timed_out if wr is not None else False),
        warnings=warnings,
        stdout_excerpt=(wr.stdout if wr is not None else ""),
        stderr_excerpt=(wr.stderr if wr is not None else (raw.adapter_error or "")),
        extra=dict(extra or {}),
    )


def execute_verification(
    adapter: VerifierAdapter,
    request: VerificationRequest,
    admission: BoundedAdmissionController,
) -> VerificationReport:
    """Run all 6 adapter phases inside the admission controller, failing closed on any worker/adapter error."""
    cap = adapter.capabilities()
    adapter.validate_request(request)
    prepared = adapter.prepare(request)

    with admission.acquire_slot() as lease:
        try:
            raw = adapter.verify(prepared)
            raw.queue_wait_ms = lease.queue_wait_ms
        except Exception as exc:
            raw = RawVerificationOutcome(
                worker_result=None,
                adapter_error=f"Worker execution failure: {type(exc).__name__}: {exc}",
                queue_wait_ms=lease.queue_wait_ms,
            )

    # Hard worker-failure survival rule (M1-02):
    # If adapter_error is present, worker failed to start (exit 126/127), or timed out,
    # ensure normalization can NEVER emit PROVEN / CHECKED_INSTANCE / BOUNDED_VERIFIED.
    try:
        results = adapter.normalize(request, prepared, raw)
    except Exception as exc:
        raw.adapter_error = f"Adapter normalization error: {type(exc).__name__}: {exc}"
        results = [
            ObligationResult(
                id=ob.id,
                status=VerdictStatus.ERROR,
                assurance=cap.assurance_class,
                verified_artifact=request.artifact.kind,
                locator=ob.locator,
                reason=raw.adapter_error,
            )
            for ob in request.obligations
        ]

    wr = raw.worker_result
    worker_broken = (
        raw.adapter_error is not None
        or wr is None
        or wr.exit_code in (126, 127)
        or wr.stdout_truncated
    )
    worker_timed_out = wr is not None and wr.timed_out

    if worker_timed_out or worker_broken:
        enforced_status = VerdictStatus.INCONCLUSIVE if worker_timed_out else VerdictStatus.ERROR
        enforced_reason = (
            f"Solver exceeded timeout ({request.options.timeout_ms}ms)"
            if worker_timed_out
            else (
                raw.adapter_error
                or (
                    "Worker output truncated at max_output_bytes"
                    if (wr and wr.stdout_truncated)
                    else f"Worker invocation failed (exit_code={wr.exit_code if wr else None})"
                )
            )
        )
        safe_results: list[ObligationResult] = []
        for r in results:
            if r.status in (
                VerdictStatus.PROVEN,
                VerdictStatus.BOUNDED_VERIFIED,
                VerdictStatus.CHECKED_INSTANCE,
            ):
                safe_results.append(
                    r.model_copy(update={"status": enforced_status, "reason": enforced_reason})
                )
            else:
                safe_results.append(r)
        results = safe_results

    try:
        evidence = adapter.collect_evidence(request, prepared, raw)
    except Exception as exc:
        lock = get_worker_image_lock()
        evidence = EvidenceRecord(
            artifact_hash=prepared.artifact_hash,
            spec_hash=prepared.spec_hash,
            spec_id=request.specification.id,
            spec_supplied_by=request.specification.supplied_by,
            engine=cap.engine,
            engine_version=cap.engine_version,
            adapter_version=__version__,
            worker_image_id=lock["image_id"],
            worker_rootfs_digest=lock["rootfs_digest"],
            worker_input_bundle_hash="",
            worker_argv=list(prepared.worker_argv),
            entrypoint=request.artifact.entrypoint,
            queue_wait_ms=raw.queue_wait_ms,
            stderr_excerpt=f"collect_evidence failure: {exc}",
        )

    return aggregate_report(
        request=request,
        raw_results=results,
        evidence=evidence,
        limitations=cap.limitations,
    )
