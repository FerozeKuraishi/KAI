"""Restricted SQL SELECT predicate tenant-isolation adapter (M2-01)."""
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

_SQL_RUNNER_BYTES = (Path(__file__).resolve().parent / "worker_sql_runner.py").read_bytes()


class SQLAdapter(VerifierAdapter):
    def capabilities(self) -> CapabilityDeclaration:
        lock = get_worker_image_lock()
        return CapabilityDeclaration(
            capability_id="sql",
            engine="sql",
            engine_version="sqlglot 25.34.0 + z3-solver 4.13.4",
            adapter_version=__version__,
            worker_image_id=lock["image_id"],
            worker_rootfs_digest=lock["rootfs_digest"],
            artifact_kind="sql",
            language_and_version="SQL (postgres, mysql, sqlite, tsql single-table SELECT)",
            supported_fragment=(
                "Single-table SELECT WHERE predicates (=, !=, <, <=, >, >=, IN, AND, OR, NOT, parentheses) "
                "over non-null int/string/bool columns and named parameters"
            ),
            accepted_spec_format="sql_isolation_v1",
            semantics={
                "parser": "sqlglot==25.34.0",
                "solver": "z3-solver==4.13.4.0",
                "null_semantics": "non_null_columns_required (NULL/IS/COALESCE rejected fail-closed)",
                "bag_semantics": "row_predicate_implication (every selected row satisfies tenant == caller_tenant)",
                "witness_validation": "independent_sqlglot_ast_row_evaluator",
            },
            bounds={"symbolic_rows": 1, "note": "Single arbitrary row quantifier suffices for pure row-level WHERE predicates"},
            assurance_class=AssuranceClass.DEDUCTIVE,
            limitations=[
                "Models strictly supported single-table WHERE predicate row-selection semantics over non-null columns.",
                "NULL/three-valued logic, JOINs, subqueries, CTEs, aggregates, LIKE, and arbitrary SQL functions fail closed as UNSUPPORTED.",
            ],
        )

    def validate_request(self, request: VerificationRequest) -> None:
        if request.artifact.kind != "sql":
            raise AdapterRequestValidationError(f"sql adapter requires artifact.kind=='sql', got {request.artifact.kind!r}")
        if request.specification.format != "sql_isolation_v1":
            raise AdapterRequestValidationError(
                f"sql adapter requires specification.format=='sql_isolation_v1', got {request.specification.format!r}"
            )
        if request.options.engine not in ("sql", "z3"):
            raise AdapterRequestValidationError(f"Unsupported engine {request.options.engine!r} for sql adapter")

    def prepare(self, request: VerificationRequest) -> PreparedJob:
        artifact_hash = request.artifact.bundle_hash()
        spec_hash = request.specification.bundle_hash()
        try:
            spec_doc = json.loads(request.specification.files[0].content)
            if not isinstance(spec_doc, dict) or "table" not in spec_doc or "columns" not in spec_doc or "tenant_column" not in spec_doc:
                raise AdapterRequestValidationError("sql_isolation_v1 spec requires 'table', 'columns', and 'tenant_column'")
        except json.JSONDecodeError as exc:
            raise AdapterRequestValidationError(f"Invalid JSON in sql_isolation_v1 spec: {exc}") from exc

        sql_text = request.artifact.files[0].content
        job_doc = {
            "sql": sql_text,
            "spec": spec_doc,
            "query_timeout_ms": max(200, request.options.timeout_ms - 250),
        }
        worker_files = {
            "_kai_sql_runner.py": _SQL_RUNNER_BYTES,
            "job.json": json.dumps(job_doc).encode("utf-8"),
        }
        return PreparedJob(
            artifact_hash=artifact_hash,
            spec_hash=spec_hash,
            worker_files=worker_files,
            worker_argv=[WORKER_PYTHON, "/work/in/_kai_sql_runner.py"],
            timeout_ms=request.options.timeout_ms,
            metadata={"spec": spec_doc, "dialect": spec_doc.get("dialect", "postgres")},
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
                adapter_error=f"SQL worker failed (exit={wr.exit_code}): {wr.stderr.strip()}",
            )
        try:
            payload = json.loads(wr.stdout)
        except json.JSONDecodeError as exc:
            return RawVerificationOutcome(worker_result=wr, adapter_error=f"Invalid SQL worker JSON: {exc}")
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
                    assurance=AssuranceClass.DEDUCTIVE,
                    verified_artifact="sql_select_predicate",
                    locator=ob.locator,
                    reason=f"SQL solver timed out ({request.options.timeout_ms}ms)",
                )
                for ob in request.obligations
            ]

        if raw.adapter_error or wr is None or wr.exit_code != 0 or not isinstance(raw.parsed_payload, dict):
            err = raw.adapter_error or "SQL worker returned no payload"
            return [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.ERROR,
                    assurance=AssuranceClass.DEDUCTIVE,
                    verified_artifact="sql_select_predicate",
                    locator=ob.locator,
                    reason=err,
                )
                for ob in request.obligations
            ]

        p = raw.parsed_payload
        spec_obs = prepared.metadata["spec"].get("obligations")
        st = VerdictStatus(p["status"])
        scope_str = (
            f"Single-table SELECT on {prepared.metadata['spec']['table']} "
            f"(dialect={prepared.metadata['dialect']}, non_null_columns=True)"
        )

        out: list[ObligationResult] = []
        for ob in request.obligations:
            if isinstance(spec_obs, dict) and ob.id not in spec_obs:
                out.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.UNSUPPORTED,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="sql_select_predicate",
                        scope=scope_str,
                        locator=ob.locator,
                        reason=f"Obligation {ob.id!r} not mapped in sql_isolation_v1 specification",
                    )
                )
                continue

            cex: list[Counterexample] = []
            w_valid: bool | None = None
            if st == VerdictStatus.VIOLATED:
                w_valid = bool(p.get("witness_validated", False))
                cex = [
                    Counterexample(
                        input=p.get("witness") or {},
                        expected={"row_tenant": p.get("expected_tenant")},
                        actual={"row_tenant": p.get("actual_row_tenant")},
                        source_location=request.artifact.files[0].path,
                    )
                ]
            elif st == VerdictStatus.ERROR and "witness_validated" in p:
                w_valid = False

            out.append(
                ObligationResult(
                    id=ob.id,
                    status=st,
                    assurance=AssuranceClass.DEDUCTIVE,
                    verified_artifact="sql_select_predicate",
                    scope=scope_str,
                    bounds={"symbolic_rows": 1},
                    locator=ob.locator,
                    counterexamples=cex,
                    counterexample_coverage=("representative" if cex else "none"),
                    witness_validated=w_valid,
                    reason=p.get("reason", ""),
                )
            )
        return out

    def collect_evidence(
        self,
        request: VerificationRequest,
        prepared: PreparedJob,
        raw: RawVerificationOutcome,
    ) -> EvidenceRecord:
        extra: dict[str, Any] = {
            "parser": "sqlglot==25.34.0",
            "dialect": prepared.metadata.get("dialect"),
            "non_null_assumption": True,
            "row_bound": 1,
        }
        if isinstance(raw.parsed_payload, dict):
            extra["sql_worker_payload"] = raw.parsed_payload
        return build_base_evidence(self, request, prepared, raw, extra=extra)
