```python
def compute_provenance_cache_key(
    request: VerificationRequest,
    capability: CapabilityDeclaration,
    config: ServiceConfig = DEFAULT_CONFIG,
) -> str:
    """Compute canonical SHA-256 provenance key over all semantic, input, and toolchain dimensions."""
    provenance_envelope = {
        "cache_schema": "KAI-CACHE-V2",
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
            "supplied_by": request.specification.supplied_by,
        },
        "obligations": [
            {
                "id": ob.id,
                "description": ob.description,
                "locator": (ob.locator.model_dump(mode="json") if ob.locator is not None else None),
            }
            for ob in request.obligations
        ],
        "formal_assumptions": request.scope.formal_assumptions,
        "descriptive_assumptions": request.scope.descriptive_assumptions,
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
```