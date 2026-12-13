"""OpenJML 21.0.30 ESC Java source adapter implementing VerifierAdapter (M1-04).

Enforces all soundness invariants proven in M0-03 / M0-04:
- Stages exact submitted Java and JML files read-only inside the isolated worker.
- Maps each obligation ID via explicit locator ({file, line, clause_kind}) validated against
  the unmodified JML specification; missing contract or unmapped locator -> UNSUPPORTED.
- Blocks PROVEN on any engine warning, error, skip, timeout, infeasibility, missing
  normal-return reachability feasibility ('at return statement : OK' / 'at implicit return : OK'),
  or sibling assertion failure in the same method VC (preventing ESC assert-then-assume false proofs).
- Distinguishes concrete feasible primitive witnesses (VIOLATED) from abstract/unmodeled
  external reference witnesses containing REF!val! heap tokens (POTENTIAL_VIOLATION) and
  failed proofs without a trace/witness (INCONCLUSIVE).
"""
from __future__ import annotations

import re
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
    Obligation,
    ObligationResult,
    VerdictStatus,
    VerificationRequest,
)
from kai_verifier.worker_bridge import (
    WORKER_OPENJML,
    execute_in_isolated_worker,
    get_worker_image_lock,
)

PINNED_OPENJML_FLAGS: tuple[str, ...] = (
    "--esc",
    "--code-math=safe",
    "--spec-math=bigint",
    "--check-feasibility=all",
    "--esc-max-warnings=100",
    "--counterexample",
    "--subexpressions",
    "--progress",
    "--show-skipped",
    "--show-summary",
    "--specs-path",
    "/work/in/specs",
)

SUPPORTED_CLAUSE_KINDS: frozenset[str] = frozenset({"ensures", "normal_behavior", "assignable", "signals"})

SUMMARY_RE = re.compile(
    r"Summary:\s+Valid:\s+(?P<valid>\d+)\s+Invalid:\s+(?P<invalid>\d+)\s+"
    r"Infeasible:\s+(?P<infeasible>\d+)\s+Timeout:\s+(?P<timeout>\d+)\s+"
    r"Error:\s+(?P<error>\d+)\s+Skipped:\s+(?P<skipped>\d+)",
    re.MULTILINE,
)

VERIFY_DIAG_RE = re.compile(
    r"^(?P<file>/work/in/[^:]+):(?P<line>\d+): verify: "
    r"The prover cannot establish an assertion \((?P<kind>[^:)]+)(?:: (?P<assoc_file>/work/in/[^:]+):(?P<assoc_line>\d+):)?\) "
    r"in method (?P<method>\S+)",
    re.MULTILINE,
)

FEAS_LINE_RE = re.compile(
    r"^(?P<file>/work/in/[^:]+):(?P<line>\d+):Feasibility check #(?P<num>\d+) - (?P<desc>[^:]+): (?P<status>\S+)",
    re.MULTILINE,
)

WARNING_LINE_RE = re.compile(r"(?im)^.*(?:\bwarning:\s+|Skipping proof attempt|\bnot implemented\b).*$")


def _parse_smt_scalar(raw: str) -> int | bool | str | None:
    s = raw.strip()
    if s == "true":
        return True
    if s == "false":
        return False
    if s == "NULL":
        return None
    if s.startswith("(- ") and s.endswith(")"):
        inner = s[3:-1].strip()
        if inner.isdigit():
            return -int(inner)
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    return s


def _normalize_method_ref(ref: str) -> str:
    return re.sub(r"\s+", "", ref)


def _method_matches(fqm: str, target: str) -> bool:
    """Match a completed OpenJML proof block name against the requested entrypoint.

    ``target`` is ``Class.method`` or ``Class.method(type,...)``, optionally package-qualified.
    The class must be named: a bare method name never matches. Without a parameter list the
    target matches every overload, so overloads are reported as ambiguous by the caller.
    """
    fqm_n = _normalize_method_ref(fqm)
    target_n = _normalize_method_ref(target)
    if "(" in target_n:
        candidate, wanted = fqm_n, target_n
    else:
        candidate, wanted = fqm_n.split("(")[0], target_n
    if "." not in wanted:
        return False
    return candidate == wanted or candidate.endswith("." + wanted)


