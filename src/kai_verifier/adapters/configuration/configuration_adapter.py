"""Strict JSON and YAML 1.2 configuration validator adapter (M2-02)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from kai_verifier import __version__
from kai_verifier.adapters.base import (
    AdapterRequestValidationError,
    PreparedJob,
    RawVerificationOutcome,
    VerifierAdapter,
    build_base_evidence,
)
from kai_verifier.models import (
    AssuranceClass,
    CapabilityDeclaration,
    Counterexample,
    EvidenceRecord,
    ObligationResult,
    VerdictStatus,
    VerificationRequest,
)
from kai_verifier.worker_bridge import (
    WORKER_PYTHON,
    execute_in_isolated_worker,
    get_worker_image_lock,
)

_CFG_RUNNER_BYTES = (Path(__file__).resolve().parent / "worker_config_runner.py").read_bytes()


class ConfigurationAdapter(VerifierAdapter):
    def capabilities(self) -> CapabilityDeclaration:
        lock = get_worker_image_lock()
        return CapabilityDeclaration(
            capability_id="configuration",
            engine="configuration",
            engine_version="ruamel.yaml 0.18.6 (YAML 1.2) + jsonschema 4.23.0",
            adapter_version=__version__,
            worker_image_id=lock["image_id"],
            worker_rootfs_digest=lock["rootfs_digest"],
            artifact_kind="configuration",
            language_and_version="JSON (RFC 8259) / YAML 1.2 Core Schema",
            supported_fragment=(
                "Strict duplicate-key-rejecting JSON and YAML 1.2 parsing (rejecting anchors, aliases, "
                "merge keys, and custom tags), JSON Schema Draft 2020-12, and typed cross-field rules"
            ),
            accepted_spec_format="config_rules_v1",
            semantics={
                "yaml_version": "1.2",
                "yaml_scalar_resolution": "YAML 1.2 Core Schema (NO, on, off, yes resolve as strings, not booleans)",
                "reject_duplicate_keys": True,
                "reject_aliases_and_merge_keys": True,
                "reject_custom_tags": True,
                "parser_versions": {"ruamel.yaml": "0.18.6", "jsonschema": "4.23.0"},
            },
            bounds={"max_nesting_depth": 16, "scope": "single_concrete_document_instance"},
            assurance_class=AssuranceClass.INSTANCE_VALIDATION,
            limitations=[
                "Concrete instance validation (CHECKED_INSTANCE) applies only to the submitted document — never a universal proof over all valid instances.",
                "Unresolved template/unknown sentinel values return INCONCLUSIVE.",
            ],
        )

    def validate_request(self, request: VerificationRequest) -> None:
        if request.artifact.kind != "configuration":
            raise AdapterRequestValidationError(
                f"configuration adapter requires artifact.kind=='configuration', got {request.artifact.kind!r}"
            )
        if request.specification.format != "config_rules_v1":
            raise AdapterRequestValidationError(
                f"configuration adapter requires specification.format=='config_rules_v1', got {request.specification.format!r}"
            )
        if request.options.engine not in ("configuration", "jsonschema"):
            raise AdapterRequestValidationError(f"Unsupported engine {request.options.engine!r} for configuration adapter")

    def prepare(self, request: VerificationRequest) -> PreparedJob:
        artifact_hash = request.artifact.bundle_hash()
        spec_hash = request.specification.bundle_hash()
        f0 = request.artifact.files[0]
        lower_p = f0.path.lower()
        if lower_p.endswith(".json"):
            fmt = "json"
        elif lower_p.endswith((".yaml", ".yml")):
            fmt = "yaml"
        else:
            raise AdapterRequestValidationError(f"Configuration file must end with .json, .yaml, or .yml: {f0.path!r}")

        try:
            spec_doc = json.loads(request.specification.files[0].content)
            if not isinstance(spec_doc, dict):
                raise AdapterRequestValidationError("config_rules_v1 root must be a JSON object")
        except json.JSONDecodeError as exc:
            raise AdapterRequestValidationError(f"Invalid JSON in config_rules_v1 spec: {exc}") from exc

        job_doc = {"format": fmt, "content": f0.content, "spec": spec_doc}
        return PreparedJob(
            artifact_hash=artifact_hash,
            spec_hash=spec_hash,
            worker_files={
                "_kai_cfg_runner.py": _CFG_RUNNER_BYTES,
                "job.json": json.dumps(job_doc).encode("utf-8"),
            },
            worker_argv=[WORKER_PYTHON, "/work/in/_kai_cfg_runner.py"],
            timeout_ms=request.options.timeout_ms,
            metadata={"format": fmt, "file_path": f0.path},
        )

    def verify(self, prepared: PreparedJob) -> RawVerificationOutcome:
        wr = execute_in_isolated_worker(
            argv=prepared.worker_argv,
            files=prepared.worker_files,
            timeout_ms=prepared.timeout_ms,
        )
        if wr.timed_out:
            return RawVerificationOutcome(worker_result=wr)
        if wr.exit_code != 0:
            return RawVerificationOutcome(
                worker_result=wr,
                adapter_error=f"Configuration worker failed (exit={wr.exit_code}): {wr.stderr.strip()}",
            )
        try:
            payload = json.loads(wr.stdout)
        except json.JSONDecodeError as exc:
            return RawVerificationOutcome(worker_result=wr, adapter_error=f"Invalid config worker JSON: {exc}")
        return RawVerificationOutcome(worker_result=wr, parsed_payload=payload)

    def normalize(
        self,
        request: VerificationRequest,
        prepared: PreparedJob,
        raw: RawVerificationOutcome,
    ) -> list[ObligationResult]:
        wr = raw.worker_result
        if wr is not None and wr.timed_out:
            return [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.INCONCLUSIVE,
                    assurance=AssuranceClass.INSTANCE_VALIDATION,
                    verified_artifact=f"configuration_{prepared.metadata['format']}",
                    locator=ob.locator,
                    reason="Configuration worker timed out",
                )
                for ob in request.obligations
            ]

        if raw.adapter_error or wr is None or wr.exit_code != 0 or not isinstance(raw.parsed_payload, dict):
            err = raw.adapter_error or "Configuration worker returned no payload"
            return [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.ERROR,
                    assurance=AssuranceClass.INSTANCE_VALIDATION,
                    verified_artifact=f"configuration_{prepared.metadata['format']}",
                    locator=ob.locator,
                    reason=err,
                )
                for ob in request.obligations
            ]

        p = raw.parsed_payload
        st = VerdictStatus(p["status"])
        cex: list[Counterexample] = []
        w_val: bool | None = None
        if st == VerdictStatus.VIOLATED:
            w_val = True
            cex = [
                Counterexample(
                    input={"field": p.get("offending_field"), "rule": p.get("offending_rule")},
                    expected="compliant configuration instance",
                    actual=p.get("reason"),
                    source_location=f"{prepared.metadata['file_path']}:{p.get('offending_field')}",
                )
            ]

        return [
            ObligationResult(
                id=ob.id,
                status=st,
                assurance=AssuranceClass.INSTANCE_VALIDATION,
                verified_artifact=f"configuration_{prepared.metadata['format']}",
                scope=f"Concrete {prepared.metadata['format'].upper()} instance ({prepared.metadata['file_path']})",
                locator=ob.locator,
                counterexamples=cex,
                counterexample_coverage=("concrete_instance" if cex else "none"),
                witness_validated=w_val,
                reason=p.get("reason", ""),
            )
            for ob in request.obligations
        ]

    def collect_evidence(
        self,
        request: VerificationRequest,
        prepared: PreparedJob,
        raw: RawVerificationOutcome,
    ) -> EvidenceRecord:
        extra: dict[str, Any] = {
            "format": prepared.metadata.get("format"),
            "parser_config": {
                "yaml_version": "1.2",
                "allow_duplicate_keys": False,
                "allow_aliases": False,
                "allow_merge_keys": False,
                "allow_custom_tags": False,
            },
        }
        if isinstance(raw.parsed_payload, dict):
            extra["validator_payload"] = raw.parsed_payload
        return build_base_evidence(self, request, prepared, raw, extra=extra)
