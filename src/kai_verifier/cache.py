"""Deterministic provenance key computation and verification result cache (M4-01).

Ties cached results strictly to:
- contract_version
- artifact_hash (KAI-BUNDLE-V1), artifact.kind, artifact.entrypoint
- spec_hash (KAI-BUNDLE-V1), specification.id, specification.format
- obligations (ordered IDs and locators)
- formal_assumptions, requires_unformalized_assumptions, test_manifest
- unverified_dependencies (dependency identities)
- model semantics and bounds (from CapabilityDeclaration)
- effective verification options (engine, timeout_ms, max_counterexamples_per_obligation)
- engine_version, adapter_version, worker_image_id, and worker_rootfs_digest
"""
from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

from kai_verifier.config import DEFAULT_CONFIG, ServiceConfig
from kai_verifier.models import (
    CapabilityDeclaration,
    VerdictStatus,
    VerificationReport,
    VerificationRequest,
)

SUPPORTED_CONTRACT_VERSIONS: frozenset[str] = frozenset({"1.0"})


def compute_provenance_cache_key(
    request: VerificationRequest,
    capability: CapabilityDeclaration,
    config: ServiceConfig = DEFAULT_CONFIG,
) -> str:
    """Compute canonical SHA-256 provenance key over all semantic, input, and toolchain dimensions."""
    provenance_envelope = {
        "cache_schema": "KAI-CACHE-V1",
        "contract_version": request.contract_version,
        "artifact": {
            "kind": request.artifact.kind,
            "entrypoint": request.artifact.entrypoint,
            "bundle_hash": request.artifact.bundle_hash(config),
        },
        "specification": {
            "id": request.specification.id,
            "format": request.specification.format,
            "bundle_hash": request.specification.bundle_hash(config),
        },
        "obligations": [
            {
                "id": ob.id,
                "locator": (ob.locator.model_dump(mode="json") if ob.locator is not None else None),
            }
            for ob in request.obligations
        ],
        "formal_assumptions": request.scope.formal_assumptions,
        "requires_unformalized_assumptions": request.scope.requires_unformalized_assumptions,
        "unverified_dependencies": sorted(request.scope.unverified_dependencies),
        "test_manifest": (
            request.scope.test_manifest.model_dump(mode="json")
            if request.scope.test_manifest is not None
            else None
        ),
        "semantics": capability.semantics,
        "bounds": capability.bounds,
        "effective_options": {
            "engine": capability.engine,
            "capability_id": capability.capability_id,
            "timeout_ms": request.options.timeout_ms,
            "max_counterexamples_per_obligation": request.options.max_counterexamples_per_obligation,
        },
        "toolchain": {
            "engine_version": capability.engine_version,
            "adapter_version": capability.adapter_version,
            "worker_image_id": capability.worker_image_id,
            "worker_rootfs_digest": capability.worker_rootfs_digest,
        },
    }
    canonical_bytes = json.dumps(provenance_envelope, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical_bytes).hexdigest()


class VerificationResultCache:
    """Thread-safe optional disk/memory cache for deterministic KAI verification reports."""

    def __init__(self, cache_dir: Path | None = None) -> None:
        self._cache_dir = cache_dir
        if self._cache_dir is not None:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._mem: dict[str, str] = {}
        self._lock = threading.Lock()

    def get(self, provenance_key: str) -> VerificationReport | None:
        hex_part = provenance_key.removeprefix("sha256:")
        with self._lock:
            if provenance_key in self._mem:
                return VerificationReport.model_validate_json(self._mem[provenance_key])
            if self._cache_dir is not None:
                p = self._cache_dir / f"{hex_part}.json"
                if p.is_file():
                    raw = p.read_text(encoding="utf-8")
                    self._mem[provenance_key] = raw
                    return VerificationReport.model_validate_json(raw)
        return None

    def put(self, provenance_key: str, report: VerificationReport) -> bool:
        # Never cache transient timeouts or adapter/tool ERROR reports
        if report.evidence.timed_out or report.overall_status == VerdictStatus.ERROR:
            return False
        if any(r.status == VerdictStatus.ERROR for r in report.results):
            return False

        serialized = report.model_dump_json(indent=2)
        hex_part = provenance_key.removeprefix("sha256:")
        with self._lock:
            self._mem[provenance_key] = serialized
            if self._cache_dir is not None:
                tmp_p = self._cache_dir / f"{hex_part}.json.tmp"
                final_p = self._cache_dir / f"{hex_part}.json"
                tmp_p.write_text(serialized, encoding="utf-8")
                tmp_p.replace(final_p)
        return True