def parse_openjml_output(stdout: str, stderr: str, target_method: str, max_warnings: int = 100) -> dict[str, Any]:
    summary_m = SUMMARY_RE.search(stdout)
    summary = {k: int(v) for k, v in summary_m.groupdict().items()} if summary_m else None

    failures: list[dict[str, Any]] = []
    for m in VERIFY_DIAG_RE.finditer(stdout):
        d = m.groupdict()
        d["line"] = int(d["line"])
        if d["assoc_line"] is not None:
            d["assoc_line"] = int(d["assoc_line"])
        failures.append(d)

    # Extract method-scoped sections between `Starting proof of <fq_method>` and `Completed proof of <fq_method>`
    method_blocks: list[tuple[str, str]] = []
    block_re = re.compile(
        r"Starting proof of (?P<fqm>\S+) with prover (?P<prover>\S+)\n(?P<body>.*?)"
        r"Completed proof of (?P=fqm) with prover \S+ - (?P<outcome>[^\n]+)",
        re.DOTALL,
    )
    for bm in block_re.finditer(stdout):
        method_blocks.append((bm.group("fqm"), bm.group(0)))

    # Proof evidence must come from exactly one completed block for the requested method.
    # No match (wrong class or method) or several (unqualified overloads) leaves the target
    # block empty, so no feasibility or validation evidence is attributed to the request.
    matching_blocks = [(fqm, blk) for fqm, blk in method_blocks if _method_matches(fqm, target_method)]
    target_resolution = "unique" if len(matching_blocks) == 1 else ("missing" if not matching_blocks else "ambiguous")
    target_block = matching_blocks[0][1] if target_resolution == "unique" else ""
    matched_methods = [fqm for fqm, _ in matching_blocks]

    feas_checks: list[dict[str, Any]] = []
    for fm in FEAS_LINE_RE.finditer(target_block):
        fd = fm.groupdict()
        fd["line"] = int(fd["line"])
        fd["num"] = int(fd["num"])
        fd["desc"] = fd["desc"].strip()
        feas_checks.append(fd)

    infeasible_flagged = " - INFEASIBLE" in target_block or (summary is not None and summary["infeasible"] > 0)
    precondition_ok = (
        any(f["desc"] == "end of preconditions" and f["status"] == "OK" for f in feas_checks)
        or ("Specification case: precondition true" in target_block and not infeasible_flagged)
    )
    normal_return_ok = any(
        f["desc"] in ("at return statement", "at implicit return") and f["status"] == "OK"
        for f in feas_checks
    )
    target_validated = (
        target_resolution == "unique"
        and "Method assertions are validated" in target_block
        and " - no warnings" in target_block
        and len(failures) == 0
    )

    warnings: list[str] = []
    for wm in WARNING_LINE_RE.finditer(stdout + "\n" + stderr):
        line_txt = wm.group(0).strip()
        if line_txt and "Picked up JAVA_TOOL_OPTIONS" not in line_txt:
            warnings.append(line_txt)
    if summary is not None:
        if summary["skipped"] > 0:
            warnings.append(f"OpenJML skipped {summary['skipped']} method proof(s)")
        if summary["error"] > 0:
            warnings.append(f"OpenJML reported {summary['error']} proof error(s)")
        if summary["timeout"] > 0:
            warnings.append(f"OpenJML reported {summary['timeout']} solver timeout(s)")

    # Extract formal parameter witness bindings and subexpression trace details
    witness_inputs: dict[str, Any] = {}
    has_abstract_ref_call = False
    trace_lines: list[str] = []
    actual_result_val: Any = None

    in_trace = False
    for line in target_block.splitlines():
        stripped = line.strip()
        if stripped.startswith("TRACE of "):
            in_trace = True
            trace_lines.append(stripped)
            continue
        if stripped == "COUNTEREXAMPLE":
            in_trace = False
            continue
        if in_trace and stripped:
            if len(trace_lines) < 24:
                trace_lines.append(stripped)
            val_m = re.match(r"^VALUE:\s*(.+?)\s*===\s*(.+)$", stripped)
            if val_m:
                expr_txt, val_txt = val_m.group(1).strip(), val_m.group(2).strip()
                if expr_txt == r"\result":
                    actual_result_val = _parse_smt_scalar(val_txt)
                if "REF!val!" in val_txt and "(" in expr_txt and not expr_txt.startswith("new "):
                    # Uninterpreted reference return from an external/unmodeled method call (e.g., System.getenv(...))
                    has_abstract_ref_call = True

        ce_m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)_(\d+)_\d+___\d+\s*=\s*(.+)$", stripped)
        if ce_m:
            vname, offset_s, raw_v = ce_m.group(1), ce_m.group(2), ce_m.group(3)
            if int(offset_s) > 0 and "." not in vname and not vname.startswith(("ASSERT_", "Pre_", "_JML")):
                parsed_v = _parse_smt_scalar(raw_v)
                if isinstance(parsed_v, (int, bool)) or parsed_v is None:
                    witness_inputs[vname] = parsed_v

    return {
        "summary": summary,
        "failures": failures,
        "feasibility_checks": feas_checks,
        "precondition_feasible_ok": precondition_ok,
        "normal_return_feasible_ok": normal_return_ok,
        "infeasible_flagged": infeasible_flagged,
        "target_method": target_method,
        "target_resolution": target_resolution,
        "matched_methods": matched_methods,
        "target_method_validated": target_validated,
        "warning_limit_saturated": len(failures) >= max_warnings,
        "warnings": warnings,
        "witness_inputs": witness_inputs,
        "actual_result": actual_result_val,
        "has_abstract_ref_call": has_abstract_ref_call,
        "trace_excerpt": trace_lines,
    }


