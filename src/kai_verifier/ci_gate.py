"""Caller-configurable SDLC / CI release gate consumer for KAI-API-V1 (M4-01).

Enforces explicit caller assurance policies without conflating concrete instance checks
or bounded checks with universal deductive proofs, and fails closed on partial reports,
timeouts, transport errors, and contract-version mismatches.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

import httpx

from kai_verifier.cache import SUPPORTED_CONTRACT_VERSIONS
from kai_verifier.models import AssuranceClass, VerdictStatus, VerificationReport


class CIGateExitCode(IntEnum):
    PASS = 0
    VERIFICATION_OR_POLICY_FAILED = 1
    TRANSPORT_OR_PROTOCOL_ERROR = 2


@dataclass(frozen=True)
class CallerAssurancePolicy:
    name: str = "strict_deductive_universal"
    expected_contract_version: str = "1.0"
    accepted_statuses: frozenset[VerdictStatus] = field(
        default_factory=lambda: frozenset({VerdictStatus.PROVEN})
    )
    accepted_assurance_classes: frozenset[AssuranceClass] = field(
        default_factory=lambda: frozenset({AssuranceClass.DEDUCTIVE})
    )
    require_all_requested_properties_proven: bool = True
    require_test_manifest_proven: bool = False
    reject_on_warnings: bool = True

    @classmethod
    def strict_deductive(cls) -> "CallerAssurancePolicy":
        return cls()

    @classmethod
    def allow_concrete_instance_checks(cls) -> "CallerAssurancePolicy":
        """Explicit caller policy opting into CHECKED_INSTANCE / BOUNDED_VERIFIED while retaining labels."""
        return cls(
            name="explicit_concrete_and_deductive_gate",
            accepted_statuses=frozenset(
                {VerdictStatus.PROVEN, VerdictStatus.BOUNDED_VERIFIED, VerdictStatus.CHECKED_INSTANCE}
            ),
            accepted_assurance_classes=frozenset(
                {AssuranceClass.DEDUCTIVE, AssuranceClass.BOUNDED, AssuranceClass.INSTANCE_VALIDATION}
            ),
            require_all_requested_properties_proven=False,
        )


@dataclass(frozen=True)
class CIGateDecision:
    passed: bool
    exit_code: CIGateExitCode
    overall_status: str | None
    assurance_summary: dict[str, int]
    reasons: list[str]
    verification_id: str | None = None


def evaluate_report_against_policy(
    report: VerificationReport,
    policy: CallerAssurancePolicy,
) -> CIGateDecision:
    reasons: list[str] = []
    assurance_counts: dict[str, int] = {}
    for r in report.results:
        assurance_counts[r.assurance.value] = assurance_counts.get(r.assurance.value, 0) + 1

    if report.contract_version != policy.expected_contract_version:
        return CIGateDecision(
            passed=False,
            exit_code=CIGateExitCode.TRANSPORT_OR_PROTOCOL_ERROR,
            overall_status=report.overall_status.value,
            assurance_summary=assurance_counts,
            reasons=[
                f"Contract version mismatch: expected {policy.expected_contract_version!r}, got {report.contract_version!r}"
            ],
            verification_id=report.verification_id,
        )

    if not report.results or report.summary.requested == 0:
        reasons.append("Empty verification result set cannot satisfy CI gate")

    if report.evidence.timed_out:
        reasons.append("Verification worker timed out")

    if policy.reject_on_warnings and report.evidence.warnings:
        reasons.append(f"Engine warnings present: {report.evidence.warnings}")

    if policy.require_all_requested_properties_proven and not report.all_requested_properties_proven:
        reasons.append("Policy requires all_requested_properties_proven==True")

    if policy.require_test_manifest_proven and report.all_supplied_test_obligations_proven is not True:
        reasons.append("Policy requires complete, faithfully proven test manifest")

    for r in report.results:
        if r.status not in policy.accepted_statuses:
            reasons.append(
                f"Obligation {r.id!r} returned {r.status.value} (accepted: {[s.value for s in policy.accepted_statuses]}): {r.reason}"
            )
        if r.assurance not in policy.accepted_assurance_classes:
            reasons.append(
                f"Obligation {r.id!r} assurance {r.assurance.value!r} not permitted by policy {policy.name!r}"
            )

    passed = len(reasons) == 0
    return CIGateDecision(
        passed=passed,
        exit_code=(CIGateExitCode.PASS if passed else CIGateExitCode.VERIFICATION_OR_POLICY_FAILED),
        overall_status=report.overall_status.value,
        assurance_summary=assurance_counts,
        reasons=(["All obligations satisfied caller assurance policy"] if passed else reasons),
        verification_id=report.verification_id,
    )


def run_ci_gate_request(
    request_payload: dict[str, Any],
    policy: CallerAssurancePolicy,
    base_url: str = "http://127.0.0.1:8000",
    api_token: str | None = None,
    timeout_sec: float = 35.0,
    client: httpx.Client | Any | None = None,
) -> CIGateDecision:
    headers = {"Accept": "application/json"}
    if api_token:
        headers["Authorization"] = f"Bearer {api_token}"

    if request_payload.get("contract_version", "1.0") not in SUPPORTED_CONTRACT_VERSIONS:
        return CIGateDecision(
            passed=False,
            exit_code=CIGateExitCode.TRANSPORT_OR_PROTOCOL_ERROR,
            overall_status=None,
            assurance_summary={},
            reasons=[f"Unsupported request contract_version: {request_payload.get('contract_version')!r}"],
        )

    close_client = False
    http = client
    if http is None:
        http = httpx.Client(base_url=base_url, timeout=timeout_sec)
        close_client = True

    try:
        url = "/v1/verifications" if client is not None else f"{base_url.rstrip('/')}/v1/verifications"
        resp = http.post(url, json=request_payload, headers=headers)
    except httpx.TimeoutException as exc:
        return CIGateDecision(
            passed=False,
            exit_code=CIGateExitCode.TRANSPORT_OR_PROTOCOL_ERROR,
            overall_status=None,
            assurance_summary={},
            reasons=[f"HTTP client timeout calling KAI verification endpoint: {exc}"],
        )
    except Exception as exc:
        return CIGateDecision(
            passed=False,
            exit_code=CIGateExitCode.TRANSPORT_OR_PROTOCOL_ERROR,
            overall_status=None,
            assurance_summary={},
            reasons=[f"Transport failure calling KAI verification endpoint: {type(exc).__name__}: {exc}"],
        )
    finally:
        if close_client:
            http.close()

    if resp.status_code != 200:
        return CIGateDecision(
            passed=False,
            exit_code=CIGateExitCode.TRANSPORT_OR_PROTOCOL_ERROR,
            overall_status=None,
            assurance_summary={},
            reasons=[f"KAI endpoint returned HTTP {resp.status_code}: {resp.text[:400]}"],
        )

    try:
        report = VerificationReport.model_validate(resp.json())
    except Exception as exc:
        return CIGateDecision(
            passed=False,
            exit_code=CIGateExitCode.TRANSPORT_OR_PROTOCOL_ERROR,
            overall_status=None,
            assurance_summary={},
            reasons=[f"Invalid VerificationReport schema from server: {exc}"],
        )

    return evaluate_report_against_policy(report, policy)
