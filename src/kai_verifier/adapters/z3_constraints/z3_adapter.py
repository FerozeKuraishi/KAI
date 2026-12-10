"""Z3 typed constraint adapter implementing the 6-method VerifierAdapter contract (M1-03)."""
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
from kai_verifier.adapters.z3_constraints.grammar import (
    SUPPORTED_OVERFLOW_MODES,
    SUPPORTED_VAR_TYPES,
    ExpressionTypeError,
    UnsupportedExpressionError,
    audit_witness_independently,
    typecheck_ast,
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

_RUNNER_SCRIPT_BYTES = (Path(__file__).resolve().parent / "worker_z3_runner.py").read_bytes()


class Z3ConstraintAdapter(VerifierAdapter):
    def capabilities(self) -> CapabilityDeclaration:
        lock = get_worker_image_lock()
        return CapabilityDeclaration(
            capability_id="z3_constraints",
            engine="z3",
            engine_version=f"z3-solver {lock['tools']['z3_solver']} (CPython {lock['tools']['python']})",
            adapter_version=__version__,
            worker_image_id=lock["image_id"],
            worker_rootfs_digest=lock["rootfs_digest"],
            artifact_kind="z3_expression",
            language_and_version="z3_typed_v1",
            supported_fragment=(
                "Quantifier-free typed arithmetic and boolean constraints over math_int, "
                "int32 (checked intermediate overflow or wrap32 BitVec), and bool"
            ),
            accepted_spec_format="z3_typed_v1",
            semantics={
                "types": sorted(SUPPORTED_VAR_TYPES),
                "int32_overflow_modes": sorted(SUPPORTED_OVERFLOW_MODES),
                "witness_validation": "independent_pure_python_concrete_evaluator",
                "verified_artifact": "z3_expression_model",
            },
            bounds=None,
            assurance_class=AssuranceClass.DEDUCTIVE,
            limitations=[
                "Verifies strictly the submitted typed expression model — never source code in Java or any other programming language.",
                "Division, modulo, floating-point, strings, and quantifiers are outside the M1 z3_typed_v1 fragment and fail closed as UNSUPPORTED.",
            ],
        )

    def validate_request(self, request: VerificationRequest) -> None:
        if request.artifact.kind != "z3_expression":
            raise AdapterRequestValidationError(
                f"z3_constraints requires artifact.kind=='z3_expression', got {request.artifact.kind!r}"
            )
        if request.specification.format != "z3_typed_v1":
            raise AdapterRequestValidationError(
                f"z3_constraints requires specification.format=='z3_typed_v1', got {request.specification.format!r}"
            )
        if request.options.engine not in ("z3", "z3_constraints"):
            raise AdapterRequestValidationError(
                f"Unsupported engine {request.options.engine!r} for z3_constraints adapter"
            )

    def _parse_and_typecheck(self, request: VerificationRequest) -> dict[str, Any]:
        try:
            art_doc = json.loads(request.artifact.files[0].content)
            spec_doc = json.loads(request.specification.files[0].content)
        except json.JSONDecodeError as exc:
            raise AdapterRequestValidationError(f"Invalid JSON in z3_typed_v1 bundle: {exc}") from exc

        if not isinstance(art_doc, dict) or not isinstance(spec_doc, dict):
            raise AdapterRequestValidationError("Artifact and specification JSON roots must be objects")

        numeric_mode = art_doc.get("numeric_mode") or {}
        overflow_mode = numeric_mode.get("int32_overflow", "checked")
        if overflow_mode not in SUPPORTED_OVERFLOW_MODES:
            raise UnsupportedExpressionError(f"Unsupported int32_overflow mode: {overflow_mode!r}")

        raw_vars = art_doc.get("variables")
        if not isinstance(raw_vars, list) or not raw_vars:
            raise ExpressionTypeError("model.variables must be a non-empty list")

        var_types: dict[str, str] = {}
        for v in raw_vars:
            if not isinstance(v, dict) or "name" not in v or "type" not in v:
                raise ExpressionTypeError(f"Malformed variable declaration: {v!r}")
            vname, vtype = str(v["name"]), str(v["type"])
            if vtype not in SUPPORTED_VAR_TYPES:
                raise UnsupportedExpressionError(f"Unsupported variable type {vtype!r} for {vname!r}")
            if vname in var_types:
                raise ExpressionTypeError(f"Duplicate variable {vname!r}")
            var_types[vname] = vtype

        raw_defs = art_doc.get("definitions") or {}
        if not isinstance(raw_defs, dict):
            raise ExpressionTypeError("model.definitions must be an object")

        def_types: dict[str, str] = {}
        ordered_defs: dict[str, dict[str, Any]] = {}
        for dname, dast in raw_defs.items():
            if dname in var_types or dname in def_types:
                raise ExpressionTypeError(f"Duplicate definition/variable name {dname!r}")
            dtype = typecheck_ast(dast, var_types, def_types)
            def_types[dname] = dtype
            ordered_defs[dname] = dast

        preconditions: list[dict[str, Any]] = []
        for pre in (spec_doc.get("preconditions") or []) + list(request.scope.formal_assumptions):
            if typecheck_ast(pre, var_types, def_types) != "bool":
                raise ExpressionTypeError("Preconditions and formal_assumptions must have type 'bool'")
            preconditions.append(pre)

        raw_assertions = spec_doc.get("assertions")
        if not isinstance(raw_assertions, dict):
            raise ExpressionTypeError("spec.assertions must be an object mapping obligation IDs to assertions")

        checked_assertions: dict[str, dict[str, Any]] = {}
        per_ob_errors: dict[str, tuple[VerdictStatus, str]] = {}

        for ob in request.obligations:
            if ob.id not in raw_assertions:
                per_ob_errors[ob.id] = (
                    VerdictStatus.UNSUPPORTED,
                    f"Obligation {ob.id!r} cannot be mapped to any assertion in specification",
                )
                continue
            entry = raw_assertions[ob.id]
            if not isinstance(entry, dict) or "property" not in entry:
                per_ob_errors[ob.id] = (VerdictStatus.ERROR, f"Malformed assertion entry for {ob.id!r}")
                continue
            try:
                guard = entry.get("guard")
                if guard is not None and typecheck_ast(guard, var_types, def_types) != "bool":
                    raise ExpressionTypeError(f"Guard for {ob.id!r} must have type 'bool'")
                if typecheck_ast(entry["property"], var_types, def_types) != "bool":
                    raise ExpressionTypeError(f"Property for {ob.id!r} must have type 'bool'")
                checked_assertions[ob.id] = {"guard": guard, "property": entry["property"]}
            except UnsupportedExpressionError as exc:
                per_ob_errors[ob.id] = (VerdictStatus.UNSUPPORTED, str(exc))
            except ExpressionTypeError as exc:
                per_ob_errors[ob.id] = (VerdictStatus.ERROR, str(exc))

        return {
            "var_types": var_types,
            "def_types": def_types,
            "definitions": ordered_defs,
            "preconditions": preconditions,
            "assertions": checked_assertions,
            "per_ob_errors": per_ob_errors,
            "overflow_mode": overflow_mode,
            "simulate_solver_unknown": bool(art_doc.get("simulate_solver_unknown", False)),
        }

    def prepare(self, request: VerificationRequest) -> PreparedJob:
        artifact_hash = request.artifact.bundle_hash()
        spec_hash = request.specification.bundle_hash()

        try:
            compiled_meta = self._parse_and_typecheck(request)
        except UnsupportedExpressionError as exc:
            compiled_meta = {"fatal_status": VerdictStatus.UNSUPPORTED, "fatal_reason": str(exc)}
        except (ExpressionTypeError, AdapterRequestValidationError) as exc:
            compiled_meta = {"fatal_status": VerdictStatus.ERROR, "fatal_reason": str(exc)}

        worker_files: dict[str, bytes] = {
            "_kai_z3_runner.py": _RUNNER_SCRIPT_BYTES,
        }
        if "fatal_status" not in compiled_meta:
            job_payload = {
                "var_types": compiled_meta["var_types"],
                "def_types": compiled_meta["def_types"],
                "definitions": compiled_meta["definitions"],
                "preconditions": compiled_meta["preconditions"],
                "assertions": compiled_meta["assertions"],
                "requested_ids": [ob.id for ob in request.obligations if ob.id in compiled_meta["assertions"]],
                "overflow_mode": compiled_meta["overflow_mode"],
                "query_timeout_ms": max(100, request.options.timeout_ms - 250),
                "simulate_solver_unknown": compiled_meta["simulate_solver_unknown"],
            }
            worker_files["job.json"] = json.dumps(job_payload).encode("utf-8")

        return PreparedJob(
            artifact_hash=artifact_hash,
            spec_hash=spec_hash,
            worker_files=worker_files,
            worker_argv=[WORKER_PYTHON, "/work/in/_kai_z3_runner.py"],
            timeout_ms=request.options.timeout_ms,
            metadata=compiled_meta,
        )

    def verify(self, prepared: PreparedJob) -> RawVerificationOutcome:
        if "fatal_status" in prepared.metadata or not prepared.metadata.get("assertions"):
            return RawVerificationOutcome(worker_result=None, parsed_payload={"skipped_worker": True})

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
                adapter_error=f"Z3 worker exited with code {wr.exit_code}: {wr.stderr.strip()}",
            )
        try:
            payload = json.loads(wr.stdout)
        except json.JSONDecodeError as exc:
            return RawVerificationOutcome(
                worker_result=wr,
                adapter_error=f"Malformed JSON from Z3 worker: {exc}",
            )
        return RawVerificationOutcome(worker_result=wr, parsed_payload=payload)

    def normalize(
        self,
        request: VerificationRequest,
        prepared: PreparedJob,
        raw: RawVerificationOutcome,
    ) -> list[ObligationResult]:
        meta = prepared.metadata
        if "fatal_status" in meta:
            st: VerdictStatus = meta["fatal_status"]
            return [
                ObligationResult(
                    id=ob.id,
                    status=st,
                    assurance=AssuranceClass.DEDUCTIVE,
                    verified_artifact="z3_expression_model",
                    locator=ob.locator,
                    reason=meta["fatal_reason"],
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
                    verified_artifact="z3_expression_model",
                    locator=ob.locator,
                    reason=f"Z3 worker exceeded timeout_ms={request.options.timeout_ms}",
                )
                for ob in request.obligations
            ]

        per_ob_errors: dict[str, tuple[VerdictStatus, str]] = meta.get("per_ob_errors", {})
        if raw.adapter_error or (
            meta.get("assertions") and (wr is None or wr.exit_code != 0 or not isinstance(raw.parsed_payload, dict))
        ):
            err_msg = raw.adapter_error or "Z3 worker failed without valid payload"
            return [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.ERROR,
                    assurance=AssuranceClass.DEDUCTIVE,
                    verified_artifact="z3_expression_model",
                    locator=ob.locator,
                    reason=err_msg,
                )
                for ob in request.obligations
            ]

        solver_results: dict[str, Any] = (raw.parsed_payload or {}).get("results", {})
        overflow_mode: str = meta["overflow_mode"]
        scope_desc = f"z3_expression_model (types={meta['var_types']}, int32_overflow={overflow_mode})"

        results: list[ObligationResult] = []
        audit_records: dict[str, Any] = {}

        for ob in request.obligations:
            if ob.id in per_ob_errors:
                err_st, err_reason = per_ob_errors[ob.id]
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=err_st,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="z3_expression_model",
                        scope=scope_desc,
                        locator=ob.locator,
                        reason=err_reason,
                    )
                )
                continue

            s_entry = solver_results.get(ob.id)
            if not isinstance(s_entry, dict):
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.ERROR,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="z3_expression_model",
                        scope=scope_desc,
                        locator=ob.locator,
                        reason=f"Missing Z3 worker result for {ob.id!r}",
                    )
                )
                continue

            outcome = s_entry.get("solver_outcome")
            if outcome == "unsat":
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.PROVEN,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="z3_expression_model",
                        scope=scope_desc,
                        locator=ob.locator,
                        reason="UNSAT over feasible domain and reachable guard within declared expression model",
                    )
                )
            elif outcome == "sat":
                witness = s_entry.get("witness") or {}
                ob_ast = meta["assertions"][ob.id]
                audit = audit_witness_independently(
                    witness=witness,
                    var_types=meta["var_types"],
                    definitions=meta["definitions"],
                    def_types=meta["def_types"],
                    preconditions=meta["preconditions"],
                    guard=ob_ast.get("guard"),
                    prop=ob_ast["property"],
                    overflow_mode=overflow_mode,
                )
                audit_records[ob.id] = {
                    "valid_violation": audit.valid_violation,
                    "admissible_ok": audit.admissible_ok,
                    "guard_ok": audit.guard_ok,
                    "overflow_triggered": audit.overflow_triggered,
                    "property_violated": audit.property_violated,
                    "computed_definitions": audit.computed_definitions,
                    "detail": audit.detail,
                }
                if not audit.valid_violation:
                    results.append(
                        ObligationResult(
                            id=ob.id,
                            status=VerdictStatus.ERROR,
                            assurance=AssuranceClass.DEDUCTIVE,
                            verified_artifact="z3_expression_model",
                            scope=scope_desc,
                            locator=ob.locator,
                            witness_validated=False,
                            reason=f"Adapter witness validation error: {audit.detail}",
                        )
                    )
                else:
                    results.append(
                        ObligationResult(
                            id=ob.id,
                            status=VerdictStatus.VIOLATED,
                            assurance=AssuranceClass.DEDUCTIVE,
                            verified_artifact="z3_expression_model",
                            scope=scope_desc,
                            locator=ob.locator,
                            counterexamples=[
                                Counterexample(
                                    input=witness,
                                    expected=True,
                                    actual=("int32_overflow" if audit.overflow_triggered else False),
                                    trace=[f"{k}={v}" for k, v in audit.computed_definitions.items()],
                                )
                            ],
                            counterexample_coverage="representative",
                            witness_validated=True,
                            reason=audit.detail,
                        )
                    )
            elif outcome == "vacuous_domain":
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.INCONCLUSIVE,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="z3_expression_model",
                        scope=scope_desc,
                        locator=ob.locator,
                        reason="Vacuous domain: preconditions and formal_assumptions are unsatisfiable",
                    )
                )
            elif outcome == "unreachable_guard":
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.INCONCLUSIVE,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="z3_expression_model",
                        scope=scope_desc,
                        locator=ob.locator,
                        reason="Unreachable assertion guard under admissible domain",
                    )
                )
            else:
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.INCONCLUSIVE,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="z3_expression_model",
                        scope=scope_desc,
                        locator=ob.locator,
                        reason=f"Solver returned unknown/undecided: {s_entry.get('reason', outcome)}",
                    )
                )

        prepared.metadata["witness_audits"] = audit_records
        return results

    def collect_evidence(
        self,
        request: VerificationRequest,
        prepared: PreparedJob,
        raw: RawVerificationOutcome,
    ) -> EvidenceRecord:
        extra: dict[str, Any] = {
            "verified_artifact": "z3_expression_model",
            "modeled_numeric_domain": {
                "var_types": prepared.metadata.get("var_types"),
                "int32_overflow_mode": prepared.metadata.get("overflow_mode"),
            },
            "witness_validations": prepared.metadata.get("witness_audits", {}),
        }
        if isinstance(raw.parsed_payload, dict):
            extra["solver_payload"] = raw.parsed_payload
        return build_base_evidence(self, request, prepared, raw, extra=extra)
