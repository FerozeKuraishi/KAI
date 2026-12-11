"""Concrete OPA Rego decision evaluation adapter (`rego`, M2-04)."""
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

_REGO_RUNNER_BYTES = (Path(__file__).resolve().parent / "worker_rego_runner.py").read_bytes()
REGO_WORKER_IMAGE_ID = "rootfs-m2-v1"


class RegoAdapter(VerifierAdapter):
    def capabilities(self) -> CapabilityDeclaration:
        lock = get_worker_image_lock()
        m2_digest = lock["capability_images"][REGO_WORKER_IMAGE_ID]["rootfs_digest"]
        return CapabilityDeclaration(
            capability_id="rego",
            engine="opa",
            engine_version="OPA 1.0.0 (/opt/opa/opa check + eval)",
            adapter_version=__version__,
            worker_image_id=REGO_WORKER_IMAGE_ID,
            worker_rootfs_digest=m2_digest,
            artifact_kind="rego",
            language_and_version="OPA Rego v1 (OPA 1.0.0)",
            supported_fragment=(
                "Concrete OPA check + eval comparing candidate policy decision against an approved "
                "decision or reference Rego policy on explicit role/action/tenant input and static JSON data"
            ),
            accepted_spec_format="rego_equiv_v1",
            semantics={
                "undefined_handling": "INCONCLUSIVE unless spec.undefined_interpretation explicitly models undefined",
                "opa_binary": "/opt/opa/opa",
                "opa_version": "1.0.0",
                "evaluation_mode": "concrete_point_input",
            },
            bounds={"scope": "single_explicit_concrete_input_and_data_document"},
            assurance_class=AssuranceClass.INSTANCE_VALIDATION,
            limitations=[
                "Concrete single-input OPA evaluation (CHECKED_INSTANCE) is not a universal proof over all possible inputs or tenant datasets.",
                "Undefined Rego rule outcomes return INCONCLUSIVE unless an explicit undefined_interpretation is declared in the specification.",
            ],
        )

    def validate_request(self, request: VerificationRequest) -> None:
        if request.artifact.kind != "rego":
            raise AdapterRequestValidationError(f"rego adapter requires artifact.kind=='rego', got {request.artifact.kind!r}")
        if request.specification.format != "rego_equiv_v1":
            raise AdapterRequestValidationError(
                f"rego adapter requires specification.format=='rego_equiv_v1', got {request.specification.format!r}"
            )
        if request.options.engine not in ("opa", "rego"):
            raise AdapterRequestValidationError(f"Unsupported engine {request.options.engine!r} for rego adapter")

    def prepare(self, request: VerificationRequest) -> PreparedJob:
        artifact_hash = request.artifact.bundle_hash()
        spec_hash = request.specification.bundle_hash()
        lock = get_worker_image_lock()
        m2_digest = lock["capability_images"][REGO_WORKER_IMAGE_ID]["rootfs_digest"]

        rego_files = [f for f in request.artifact.files if f.path.lower().endswith(".rego")]
        if not rego_files:
            raise AdapterRequestValidationError("rego artifact must contain a .rego policy file")
        cand_file = rego_files[0]

        spec_json_files = [f for f in request.specification.files if f.path.lower().endswith(".json")]
        approved_rego_files = [f for f in request.specification.files if f.path.lower().endswith(".rego")]
        if not spec_json_files:
            raise AdapterRequestValidationError("rego_equiv_v1 specification must contain a .json spec file")

        try:
            spec_doc = json.loads(spec_json_files[0].content)
            if not isinstance(spec_doc, dict) or "decision_path" not in spec_doc or "input" not in spec_doc:
                raise AdapterRequestValidationError("rego_equiv_v1 JSON requires 'decision_path' and 'input'")
        except json.JSONDecodeError as exc:
            raise AdapterRequestValidationError(f"Invalid JSON in rego_equiv_v1 spec: {exc}") from exc

        data_doc = spec_doc.get("data") or {}
        input_doc = spec_doc["input"]

        worker_files: dict[str, bytes] = {
            "_kai_rego_runner.py": _REGO_RUNNER_BYTES,
            "candidate.rego": cand_file.raw_bytes(),
            "data.json": json.dumps(data_doc).encode("utf-8"),
            "input.json": json.dumps(input_doc).encode("utf-8"),
        }
        has_approved_rego = bool(approved_rego_files)
        if has_approved_rego:
            worker_files["approved.rego"] = approved_rego_files[0].raw_bytes()

        worker_files["job.json"] = json.dumps(
            {"spec": spec_doc, "has_approved_policy": has_approved_rego}
        ).encode("utf-8")

        return PreparedJob(
            artifact_hash=artifact_hash,
            spec_hash=spec_hash,
            worker_files=worker_files,
            worker_argv=[WORKER_PYTHON, "/work/in/_kai_rego_runner.py"],
            timeout_ms=request.options.timeout_ms,
            image_id=REGO_WORKER_IMAGE_ID,
            rootfs_digest=m2_digest,
            metadata={
                "candidate_file": cand_file.path,
                "decision_path": spec_doc["decision_path"],
                "input": input_doc,
                "data": data_doc,
                "undefined_interpretation": spec_doc.get("undefined_interpretation"),
            },
        )

    def verify(self, prepared: PreparedJob) -> RawVerificationOutcome:
        wr = execute_in_isolated_worker(
            argv=prepared.worker_argv,
            files=prepared.worker_files,
            timeout_ms=prepared.timeout_ms,
            image_id_override=prepared.image_id,
        )
        if wr.timed_out:
            return RawVerificationOutcome(worker_result=wr)
        if wr.exit_code != 0:
            return RawVerificationOutcome(
                worker_result=wr,
                adapter_error=f"OPA Rego worker failed (exit={wr.exit_code}): {wr.stderr.strip()}",
            )
        try:
            payload = json.loads(wr.stdout)
        except json.JSONDecodeError as exc:
            return RawVerificationOutcome(worker_result=wr, adapter_error=f"Invalid Rego worker JSON: {exc}")
        return RawVerificationOutcome(worker_result=wr, parsed_payload=payload)

    def normalize(
        self,
        request: VerificationRequest,
        prepared: PreparedJob,
        raw: RawVerificationOutcome,
    ) -> list[ObligationResult]:
        wr = raw.worker_result
        dpath = prepared.metadata["decision_path"]
        cfile = prepared.metadata["candidate_file"]
        scope_str = f"Concrete OPA Rego evaluation of {cfile} at {dpath} on explicit input"

        if wr is not None and wr.timed_out:
            return [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.INCONCLUSIVE,
                    assurance=AssuranceClass.INSTANCE_VALIDATION,
                    verified_artifact="rego_concrete_decision",
                    scope=scope_str,
                    locator=ob.locator,
                    reason="OPA worker timed out",
                )
                for ob in request.obligations
            ]

        if raw.adapter_error or wr is None or wr.exit_code != 0 or not isinstance(raw.parsed_payload, dict):
            err = raw.adapter_error or "OPA Rego worker returned no payload"
            return [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.ERROR,
                    assurance=AssuranceClass.INSTANCE_VALIDATION,
                    verified_artifact="rego_concrete_decision",
                    scope=scope_str,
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
                    input=prepared.metadata["input"],
                    expected=p.get("approved_decision"),
                    actual=p.get("candidate_decision"),
                    source_location=f"{cfile}:{dpath}",
                )
            ]

        return [
            ObligationResult(
                id=ob.id,
                status=st,
                assurance=AssuranceClass.INSTANCE_VALIDATION,
                verified_artifact="rego_concrete_decision",
                scope=scope_str,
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
        p = raw.parsed_payload if isinstance(raw.parsed_payload, dict) else {}
        extra: dict[str, Any] = {
            "policy_file": prepared.metadata.get("candidate_file"),
            "decision_path": prepared.metadata.get("decision_path"),
            "input": prepared.metadata.get("input"),
            "data": prepared.metadata.get("data"),
            "builtins_detected": p.get("builtins", []),
            "undefined_interpretation": prepared.metadata.get("undefined_interpretation"),
            "opa_result": p,
        }
        return build_base_evidence(self, request, prepared, raw, extra=extra)
