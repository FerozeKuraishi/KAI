"""Headless FastAPI service for KAI — Formal Verification Engine (`kai-verifier`, M1-05)."""
from __future__ import annotations

import hmac
import json
import math
import os
from typing import Any

import anyio
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from kai_verifier import __version__
from kai_verifier.adapters.base import AdapterRequestValidationError, execute_verification
from kai_verifier.admission import AdmissionSaturatedError, BoundedAdmissionController
from kai_verifier.aggregation import aggregate_report
from kai_verifier.cache import (
    SUPPORTED_CONTRACT_VERSIONS,
    VerificationResultCache,
    compute_provenance_cache_key,
)
from kai_verifier.config import DEFAULT_CONFIG, ServiceConfig
from kai_verifier.models import (
    AssuranceClass,
    EvidenceRecord,
    ObligationResult,
    PayloadLimitExceededError,
    VerdictStatus,
    VerificationRequest,
    check_json_nesting_depth,
)
from kai_verifier.registry import AdapterRegistry, build_default_registry
from kai_verifier.readiness import probe_capabilities
from kai_verifier.worker_bridge import get_worker_image_lock


def _has_payload_limit_cause(exc: ValidationError) -> bool:
    for err in exc.errors():
        ctx = err.get("ctx") or {}
        inner = ctx.get("error")
        if isinstance(inner, PayloadLimitExceededError):
            return True
        msg = str(err.get("msg", ""))
        if "exceeds limit" in msg and ("size " in msg or "Expanded bundle size" in msg):
            return True
    return False


class AmbiguousJSONError(ValueError):
    """Raised for JSON the contract treats as ambiguous: duplicate keys or non-finite numbers."""


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise AmbiguousJSONError(f"Duplicate object key {key!r}")
        obj[key] = value
    return obj


def _reject_constant(name: str) -> Any:
    raise AmbiguousJSONError(f"Non-finite JSON constant {name} is not allowed")


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise AmbiguousJSONError(f"Number {text} overflows a finite float")
    return value


def decode_strict_json(raw_body: bytes) -> Any:
    """Decode a UTF-8 JSON body, rejecting duplicate keys, NaN/Infinity and float overflow."""
    return json.loads(
        raw_body.decode("utf-8"),
        object_pairs_hook=_reject_duplicate_keys,
        parse_constant=_reject_constant,
        parse_float=_finite_float,
    )


async def _read_body_within_limit(request: Request, limit: int) -> bytes | None:
    """Read the request body, stopping as soon as the cumulative size exceeds ``limit``.

    Returns None when the limit is exceeded; the remaining body is never consumed.
    """
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _default_readiness_probe(registry: AdapterRegistry) -> tuple[bool, dict[str, Any]]:
    """Ready only when every registered capability's tools are present in its worker image."""
    try:
        lock = get_worker_image_lock()
        ok, payload = probe_capabilities(registry)
        return ok, {
            "worker_image_id": lock["image_id"],
            "worker_rootfs_digest": lock["rootfs_digest"],
            **payload,
        }
    except Exception as exc:
        return False, {"status": "NOT_READY", "error": f"{type(exc).__name__}: {exc}"}


