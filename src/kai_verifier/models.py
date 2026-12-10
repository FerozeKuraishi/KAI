"""Pydantic v2 request, capability, evidence, and report models for KAI-API-V1 (M1-02)."""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from kai_verifier.config import DEFAULT_CONFIG, ServiceConfig
from worker.bundle_hash import BundleValidationError, compute_bundle_hash, validate_posix_relpath


class PayloadLimitExceededError(ValueError):
    """Raised when individual file or expanded bundle bytes exceed HTTP 413 limits."""


class VerdictStatus(str, Enum):
    PROVEN = "PROVEN"
    VIOLATED = "VIOLATED"
    POTENTIAL_VIOLATION = "POTENTIAL_VIOLATION"
    BOUNDED_VERIFIED = "BOUNDED_VERIFIED"
    CHECKED_INSTANCE = "CHECKED_INSTANCE"
    INCONCLUSIVE = "INCONCLUSIVE"
    UNSUPPORTED = "UNSUPPORTED"
    ERROR = "ERROR"


class AssuranceClass(str, Enum):
    DEDUCTIVE = "deductive"
    BOUNDED = "bounded"
    INSTANCE_VALIDATION = "instance_validation"


def check_json_nesting_depth(obj: Any, max_depth: int = DEFAULT_CONFIG.max_json_nesting_depth) -> int:
    """Iteratively compute JSON structure nesting depth and reject excessive nesting."""
    stack: list[tuple[Any, int]] = [(obj, 1)]
    observed_max = 1
    while stack:
        curr, depth = stack.pop()
        if depth > max_depth:
            raise ValueError(f"JSON nesting depth exceeds maximum allowed ({max_depth})")
        if depth > observed_max:
            observed_max = depth
        if isinstance(curr, dict):
            for v in curr.values():
                if isinstance(v, (dict, list)):
                    stack.append((v, depth + 1))
        elif isinstance(curr, list):
            for item in curr:
                if isinstance(item, (dict, list)):
                    stack.append((item, depth + 1))
    return observed_max


class FileRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    content: str

    def raw_bytes(self) -> bytes:
        return self.content.encode("utf-8", errors="strict")


def _validate_bundle_files(files: list[FileRecord], cfg: ServiceConfig, label: str) -> str:
    if not files:
        raise ValueError(f"{label} must contain at least one file")
    if len(files) > cfg.max_file_count:
        raise ValueError(f"{label} file count {len(files)} exceeds limit {cfg.max_file_count}")

    records: list[tuple[str, bytes]] = []
    for f in files:
        try:
            validate_posix_relpath(f.path)
        except BundleValidationError as exc:
            raise ValueError(str(exc)) from exc
        segments = f.path.split("/")
        if len(segments) > cfg.max_path_depth:
            raise ValueError(
                f"{label} path {f.path!r} depth {len(segments)} exceeds limit {cfg.max_path_depth}"
            )
        raw = f.raw_bytes()
        if len(raw) > cfg.max_single_file_bytes:
            raise PayloadLimitExceededError(
                f"{label} file {f.path!r} size {len(raw)} exceeds limit {cfg.max_single_file_bytes}"
            )
        records.append((f.path, raw))

    try:
        return compute_bundle_hash(records)
    except BundleValidationError as exc:
        raise ValueError(str(exc)) from exc


class ArtifactBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(..., min_length=1, max_length=64)
    entrypoint: str = Field(..., min_length=1, max_length=256)
    files: list[FileRecord]

    def bundle_hash(self, cfg: ServiceConfig = DEFAULT_CONFIG) -> str:
        return _validate_bundle_files(self.files, cfg, "artifact")

    def files_bytes_map(self) -> dict[str, bytes]:
        return {f.path: f.raw_bytes() for f in self.files}


class SpecificationBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=128)
    format: str = Field(..., min_length=1, max_length=64)
    supplied_by: str = Field(default="unspecified", min_length=1, max_length=256)
    files: list[FileRecord]

    def bundle_hash(self, cfg: ServiceConfig = DEFAULT_CONFIG) -> str:
        return _validate_bundle_files(self.files, cfg, "specification")

    def files_bytes_map(self) -> dict[str, bytes]:
        return {f.path: f.raw_bytes() for f in self.files}


class ObligationLocator(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: str = Field(..., min_length=1, max_length=256)
    line: int | None = Field(default=None, ge=1)
    clause_kind: str | None = Field(default=None, max_length=64)


class Obligation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=128)
    description: str = Field(default="", max_length=1024)
    locator: ObligationLocator | None = None

    @model_validator(mode="after")
    def _non_blank_id(self) -> "Obligation":
        if not self.id.strip():
            raise ValueError("Obligation id cannot be whitespace")
        return self


class TestManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manifest_id: str = Field(..., min_length=1, max_length=128)
    obligation_ids: list[str]
    complete_and_faithful: bool = False


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entrypoint: str = Field(..., min_length=1, max_length=256)
    formal_assumptions: list[Any] = Field(default_factory=list)
    descriptive_assumptions: list[str] = Field(default_factory=list)
    requires_unformalized_assumptions: bool = False
    unverified_dependencies: list[str] = Field(default_factory=list)
    test_manifest: TestManifest | None = None


class VerificationOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engine: str = Field(..., min_length=1, max_length=64)
    timeout_ms: int = Field(default=30_000, ge=500, le=120_000)
    max_counterexamples_per_obligation: int = Field(default=1, ge=1, le=10)


class VerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: str = Field(default="1.0", min_length=1, max_length=16)
    artifact: ArtifactBundle
    specification: SpecificationBundle
    obligations: list[Obligation]
    scope: Scope
    options: VerificationOptions

    @model_validator(mode="after")
    def _validate_request_invariants(self) -> "VerificationRequest":
        if not self.obligations:
            raise ValueError("obligations must contain at least one obligation")
        seen_ids: set[str] = set()
        for ob in self.obligations:
            if ob.id in seen_ids:
                raise ValueError(f"Duplicate obligation id: {ob.id!r}")
            seen_ids.add(ob.id)

        # Validate both bundles (raises PayloadLimitExceededError on 413 breach or ValueError on 422)
        self.artifact.bundle_hash(DEFAULT_CONFIG)
        self.specification.bundle_hash(DEFAULT_CONFIG)

        total_expanded = sum(len(f.raw_bytes()) for f in self.artifact.files) + sum(
            len(f.raw_bytes()) for f in self.specification.files
        )
        if total_expanded > DEFAULT_CONFIG.max_expanded_bundle_bytes:
            raise PayloadLimitExceededError(
                f"Expanded bundle size {total_expanded} exceeds limit {DEFAULT_CONFIG.max_expanded_bundle_bytes}"
            )
        check_json_nesting_depth(self.scope.formal_assumptions, DEFAULT_CONFIG.max_json_nesting_depth)
        return self


class Counterexample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: dict[str, Any] = Field(default_factory=dict)
    expected: Any = None
    actual: Any = None
    trace: list[str] = Field(default_factory=list)
    source_location: str | None = None


class ObligationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    status: VerdictStatus
    assurance: AssuranceClass
    verified_artifact: str
    scope: str = ""
    bounds: dict[str, Any] | None = None
    locator: ObligationLocator | None = None
    counterexamples: list[Counterexample] = Field(default_factory=list)
    counterexample_coverage: str = "none"
    witness_validated: bool | None = None
    reason: str = ""


class VerificationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requested: int
    proven: int = 0
    violated: int = 0
    potential_violation: int = 0
    bounded_verified: int = 0
    checked_instance: int = 0
    inconclusive: int = 0
    unsupported: int = 0
    error: int = 0


class EvidenceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifact_hash: str
    spec_hash: str
    spec_id: str
    spec_supplied_by: str
    engine: str
    engine_version: str
    adapter_version: str
    worker_image_id: str
    worker_rootfs_digest: str
    worker_input_bundle_hash: str
    worker_argv: list[str] = Field(default_factory=list)
    entrypoint: str
    formal_assumptions: list[Any] = Field(default_factory=list)
    descriptive_assumptions: list[str] = Field(default_factory=list)
    bounds: dict[str, Any] | None = None
    unverified_dependencies: list[str] = Field(default_factory=list)
    queue_wait_ms: int = 0
    elapsed_ms: int = 0
    raw_exit_code: int | None = None
    timed_out: bool = False
    warnings: list[str] = Field(default_factory=list)
    stdout_excerpt: str = ""
    stderr_excerpt: str = ""
    extra: dict[str, Any] = Field(default_factory=dict)


class CapabilityDeclaration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capability_id: str
    engine: str
    engine_version: str
    adapter_version: str
    worker_image_id: str
    worker_rootfs_digest: str
    artifact_kind: str
    language_and_version: str
    supported_fragment: str
    accepted_spec_format: str
    semantics: dict[str, Any]
    bounds: dict[str, Any] | None = None
    assurance_class: AssuranceClass
    limitations: list[str]


class VerificationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verification_id: str
    contract_version: str = "1.0"
    overall_status: VerdictStatus
    summary: VerificationSummary
    results: list[ObligationResult]
    all_requested_properties_proven: bool
    all_supplied_test_obligations_proven: bool | None
    ordinary_test_suite_executed: bool = False
    evidence: EvidenceRecord
    limitations: list[str] = Field(default_factory=list)
