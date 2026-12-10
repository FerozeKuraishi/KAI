"""Conservative verdict normalization, precedence lattice, and release gate computation (M1-02)."""
from __future__ import annotations

import uuid

from kai_verifier.config import DEFAULT_CONFIG
from kai_verifier.models import (
    AssuranceClass,
    EvidenceRecord,
    ObligationResult,
    VerdictStatus,
    VerificationReport,
    VerificationRequest,
    VerificationSummary,
)
from kai_verifier.redact import redact_text

# Deterministic reporting precedence approved in M1-01:
# VIOLATED > ERROR > POTENTIAL_VIOLATION > UNSUPPORTED > INCONCLUSIVE > CHECKED_INSTANCE > BOUNDED_VERIFIED > PROVEN
STATUS_PRECEDENCE: tuple[VerdictStatus, ...] = (
    VerdictStatus.VIOLATED,
    VerdictStatus.ERROR,
    VerdictStatus.POTENTIAL_VIOLATION,
    VerdictStatus.UNSUPPORTED,
    VerdictStatus.INCONCLUSIVE,
    VerdictStatus.CHECKED_INSTANCE,
    VerdictStatus.BOUNDED_VERIFIED,
    VerdictStatus.PROVEN,
)

_PRIORITY_RANK: dict[VerdictStatus, int] = {st: idx for idx, st in enumerate(STATUS_PRECEDENCE)}


def select_overall_status(statuses: list[VerdictStatus]) -> VerdictStatus:
    if not statuses:
        return VerdictStatus.ERROR
    return min(statuses, key=lambda s: _PRIORITY_RANK[s])


