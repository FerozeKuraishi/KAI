"""Resolved Terraform plan JSON concrete policy evaluator adapter (M2-03)."""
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

_TF_RUNNER_BYTES = (Path(__file__).resolve().parent / "worker_tf_runner.py").read_bytes()


class TerraformAdapter(VerifierAdapter):
    def capabilities(self) -> CapabilityDeclaration:
        lock = get_worker_image_lock()
        return CapabilityDeclaration(
            capability_id="terraform",
            engine="terraform_plan",
            engine_version=f"kai-tf-plan-evaluator 0.1.0 (CPython {lock['tools']['python']})",
            adapter_version=__version__,
            worker_image_id=lock["image_id"],
            worker_rootfs_digest=lock["rootfs_digest"],
            artifact_kind="terraform",
            language_and_version="HashiCorp Terraform Plan JSON (format_version 1.x) + optional HCL context",
            supported_fragment=(
                "Concrete evaluation of resolved Terraform plan JSON resource_changes for public "
                "database accessibility and public CIDR ingress (0.0.0.0/0, ::/0) with explicit "
                "after_unknown uncertainty preservation"
            ),
            accepted_spec_format="tf_ingress_v1",
            semantics={
                "decision_input": "resolved_terraform_plan_json",
                "accompanying_hcl_role": "recorded_source_context_only_not_evaluated",
                "unknown_computed_handling": "fail_closed_to_INCONCLUSIVE",
                "cloud_execution": "none (offline plan JSON evaluation; no terraform apply or credentials)",
            },
            bounds={"scope": "submitted_resolved_plan_instance"},
            assurance_class=AssuranceClass.INSTANCE_VALIDATION,
            limitations=[
                "Evaluates strictly the submitted resolved Terraform plan JSON instance (CHECKED_INSTANCE), not deployed cloud state or out-of-band drift.",
                "Accompanying .tf HCL files are hashed as source context only; the verification decision uses the resolved plan JSON.",
                "Provider-computed fields marked in after_unknown that control ingress decisions return INCONCLUSIVE.",
            ],
        )

    def validate_request(self, request: VerificationRequest) -> None:
        if request.artifact.kind != "terraform":
            raise AdapterRequestValidationError(
                f"terraform adapter requires artifact.kind=='terraform', got {request.artifact.kind!r}"
            )
        if request.specification.format != "tf_ingress_v1":
            raise AdapterRequestValidationError(
                f"terraform adapter requires specification.format=='tf_ingress_v1', got {request.specification.format!r}"
            )
        if request.options.engine not in ("terraform_plan", "terraform"):
            raise AdapterRequestValidationError(f"Unsupported engine {request.options.engine!r} for terraform adapter")
        if not any(f.path.lower().endswith(".json") for f in request.artifact.files):
            raise AdapterRequestValidationError("Terraform artifact bundle must include a resolved plan .json file")

    def prepare(self, request: VerificationRequest) -> PreparedJob:
        artifact_hash = request.artifact.bundle_hash()
        spec_hash = request.specification.bundle_hash()

        json_files = [f for f in request.artifact.files if f.path.lower().endswith(".json")]
        hcl_files = [f.path for f in request.artifact.files if f.path.lower().endswith((".tf", ".tfvars"))]
        plan_file = json_files[0]

        try:
            spec_doc = json.loads(request.specification.files[0].content)
            if not isinstance(spec_doc, dict):
                raise AdapterRequestValidationError("tf_ingress_v1 spec root must be a JSON object")
        except json.JSONDecodeError as exc:
            raise AdapterRequestValidationError(f"Invalid JSON in tf_ingress_v1 spec: {exc}") from exc

        job_doc = {"plan_json": plan_file.content, "spec": spec_doc}
        return PreparedJob(
            artifact_hash=artifact_hash,
            spec_hash=spec_hash,
            worker_files={
                "_kai_tf_runner.py": _TF_RUNNER_BYTES,
                "job.json": json.dumps(job_doc).encode("utf-8"),
            },
            worker_argv=[WORKER_PYTHON, "/work/in/_kai_tf_runner.py"],
            timeout_ms=request.options.timeout_ms,
            metadata={
                "decision_input_file": plan_file.path,
                "context_only_hcl_files": hcl_files,
            },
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
                adapter_error=f"Terraform plan worker failed (exit={wr.exit_code}): {wr.stderr.strip()}",
            )
        try:
            payload = json.loads(wr.stdout)
        except json.JSONDecodeError as exc:
            return RawVerificationOutcome(worker_result=wr, adapter_error=f"Invalid TF worker JSON: {exc}")
        return RawVerificationOutcome(worker_result=wr, parsed_payload=payload)

    def normalize(
        self,
        request: VerificationRequest,
        prepared: PreparedJob,
        raw: RawVerificationOutcome,
    ) -> list[ObligationResult]:
        wr = raw.worker_result
        plan_path = prepared.metadata["decision_input_file"]
        hcl_ctx = prepared.metadata["context_only_hcl_files"]
        scope_str = (
            f"Submitted Terraform plan JSON '{plan_path}'"
            + (f" (HCL files {hcl_ctx} recorded as source context only; decision uses '{plan_path}')" if hcl_ctx else "")
        )

        if wr is not None and wr.timed_out:
            return [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.INCONCLUSIVE,
                    assurance=AssuranceClass.INSTANCE_VALIDATION,
                    verified_artifact="terraform_plan_json",
                    scope=scope_str,
                    locator=ob.locator,
                    reason="Terraform plan evaluation timed out",
                )
                for ob in request.obligations
            ]

        if raw.adapter_error or wr is None or wr.exit_code != 0 or not isinstance(raw.parsed_payload, dict):
            err = raw.adapter_error or "Terraform plan worker returned no payload"
            return [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.ERROR,
                    assurance=AssuranceClass.INSTANCE_VALIDATION,
                    verified_artifact="terraform_plan_json",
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
            for v in p.get("violations") or []:
                cex.append(
                    Counterexample(
                        input={"resource_address": v["resource_address"], "field": v["field"]},
                        expected=v["expected"],
                        actual=v["actual"],
                        source_location=f"{plan_path}:{v['resource_address']}#{v['field']}",
                    )
                )

        return [
            ObligationResult(
                id=ob.id,
                status=st,
                assurance=AssuranceClass.INSTANCE_VALIDATION,
                verified_artifact="terraform_plan_json",
                scope=scope_str,
                locator=ob.locator,
                counterexamples=cex,
                counterexample_coverage=("all_detected_in_plan" if cex else "none"),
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
            "decision_input_used": prepared.metadata.get("decision_input_file"),
            "accompanying_hcl_context_only": prepared.metadata.get("context_only_hcl_files"),
        }
        if isinstance(raw.parsed_payload, dict):
            extra["plan_evaluation"] = raw.parsed_payload
        return build_base_evidence(self, request, prepared, raw, extra=extra)