def create_app(
    registry: AdapterRegistry | None = None,
    admission: BoundedAdmissionController | None = None,
    config: ServiceConfig = DEFAULT_CONFIG,
    api_token: str | None = None,
    readiness_probe=None,
    cache: VerificationResultCache | None = None,
) -> FastAPI:
    active_registry = registry or build_default_registry()
    active_admission = admission or BoundedAdmissionController(
        max_active=config.max_active_workers,
        max_waiting=config.max_waiting_requests,
        wait_timeout_ms=config.admission_wait_timeout_ms,
        retry_after_seconds=config.retry_after_seconds,
    )
    configured_token = api_token if api_token is not None else os.environ.get("KAI_API_TOKEN")
    probe_fn = readiness_probe or (lambda: _default_readiness_probe(active_registry))

    application = FastAPI(
        title="KAI — Formal Verification Engine",
        description="AI generates. KAI verifies. Headless formal verification service.",
        version=__version__,
    )

    def _check_auth(request: Request) -> JSONResponse | None:
        if not configured_token:
            return None
        auth_hdr = request.headers.get("authorization", "")
        prefix = "Bearer "
        if not auth_hdr.startswith(prefix):
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"error": "unauthorized", "detail": "Missing Bearer token"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        provided = auth_hdr[len(prefix) :]
        if not hmac.compare_digest(provided.encode("utf-8"), configured_token.encode("utf-8")):
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"error": "unauthorized", "detail": "Invalid Bearer token"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        return None

    @application.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "UP", "service": "kai-verifier", "version": __version__}

    @application.get("/ready")
    async def ready() -> JSONResponse:
        ok, payload = await anyio.to_thread.run_sync(probe_fn)
        code = status.HTTP_200_OK if ok else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(status_code=code, content=payload)

    @application.get("/v1/capabilities")
    async def get_capabilities(request: Request) -> JSONResponse:
        auth_err = _check_auth(request)
        if auth_err is not None:
            return auth_err
        caps = [c.model_dump(mode="json") for c in active_registry.list_capabilities()]
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"contract_version": config.contract_version, "capabilities": caps},
        )

    @application.post("/v1/verifications")
    async def post_verifications(request: Request) -> JSONResponse:
        auth_err = _check_auth(request)
        if auth_err is not None:
            return auth_err

        cl_hdr = request.headers.get("content-length")
        if cl_hdr and cl_hdr.isdigit() and int(cl_hdr) > config.max_request_bytes:
            return JSONResponse(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                content={
                    "error": "payload_too_large",
                    "detail": f"Content-Length {cl_hdr} exceeds limit {config.max_request_bytes}",
                },
            )

        raw_body = await _read_body_within_limit(request, config.max_request_bytes)
        if raw_body is None:
            return JSONResponse(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                content={
                    "error": "payload_too_large",
                    "detail": f"Request body exceeds limit {config.max_request_bytes}",
                },
            )

        try:
            parsed_json = decode_strict_json(raw_body)
        except ValueError as exc:  # UnicodeDecodeError, JSONDecodeError, AmbiguousJSONError, int digit limit
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content={"error": "invalid_json", "detail": str(exc)},
            )

        try:
            check_json_nesting_depth(parsed_json, config.max_json_nesting_depth)
        except ValueError as exc:
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content={"error": "validation_error", "detail": str(exc)},
            )

        try:
            verif_req = VerificationRequest.model_validate(parsed_json)
        except PayloadLimitExceededError as exc:
            return JSONResponse(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                content={"error": "payload_too_large", "detail": str(exc)},
            )
        except ValidationError as exc:
            if _has_payload_limit_cause(exc):
                return JSONResponse(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    content={"error": "payload_too_large", "detail": str(exc)},
                )
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content={"error": "validation_error", "detail": exc.errors(include_context=False)},
            )

        if verif_req.contract_version not in SUPPORTED_CONTRACT_VERSIONS:
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content={
                    "error": "unsupported_contract_version",
                    "detail": (
                        f"Unsupported contract_version {verif_req.contract_version!r}; "
                        f"supported: {sorted(SUPPORTED_CONTRACT_VERSIONS)}"
                    ),
                },
                headers={"X-KAI-Contract-Version": config.contract_version},
            )

        adapter = active_registry.resolve(verif_req.artifact.kind, verif_req.options.engine)
        if adapter is None:
            # Deliver an explicit UNSUPPORTED report with full immutable artifact/spec hashes
            lock = get_worker_image_lock()
            unsup_results = [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.UNSUPPORTED,
                    assurance=AssuranceClass.DEDUCTIVE,
                    verified_artifact=verif_req.artifact.kind,
                    locator=ob.locator,
                    reason=(
                        f"No registered capability for artifact.kind={verif_req.artifact.kind!r} "
                        f"and options.engine={verif_req.options.engine!r}"
                    ),
                )
                for ob in verif_req.obligations
            ]
            ev = EvidenceRecord(
                artifact_hash=verif_req.artifact.bundle_hash(config),
                spec_hash=verif_req.specification.bundle_hash(config),
                spec_id=verif_req.specification.id,
                spec_supplied_by=verif_req.specification.supplied_by,
                engine=verif_req.options.engine,
                engine_version="unregistered",
                adapter_version=__version__,
                worker_image_id=lock["image_id"],
                worker_rootfs_digest=lock["rootfs_digest"],
                worker_input_bundle_hash="",
                entrypoint=verif_req.artifact.entrypoint,
                formal_assumptions=verif_req.scope.formal_assumptions,
                descriptive_assumptions=verif_req.scope.descriptive_assumptions,
                unverified_dependencies=verif_req.scope.unverified_dependencies,
            )
            rep = aggregate_report(
                request=verif_req,
                raw_results=unsup_results,
                evidence=ev,
                limitations=["Requested capability or engine is not registered in this KAI release."],
            )
            return JSONResponse(status_code=status.HTTP_200_OK, content=rep.model_dump(mode="json"))

        try:
            adapter.validate_request(verif_req)
        except AdapterRequestValidationError as exc:
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content={"error": "adapter_validation_error", "detail": str(exc)},
            )

        cap = adapter.capabilities()
        prov_key = compute_provenance_cache_key(verif_req, cap, config)
        if cache is not None:
            cached_rep = cache.get(prov_key)
            if cached_rep is not None:
                body_cached = cached_rep.model_dump(mode="json")
                body_cached["evidence"].setdefault("extra", {})["provenance_key"] = prov_key
                body_cached["evidence"]["extra"]["cache_hit"] = True
                return JSONResponse(
                    status_code=status.HTTP_200_OK,
                    content=body_cached,
                    headers={
                        "X-KAI-Contract-Version": config.contract_version,
                        "X-KAI-Cache": "HIT",
                        "X-KAI-Provenance-Key": prov_key,
                    },
                )

        try:
            report = await anyio.to_thread.run_sync(
                execute_verification,
                adapter,
                verif_req,
                active_admission,
            )
        except AdapterRequestValidationError as exc:
            # prepare() parses the embedded artifact/spec documents, so a malformed one surfaces here.
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content={"error": "adapter_validation_error", "detail": str(exc)},
            )
        except AdmissionSaturatedError as exc:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"error": "admission_saturated", "detail": str(exc)},
                headers={
                    "Retry-After": str(exc.retry_after_seconds),
                    "X-KAI-Contract-Version": config.contract_version,
                },
            )

        report.evidence.extra["provenance_key"] = prov_key
        report.evidence.extra["cache_hit"] = False
        if cache is not None:
            cache.put(prov_key, report)

        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=report.model_dump(mode="json"),
            headers={
                "X-KAI-Contract-Version": config.contract_version,
                "X-KAI-Cache": ("MISS" if cache is not None else "BYPASS"),
                "X-KAI-Provenance-Key": prov_key,
            },
        )

    return application


app = create_app()