def aggregate_report(
    request: VerificationRequest,
    raw_results: list[ObligationResult],
    evidence: EvidenceRecord,
    limitations: list[str],
    verification_id: str | None = None,
) -> VerificationReport:
    vid = verification_id or f"kai-{uuid.uuid4().hex[:12]}"

    # Sanitize evidence log excerpts and warnings
    sanitized_warnings = [redact_text(w, 1024) for w in evidence.warnings]
    sanitized_evidence = evidence.model_copy(
        update={
            "warnings": sanitized_warnings,
            "stdout_excerpt": redact_text(evidence.stdout_excerpt, DEFAULT_CONFIG.max_log_excerpt_chars),
            "stderr_excerpt": redact_text(evidence.stderr_excerpt, DEFAULT_CONFIG.max_log_excerpt_chars),
        }
    )

    # Defensive empty-result guard required by M1-01
    if not raw_results:
        fallback_results = [
            ObligationResult(
                id=ob.id,
                status=VerdictStatus.ERROR,
                assurance=AssuranceClass.DEDUCTIVE,
                verified_artifact=request.artifact.kind,
                locator=ob.locator,
                reason="Adapter returned an internally empty result set",
            )
            for ob in request.obligations
        ]
        summary = VerificationSummary(requested=len(fallback_results), error=len(fallback_results))
        return VerificationReport(
            verification_id=vid,
            contract_version=request.contract_version,
            overall_status=VerdictStatus.ERROR,
            summary=summary,
            results=fallback_results,
            all_requested_properties_proven=False,
            all_supplied_test_obligations_proven=(False if request.scope.test_manifest is not None else None),
            ordinary_test_suite_executed=False,
            evidence=sanitized_evidence,
            limitations=list(limitations),
        )

    # Map results to requested obligation IDs in exact request order; missing IDs become ERROR
    by_id: dict[str, ObligationResult] = {r.id: r for r in raw_results}
    normalized_results: list[ObligationResult] = []
    block_proof_reasons: list[str] = []
    if sanitized_warnings:
        block_proof_reasons.append("Engine warning(s) emitted during run")
    if request.scope.requires_unformalized_assumptions:
        block_proof_reasons.append("Scope requires unformalized descriptive assumptions")
    if request.scope.unverified_dependencies:
        block_proof_reasons.append(
            f"Scope declares unverified dependencies: {', '.join(request.scope.unverified_dependencies)}"
        )
    if sanitized_evidence.timed_out:
        block_proof_reasons.append("Worker execution timed out")

    for ob in request.obligations:
        res = by_id.get(ob.id)
        if res is None:
            normalized_results.append(
                ObligationResult(
                    id=ob.id,
                    status=VerdictStatus.ERROR,
                    assurance=AssuranceClass.DEDUCTIVE,
                    verified_artifact=request.artifact.kind,
                    locator=ob.locator,
                    reason=f"Adapter omitted obligation result for {ob.id!r}",
                )
            )
            continue

        updated_reason = redact_text(res.reason, 2048)
        updated_status = res.status

        # Enforceassurance-class / status consistency:
        # Universal PROVEN requires DEDUCTIVE assurance and no proof-blocking conditions.
        if updated_status == VerdictStatus.PROVEN:
            if res.assurance != AssuranceClass.DEDUCTIVE:
                updated_status = VerdictStatus.INCONCLUSIVE
                updated_reason = (
                    f"Non-deductive assurance ({res.assurance.value}) cannot claim universal PROVEN; {updated_reason}"
                )
            elif block_proof_reasons:
                updated_status = VerdictStatus.INCONCLUSIVE
                updated_reason = f"Nominal proof blocked ({'; '.join(block_proof_reasons)}); {updated_reason}"

        # VIOLATED requires at least one counterexample and must not have witness_validated is False
        if updated_status == VerdictStatus.VIOLATED:
            if res.witness_validated is False:
                updated_status = VerdictStatus.ERROR
                updated_reason = f"Witness validation disagreed with solver claim; {updated_reason}"
            elif not res.counterexamples:
                updated_status = VerdictStatus.INCONCLUSIVE
                updated_reason = f"Violation lacked concrete witness; downgraded to INCONCLUSIVE ({updated_reason})"

        normalized_results.append(
            res.model_copy(update={"status": updated_status, "reason": updated_reason})
        )

    counts = {
        VerdictStatus.PROVEN: 0,
        VerdictStatus.VIOLATED: 0,
        VerdictStatus.POTENTIAL_VIOLATION: 0,
        VerdictStatus.BOUNDED_VERIFIED: 0,
        VerdictStatus.CHECKED_INSTANCE: 0,
        VerdictStatus.INCONCLUSIVE: 0,
        VerdictStatus.UNSUPPORTED: 0,
        VerdictStatus.ERROR: 0,
    }
    for r in normalized_results:
        counts[r.status] += 1

    summary = VerificationSummary(
        requested=len(normalized_results),
        proven=counts[VerdictStatus.PROVEN],
        violated=counts[VerdictStatus.VIOLATED],
        potential_violation=counts[VerdictStatus.POTENTIAL_VIOLATION],
        bounded_verified=counts[VerdictStatus.BOUNDED_VERIFIED],
        checked_instance=counts[VerdictStatus.CHECKED_INSTANCE],
        inconclusive=counts[VerdictStatus.INCONCLUSIVE],
        unsupported=counts[VerdictStatus.UNSUPPORTED],
        error=counts[VerdictStatus.ERROR],
    )

    overall = select_overall_status([r.status for r in normalized_results])

    all_proven = (
        len(normalized_results) > 0
        and all(
            r.status == VerdictStatus.PROVEN and r.assurance == AssuranceClass.DEDUCTIVE
            for r in normalized_results
        )
        and not block_proof_reasons
    )

    manifest = request.scope.test_manifest
    if manifest is None:
        all_tests_proven: bool | None = None
    else:
        final_by_id = {r.id: r for r in normalized_results}
        all_tests_proven = (
            manifest.complete_and_faithful
            and len(manifest.obligation_ids) > 0
            and all(
                mid in final_by_id
                and final_by_id[mid].status == VerdictStatus.PROVEN
                and final_by_id[mid].assurance == AssuranceClass.DEDUCTIVE
                for mid in manifest.obligation_ids
            )
            and not block_proof_reasons
        )

    return VerificationReport(
        verification_id=vid,
        contract_version=request.contract_version,
        overall_status=overall,
        summary=summary,
        results=normalized_results,
        all_requested_properties_proven=all_proven,
        all_supplied_test_obligations_proven=all_tests_proven,
        ordinary_test_suite_executed=False,
        evidence=sanitized_evidence,
        limitations=list(limitations),
    )
