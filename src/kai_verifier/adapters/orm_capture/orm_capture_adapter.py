"""ORM query capture adapter reusing the M2-01 isolated SQL Z3 verifier (M2-05).

Verifies actual emitted SQL + concrete bound parameters + binding contract + caller-supplied
identity provenance. Missing or unverified provenance fails closed as INCONCLUSIVE.
"""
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

_SQL_RUNNER_BYTES = (
    Path(__file__).resolve().parent.parent / "sql" / "worker_sql_runner.py"
).read_bytes()


class ORMCaptureAdapter(VerifierAdapter):
    def capabilities(self) -> CapabilityDeclaration:
        lock = get_worker_image_lock()
        return CapabilityDeclaration(
            capability_id="orm_capture",
            engine="orm_capture",
            engine_version="sqlglot 25.34.0 + z3-solver 4.13.4 (reusing M2-01 SQL engine)",
            adapter_version=__version__,
            worker_image_id=lock["image_id"],
            worker_rootfs_digest=lock["rootfs_digest"],
            artifact_kind="orm_capture",
            language_and_version="ORM Emitted SQL Capture + Parameter Bindings (Postgres/MySQL/SQLite/T-SQL)",
            supported_fragment=(
                "Captured single-table SELECT SQL query, concrete bound parameter map, parameter "
                "binding contract, and caller-supplied authenticated identity provenance"
            ),
            accepted_spec_format="orm_binding_v1",
            semantics={
                "reuses_sql_adapter_engine": True,
                "provenance_requirement": "authenticated_tenant and verified_binding_chain==true required; missing provenance -> INCONCLUSIVE",
                "verified_scope": "captured_emitted_query_path_only",
            },
            bounds={"symbolic_rows": 1, "captured_paths": 1},
            assurance_class=AssuranceClass.DEDUCTIVE,
            limitations=[
                "Verifies strictly the submitted captured SQL execution path and bound parameters under caller-supplied identity provenance.",
                "Does NOT prove end-to-end Java/JPA/Hibernate/ORM repository method translation across uncaptured branches; full repository-to-SQL mapping requires a separate proof.",
                "Inherits M2-01 single-table non-null SQL predicate boundaries.",
            ],
        )

    def validate_request(self, request: VerificationRequest) -> None:
        if request.artifact.kind != "orm_capture":
            raise AdapterRequestValidationError(
                f"orm_capture adapter requires artifact.kind=='orm_capture', got {request.artifact.kind!r}"
            )
        if request.specification.format != "orm_binding_v1":
            raise AdapterRequestValidationError(
                f"orm_capture adapter requires specification.format=='orm_binding_v1', got {request.specification.format!r}"
            )
        if request.options.engine not in ("orm_capture", "sql", "z3"):
            raise AdapterRequestValidationError(f"Unsupported engine {request.options.engine!r} for orm_capture adapter")

    def prepare(self, request: VerificationRequest) -> PreparedJob:
        artifact_hash = request.artifact.bundle_hash()
        spec_hash = request.specification.bundle_hash()

        try:
            capture_doc = json.loads(request.artifact.files[0].content)
            spec_doc = json.loads(request.specification.files[0].content)
        except json.JSONDecodeError as exc:
            raise AdapterRequestValidationError(f"Invalid JSON in orm_capture bundle: {exc}") from exc

        if not isinstance(capture_doc, dict) or "emitted_sql" not in capture_doc or "bound_parameters" not in capture_doc:
            raise AdapterRequestValidationError("orm_capture artifact JSON requires 'emitted_sql' and 'bound_parameters'")
        if not isinstance(spec_doc, dict) or "table" not in spec_doc or "columns" not in spec_doc or "tenant_column" not in spec_doc:
            raise AdapterRequestValidationError("orm_binding_v1 spec JSON requires 'table', 'columns', and 'tenant_column'")

        captured_path = str(capture_doc.get("captured_path") or request.artifact.entrypoint)
        prov = capture_doc.get("identity_provenance")
        bound_params = capture_doc["bound_parameters"]
        if not isinstance(bound_params, dict):
            raise AdapterRequestValidationError("'bound_parameters' must be an object")

        required_param = spec_doc.get("required_tenant_parameter")
        provenance_missing_reason: str | None = None
        auth_tenant: Any = None
        prov_assumptions: list[str] = []

        if not isinstance(prov, dict) or prov.get("authenticated_tenant") in (None, ""):
            provenance_missing_reason = "Missing caller-supplied identity_provenance.authenticated_tenant"
        elif prov.get("verified_binding_chain") is not True:
            provenance_missing_reason = "identity_provenance.verified_binding_chain is not true; caller binding link unverified"
        elif required_param and required_param not in bound_params:
            provenance_missing_reason = f"Required bound parameter {required_param!r} missing from captured bound_parameters"
        else:
            auth_tenant = prov["authenticated_tenant"]
            prov_source = prov.get("source", "caller_supplied_context")
            prov_assumptions.append(
                f"Caller identity provenance links authenticated_tenant={auth_tenant!r} from {prov_source!r} to captured execution path {captured_path!r}"
            )

        sql_spec = {
            "dialect": spec_doc.get("dialect", "postgres"),
            "table": spec_doc["table"],
            "columns": spec_doc["columns"],
            "tenant_column": spec_doc["tenant_column"],
            "parameters": spec_doc.get("parameters") or {},
            "bound_params": bound_params,
            "caller_tenant_value": auth_tenant,
            "non_null_columns": spec_doc.get("non_null_columns", True),
        }

        worker_files: dict[str, bytes] = {
            "_kai_sql_runner.py": _SQL_RUNNER_BYTES,
            "job.json": json.dumps(
                {
                    "sql": capture_doc["emitted_sql"],
                    "spec": sql_spec,
                    "query_timeout_ms": max(200, request.options.timeout_ms - 250),
                }
            ).encode("utf-8"),
        }

        return PreparedJob(
            artifact_hash=artifact_hash,
            spec_hash=spec_hash,
            worker_files=worker_files,
            worker_argv=[WORKER_PYTHON, "/work/in/_kai_sql_runner.py"],
            timeout_ms=request.options.timeout_ms,
            metadata={
                "captured_path": captured_path,
                "emitted_sql": capture_doc["emitted_sql"],
                "bound_parameters": bound_params,
                "identity_provenance": prov,
                "provenance_missing_reason": provenance_missing_reason,
                "provenance_assumptions": prov_assumptions,
                "dialect": sql_spec["dialect"],
            },
        )

    def verify(self, prepared: PreparedJob) -> RawVerificationOutcome:
        if prepared.metadata.get("provenance_missing_reason") is not None:
            return RawVerificationOutcome(
                worker_result=None,
                parsed_payload={
                    "status": "INCONCLUSIVE",
                    "reason": prepared.metadata["provenance_missing_reason"],
                    "skipped_due_to_missing_provenance": True,
                },
            )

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
                adapter_error=f"ORM SQL worker failed (exit={wr.exit_code}): {wr.stderr.strip()}",
            )
        try:
            payload = json.loads(wr.stdout)
        except json.JSONDecodeError as exc:
            return RawVerificationOutcome(worker_result=wr, adapter_error=f"Invalid ORM worker JSON: {exc}")
        return RawVerificationOutcome(worker_result=wr, parsed_payload=payload)

    def normalize(
        self,
        request: VerificationRequest,
        prepared: PreparedJob,
        raw: RawVerificationOutcome,
    ) -> list[ObligationResult]:
        cpath = prepared.metadata["captured_path"]
        scope_str = (
            f"Captured ORM query path '{cpath}' "
            f"(assumptions: {prepared.metadata['provenance_assumptions']}; does not prove uncaptured ORM branches)"
        )

        if prepared.metadata.get("provenance_missing_reason") is not None and raw.adapter_error is None and raw.worker_result is None:
            return [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.INCONCLUSIVE,
                    assurance=AssuranceClass.DEDUCTIVE,
                    verified_artifact="orm_captured_query_path",
                    scope=scope_str,
                    locator=ob.locator,
                    reason=prepared.metadata["provenance_missing_reason"],
                )
                for ob in request.obligations
            ]

        wr = raw.worker_result
        if wr is not None and wr.timed_out:
            return [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.INCONCLUSIVE,
                    assurance=AssuranceClass.DEDUCTIVE,
                    verified_artifact="orm_captured_query_path",
                    scope=scope_str,
                    locator=ob.locator,
                    reason="ORM SQL verification timed out",
                )
                for ob in request.obligations
            ]

        if raw.adapter_error or wr is None or wr.exit_code != 0 or not isinstance(raw.parsed_payload, dict):
            err = raw.adapter_error or "ORM SQL worker failed"
            return [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.ERROR,
                    assurance=AssuranceClass.DEDUCTIVE,
                    verified_artifact="orm_captured_query_path",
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
            w_val = bool(p.get("witness_validated", False))
            cex = [
                Counterexample(
                    input=p.get("witness") or {},
                    expected={"row_tenant": p.get("expected_tenant")},
                    actual={"row_tenant": p.get("actual_row_tenant")},
                    source_location=cpath,
                )
            ]

        return [
            ObligationResult(
                id=ob.id,
                status=st,
                assurance=AssuranceClass.DEDUCTIVE,
                verified_artifact="orm_captured_query_path",
                scope=scope_str,
                bounds={"symbolic_rows": 1, "captured_paths": 1},
                locator=ob.locator,
                counterexamples=cex,
                counterexample_coverage=("representative" if cex else "none"),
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
            "captured_path": prepared.metadata.get("captured_path"),
            "bound_parameters": prepared.metadata.get("bound_parameters"),
            "identity_provenance": prepared.metadata.get("identity_provenance"),
            "provenance_assumptions": prepared.metadata.get("provenance_assumptions"),
            "reused_engine": "sql (worker_sql_runner.py)",
        }
        if isinstance(raw.parsed_payload, dict):
            extra["orm_sql_result"] = raw.parsed_payload
        return build_base_evidence(self, request, prepared, raw, extra=extra)