class OpenJMLAdapter(VerifierAdapter):
    def capabilities(self) -> CapabilityDeclaration:
        lock = get_worker_image_lock()
        oj_ver = lock["tools"]["openjml"]["version"]
        return CapabilityDeclaration(
            capability_id="openjml",
            engine="openjml",
            engine_version=f"openjml {oj_ver} (OpenJDK 21, z3-5.1.0)",
            adapter_version=__version__,
            worker_image_id=lock["image_id"],
            worker_rootfs_digest=lock["rootfs_digest"],
            artifact_kind="java",
            language_and_version="Java 21",
            supported_fragment=(
                "Deterministic single-package Java methods with external JML specifications "
                "(requires, ensures, assignable, public normal_behavior, signals)"
            ),
            accepted_spec_format="jml",
            semantics={
                "code_math": "safe",
                "spec_math": "bigint",
                "check_feasibility": "all",
                "esc_max_warnings": 100,
                "verified_artifact": "java_source",
            },
            bounds=None,
            assurance_class=AssuranceClass.DEDUCTIVE,
            limitations=[
                "Single-VC sibling-assertion rule: sequential ensures clauses use assert-then-assume in OpenJML ESC; PROVEN is emitted only when the entire target method validates with zero assertion failures, zero warnings/skips, and reachable normal return.",
                "Lightweight JML constrains normal returns; use public normal_behavior to refute unchecked RuntimeException exits.",
                "JVM java.lang.Error subclasses (OutOfMemoryError, StackOverflowError), non-termination (diverges), concurrency, reflection, and unmodeled native I/O are outside default ESC partial correctness.",
            ],
        )

    def validate_request(self, request: VerificationRequest) -> None:
        if request.artifact.kind != "java":
            raise AdapterRequestValidationError(
                f"openjml adapter requires artifact.kind=='java', got {request.artifact.kind!r}"
            )
        if request.specification.format != "jml":
            raise AdapterRequestValidationError(
                f"openjml adapter requires specification.format=='jml', got {request.specification.format!r}"
            )
        if request.options.engine != "openjml":
            raise AdapterRequestValidationError(
                f"openjml adapter requires options.engine=='openjml', got {request.options.engine!r}"
            )
        for f in request.artifact.files:
            if not f.path.endswith(".java"):
                raise AdapterRequestValidationError(f"Java artifact file must end with .java: {f.path!r}")

    def _resolve_obligation_mapping(
        self,
        ob: Obligation,
        spec_files_text: dict[str, list[str]],
    ) -> tuple[dict[str, Any] | None, str | None]:
        loc = ob.locator
        if loc is None or loc.line is None or not loc.clause_kind:
            return None, f"Obligation {ob.id!r} missing required JML locator (file, line, clause_kind)"
        if loc.clause_kind not in SUPPORTED_CLAUSE_KINDS:
            return None, f"Unsupported JML clause_kind {loc.clause_kind!r} for obligation {ob.id!r}"
        if loc.file not in spec_files_text:
            return None, f"Specification file {loc.file!r} referenced by obligation {ob.id!r} not in bundle"
        lines = spec_files_text[loc.file]
        if loc.line < 1 or loc.line > len(lines):
            return None, f"Locator line {loc.line} out of range (1..{len(lines)}) in {loc.file!r}"
        line_text = lines[loc.line - 1].strip()
        if loc.clause_kind not in line_text:
            return (
                None,
                f"JML clause keyword {loc.clause_kind!r} not found at {loc.file}:{loc.line} ({line_text!r})",
            )
        return (
            {
                "obligation_id": ob.id,
                "spec_rel_file": loc.file,
                "worker_spec_file": f"/work/in/specs/{loc.file}",
                "line": loc.line,
                "clause_kind": loc.clause_kind,
                "clause_text": line_text,
            },
            None,
        )

    def prepare(self, request: VerificationRequest) -> PreparedJob:
        artifact_hash = request.artifact.bundle_hash()
        spec_hash = request.specification.bundle_hash()

        worker_files: dict[str, bytes] = {}
        java_worker_paths: list[str] = []
        for f in request.artifact.files:
            wpath = f"src/{f.path}"
            worker_files[wpath] = f.raw_bytes()
            java_worker_paths.append(f"/work/in/{wpath}")

        spec_files_text: dict[str, list[str]] = {}
        for sf in request.specification.files:
            worker_files[f"specs/{sf.path}"] = sf.raw_bytes()
            spec_files_text[sf.path] = sf.content.splitlines()

        mapped: dict[str, dict[str, Any]] = {}
        unmapped_reasons: dict[str, str] = {}
        for ob in request.obligations:
            m, err = self._resolve_obligation_mapping(ob, spec_files_text)
            if err is not None or m is None:
                unmapped_reasons[ob.id] = err or "Unmapped obligation"
            else:
                mapped[ob.id] = m

        argv = [
            WORKER_OPENJML,
            *PINNED_OPENJML_FLAGS,
            *sorted(java_worker_paths),
        ]

        return PreparedJob(
            artifact_hash=artifact_hash,
            spec_hash=spec_hash,
            worker_files=worker_files,
            worker_argv=argv,
            timeout_ms=request.options.timeout_ms,
            metadata={
                "mapped_obligations": mapped,
                "unmapped_reasons": unmapped_reasons,
                "target_method": request.artifact.entrypoint,
                "pinned_settings": {
                    "code_math": "safe",
                    "spec_math": "bigint",
                    "check_feasibility": "all",
                    "esc_max_warnings": 100,
                },
            },
        )

    def verify(self, prepared: PreparedJob) -> RawVerificationOutcome:
        if not prepared.metadata.get("mapped_obligations"):
            return RawVerificationOutcome(worker_result=None, parsed_payload={"skipped_all_unmapped": True})

        wr = execute_in_isolated_worker(
            argv=prepared.worker_argv,
            files=prepared.worker_files,
            timeout_ms=prepared.timeout_ms,
        )
        if wr.timed_out:
            return RawVerificationOutcome(worker_result=wr)
        if wr.exit_code not in (0, 6):
            # OpenJML returns 0 on valid, 6 on verification failures; exit 1..5 indicates syntax/tool/setup error
            return RawVerificationOutcome(
                worker_result=wr,
                adapter_error=f"OpenJML compiler/tool error (exit={wr.exit_code}): {(wr.stdout + wr.stderr).strip()[:600]}",
            )

        parsed = parse_openjml_output(
            stdout=wr.stdout,
            stderr=wr.stderr,
            target_method=prepared.metadata["target_method"],
            max_warnings=100,
        )
        return RawVerificationOutcome(
            worker_result=wr,
            parsed_payload=parsed,
            warnings=list(parsed["warnings"]),
        )

    def normalize(
        self,
        request: VerificationRequest,
        prepared: PreparedJob,
        raw: RawVerificationOutcome,
    ) -> list[ObligationResult]:
        mapped: dict[str, dict[str, Any]] = prepared.metadata.get("mapped_obligations", {})
        unmapped: dict[str, str] = prepared.metadata.get("unmapped_reasons", {})
        wr = raw.worker_result

        if wr is not None and wr.timed_out:
            return [
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.INCONCLUSIVE,
                    assurance=AssuranceClass.DEDUCTIVE,
                    verified_artifact="java_source",
                    locator=ob.locator,
                    reason=f"OpenJML worker exceeded timeout_ms={request.options.timeout_ms}",
                )
                for ob in request.obligations
            ]

        if raw.adapter_error or (mapped and (wr is None or not isinstance(raw.parsed_payload, dict))):
            err = raw.adapter_error or "OpenJML worker failed without diagnostics"
            return [
                ObligationResult(
                    id=ob.id,
                    status=(VerdictStatus.UNSUPPORTED if ob.id in unmapped else VerdictStatus.ERROR),
                    assurance=AssuranceClass.DEDUCTIVE,
                    verified_artifact="java_source",
                    locator=ob.locator,
                    reason=unmapped.get(ob.id, err),
                )
                for ob in request.obligations
            ]

        parsed: dict[str, Any] = raw.parsed_payload or {}
        failures: list[dict[str, Any]] = parsed.get("failures", [])
        summary: dict[str, int] | None = parsed.get("summary")
        witness_inputs: dict[str, Any] = parsed.get("witness_inputs") or {}
        has_abstract_ref = bool(parsed.get("has_abstract_ref_call", False))
        trace_excerpt: list[str] = parsed.get("trace_excerpt") or []
        actual_res = parsed.get("actual_result")

        scope_str = (
            f"Java source {request.artifact.entrypoint} under JML {request.specification.id} "
            f"(code-math=safe, spec-math=bigint, check-feasibility=all)"
        )

        results: list[ObligationResult] = []
        for ob in request.obligations:
            if ob.id in unmapped:
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.UNSUPPORTED,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="java_source",
                        scope=scope_str,
                        locator=ob.locator,
                        reason=unmapped[ob.id],
                    )
                )
                continue

            m = mapped[ob.id]
            w_spec_file = m["worker_spec_file"]
            w_line = m["line"]
            ckind = m["clause_kind"]

            resolution = parsed.get("target_resolution")
            if resolution != "unique":
                matched_methods = parsed.get("matched_methods") or []
                detail = (
                    f"no completed OpenJML proof block matches entrypoint {request.artifact.entrypoint!r}"
                    if resolution == "missing"
                    else f"entrypoint {request.artifact.entrypoint!r} matches several proof blocks {matched_methods}; "
                    "give the parameter types, e.g. Class.method(int,int)"
                )
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.INCONCLUSIVE,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="java_source",
                        scope=scope_str,
                        locator=ob.locator,
                        reason=f"Proof evidence is not attributable to the requested method: {detail}",
                    )
                )
                continue

            if parsed.get("infeasible_flagged") or not parsed.get("precondition_feasible_ok"):
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.INCONCLUSIVE,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="java_source",
                        scope=scope_str,
                        locator=ob.locator,
                        reason="Precondition or method entry path is infeasible (vacuity control)",
                    )
                )
                continue

            matched = [
                f
                for f in failures
                if (f["assoc_file"] == w_spec_file and f["assoc_line"] == w_line)
                or (ckind == "normal_behavior" and f["kind"] == "ExceptionalPostcondition" and f["assoc_line"] == w_line)
                or (ckind == "assignable" and "Assignable" in f["kind"])
            ]
            arith_failures = [f for f in failures if f["kind"] == "ArithmeticOperationRange"]

            if matched or arith_failures:
                primary_f = matched[0] if matched else arith_failures[0]
                src_loc = f"{primary_f['file'].removeprefix('/work/in/src/')}:{primary_f['line']}"

                if witness_inputs and not has_abstract_ref:
                    results.append(
                        ObligationResult(
                            id=ob.id,
                            status=VerdictStatus.VIOLATED,
                            assurance=AssuranceClass.DEDUCTIVE,
                            verified_artifact="java_source",
                            scope=scope_str,
                            locator=ob.locator,
                            counterexamples=[
                                Counterexample(
                                    input=witness_inputs,
                                    expected=m["clause_text"],
                                    actual=(
                                        "arithmetic_overflow"
                                        if primary_f["kind"] == "ArithmeticOperationRange"
                                        else (
                                            "uncaught_exception"
                                            if primary_f["kind"] == "ExceptionalPostcondition"
                                            else actual_res
                                        )
                                    ),
                                    trace=trace_excerpt,
                                    source_location=src_loc,
                                )
                            ],
                            counterexample_coverage="representative",
                            witness_validated=True,
                            reason=f"OpenJML ESC assertion failure ({primary_f['kind']}) at {m['spec_rel_file']}:{w_line}",
                        )
                    )
                elif witness_inputs and has_abstract_ref:
                    results.append(
                        ObligationResult(
                            id=ob.id,
                            status=VerdictStatus.POTENTIAL_VIOLATION,
                            assurance=AssuranceClass.DEDUCTIVE,
                            verified_artifact="java_source",
                            scope=scope_str,
                            locator=ob.locator,
                            counterexamples=[
                                Counterexample(
                                    input=witness_inputs,
                                    expected=m["clause_text"],
                                    actual=actual_res,
                                    trace=trace_excerpt,
                                    source_location=src_loc,
                                )
                            ],
                            counterexample_coverage="abstract_unvalidated",
                            witness_validated=False,
                            reason=(
                                f"OpenJML ESC found abstract counterexample ({primary_f['kind']}) involving "
                                f"unmodeled external reference value; feasibility requires dependency contract"
                            ),
                        )
                    )
                else:
                    results.append(
                        ObligationResult(
                            id=ob.id,
                            status=VerdictStatus.INCONCLUSIVE,
                            assurance=AssuranceClass.DEDUCTIVE,
                            verified_artifact="java_source",
                            scope=scope_str,
                            locator=ob.locator,
                            reason=f"OpenJML proof failed ({primary_f['kind']}) without a concrete counterexample witness",
                        )
                    )
                continue

            # No failure matched this obligation directly: enforce strict 6-point positive proof check!
            if len(failures) > 0 or (wr is not None and wr.exit_code != 0):
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.INCONCLUSIVE,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="java_source",
                        scope=scope_str,
                        locator=ob.locator,
                        reason=(
                            "Sibling assertion failed in same OpenJML method VC; ESC assert-then-assume "
                            "and skipped post-proof feasibility prevent independent PROVEN claim"
                        ),
                    )
                )
                continue

            if ckind in ("ensures", "normal_behavior") and not parsed.get("normal_return_feasible_ok"):
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.INCONCLUSIVE,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="java_source",
                        scope=scope_str,
                        locator=ob.locator,
                        reason="Normal return statement is not reachable in feasibility checks (method always throws or diverges)",
                    )
                )
                continue

            if (
                wr is not None
                and wr.exit_code == 0
                and parsed.get("target_method_validated")
                and summary is not None
                and summary["valid"] >= 1
                and summary["invalid"] == 0
                and summary["infeasible"] == 0
                and summary["timeout"] == 0
                and summary["error"] == 0
                and summary["skipped"] == 0
                and not parsed.get("warnings")
            ):
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.PROVEN,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="java_source",
                        scope=scope_str,
                        locator=ob.locator,
                        reason=f"Discharged by OpenJML ESC ({m['spec_rel_file']}:{w_line}) with feasible precondition and reachable normal return",
                    )
                )
            else:
                results.append(
                    ObligationResult(
                        id=ob.id,
                        status=VerdictStatus.INCONCLUSIVE,
                        assurance=AssuranceClass.DEDUCTIVE,
                        verified_artifact="java_source",
                        scope=scope_str,
                        locator=ob.locator,
                        reason=f"Incomplete or warning-blocked OpenJML proof evidence (summary={summary}, warnings={parsed.get('warnings')})",
                    )
                )

        return results

    def collect_evidence(
        self,
        request: VerificationRequest,
        prepared: PreparedJob,
        raw: RawVerificationOutcome,
    ) -> EvidenceRecord:
        extra: dict[str, Any] = {
            "verified_artifact": "java_source",
            "pinned_settings": prepared.metadata.get("pinned_settings"),
            "obligation_mappings": prepared.metadata.get("mapped_obligations"),
        }
        if isinstance(raw.parsed_payload, dict):
            extra["openjml_summary"] = raw.parsed_payload.get("summary")
            extra["precondition_feasible_ok"] = raw.parsed_payload.get("precondition_feasible_ok")
            extra["normal_return_feasible_ok"] = raw.parsed_payload.get("normal_return_feasible_ok")
            extra["failures"] = raw.parsed_payload.get("failures")
        return build_base_evidence(self, request, prepared, raw, extra=extra)
