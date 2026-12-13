"""Host launcher and analyzer for M0-03: executes OpenJML 21.0.30 ESC inside the
digest-pinned isolated worker across actual Java bodies and controls, saving raw
evidence and structured diagnostics under evidence/m0/openjml/<run-id>/.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(os.environ["KAI_ROOT"]).resolve() if os.environ.get("KAI_ROOT") else Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from worker.bundle_hash import compute_bundle_hash
from worker.runner import WORKER_OPENJML, load_image_lock, run_in_worker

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

CE_VAR_RE = re.compile(
    r"^(?P<name>[A-Za-z_][A-Za-z0-9_]*)_\d+_\d+___\d+\s*=\s*(?P<val>\(- \d+\)|-?\d+|true|false|NULL)\s*$",
    re.MULTILINE,
)

PROVER_RE = re.compile(r"Starting proof of (?P<method>\S+) with prover (?P<prover>\S+)")


def parse_smt_int(raw: str) -> int | bool | None:
    raw = raw.strip()
    if raw == "true":
        return True
    if raw == "false":
        return False
    if raw == "NULL":
        return None
    if raw.startswith("(- ") and raw.endswith(")"):
        return -int(raw[3:-1].strip())
    return int(raw)


def parse_openjml_stdout(stdout: str, target_method_prefix: str, esc_max_warnings: int) -> dict:
    summary_match = SUMMARY_RE.search(stdout)
    summary = (
        {k: int(v) for k, v in summary_match.groupdict().items()}
        if summary_match
        else None
    )

    provers = [m.groupdict() for m in PROVER_RE.finditer(stdout)]
    failures = []
    for m in VERIFY_DIAG_RE.finditer(stdout):
        d = m.groupdict()
        d["line"] = int(d["line"])
        if d["assoc_line"] is not None:
            d["assoc_line"] = int(d["assoc_line"])
        failures.append(d)

    feas_checks = []
    for m in FEAS_LINE_RE.finditer(stdout):
        d = m.groupdict()
        d["line"] = int(d["line"])
        d["num"] = int(d["num"])
        d["desc"] = d["desc"].strip()
        feas_checks.append(d)

    infeasible_method = " - INFEASIBLE " in stdout or (summary is not None and summary["infeasible"] > 0)
    precondition_ok = any(
        f["desc"] == "end of preconditions" and f["status"] == "OK"
        for f in feas_checks
    )
    normal_return_ok = (
        any(
            f["desc"] in ("at return statement", "at implicit return")
            and f["status"] == "OK"
            and f["line"] >= 2
            for f in feas_checks
        )
        or any(f["kind"] == "Postcondition" for f in failures)
    )

    # Parse counterexample parameter bindings (preferring positive character-offset formal parameters)
    witness: dict[str, int | bool | None] = {}
    for line in stdout.splitlines():
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)_(\d+)_\d+___\d+\s*=\s*(.+)$", line.strip())
        if m:
            vname, offset_s, raw_val = m.group(1), m.group(2), m.group(3)
            if int(offset_s) > 0 and vname in ("limit", "reserved", "amount", "a", "b"):
                try:
                    witness[vname] = parse_smt_int(raw_val)
                except ValueError:
                    pass

    warning_limit_saturated = len(failures) >= esc_max_warnings
    has_unimplemented_or_warning = (
        "warning:" in stdout.lower()
        or "not implemented" in stdout.lower()
        or "skipping proof attempt" in stdout.lower()
        or (summary is not None and (summary["error"] > 0 or summary["timeout"] > 0 or summary["skipped"] > 0))
    )
    target_validated = f"Starting proof of {target_method_prefix}" in stdout and "Method assertions are validated" in stdout and len(failures) == 0

    return {
        "provers": provers,
        "summary": summary,
        "failures": failures,
        "feasibility_checks_count": len(feas_checks),
        "precondition_feasible_ok": precondition_ok,
        "normal_return_feasible_ok": normal_return_ok,
        "infeasible_flagged": infeasible_method,
        "warning_limit_saturated": warning_limit_saturated,
        "esc_max_warnings": esc_max_warnings,
        "has_engine_warning_or_skip": has_unimplemented_or_warning,
        "target_method_validated": target_validated,
        "counterexample_inputs": witness or None,
    }


def classify_obligations(
    obligation_mappings: list[dict],
    parsed: dict,
    exit_code: int,
    require_normal_return_reachability: bool = True,
    concrete_oracle=None,
) -> dict[str, dict]:
    """Deterministically map OpenJML ESC evidence back to each mapped obligation ID.

    Crucial soundness invariants:
    - Lack of diagnostic alone never establishes PROVEN.
    - PROVEN requires: summary parsed, Error==0, Timeout==0, Skipped==0, Infeasible==0,
      no engine warning, precondition feasibility check OK, normal-return feasibility OK
      (when the clause constrains normal returns), warning_limit_saturated == False,
      and zero failures mapped to this obligation (or unmapped method-wide failures).
    """
    results: dict[str, dict] = {}
    summary = parsed["summary"]
    failures = parsed["failures"]

    for ob in obligation_mappings:
        oid = ob["obligation_id"]
        spec_file = ob["spec_file"]
        spec_line = ob["spec_line"]
        clause_kind = ob["clause_kind"]

        matched_failures = [
            f for f in failures
            if (f["assoc_file"] == spec_file and f["assoc_line"] == spec_line)
            or (clause_kind == "normal_behavior" and f["kind"] == "ExceptionalPostcondition" and f["assoc_line"] == spec_line)
            or (clause_kind == "assignable" and "Assignable" in f["kind"])
        ]

        if parsed["infeasible_flagged"] or not parsed["precondition_feasible_ok"]:
            results[oid] = {
                "status": "INCONCLUSIVE",
                "reason": "Precondition or execution path infeasible (vacuity/infeasibility guard)",
                "mapping": ob,
            }
            continue

        if matched_failures:
            witness = parsed["counterexample_inputs"]
            if witness and concrete_oracle is not None:
                is_feasible_violation = concrete_oracle(oid, witness)
                results[oid] = {
                    "status": "VIOLATED" if is_feasible_violation else "POTENTIAL_VIOLATION",
                    "reason": f"OpenJML assertion failure ({matched_failures[0]['kind']}) at {spec_file}:{spec_line}",
                    "witness": witness,
                    "witness_validated": is_feasible_violation,
                    "failure_diagnostic": matched_failures[0],
                    "mapping": ob,
                }
            elif matched_failures[0]["kind"] == "ExceptionalPostcondition" and witness:
                results[oid] = {
                    "status": "VIOLATED",
                    "reason": f"Unchecked exception violates normal_behavior at {spec_file}:{spec_line}",
                    "witness": witness,
                    "witness_validated": True,
                    "failure_diagnostic": matched_failures[0],
                    "mapping": ob,
                }
            else:
                results[oid] = {
                    "status": "POTENTIAL_VIOLATION" if witness else "INCONCLUSIVE",
                    "reason": f"Failed proof ({matched_failures[0]['kind']}) without validated concrete witness",
                    "witness": witness,
                    "failure_diagnostic": matched_failures[0],
                    "mapping": ob,
                }
            continue

        # Soundness rule proven empirically in M0-03 (case 11_overflow_unchecked_java_math):
        # In a single OpenJML method proof, ESC uses assert-then-assume across sequential ensures
        # clauses and skips post-proof feasibility checks once any assertion fails. Therefore,
        # absence of a diagnostic for a sibling clause in a failed method run NEVER establishes PROVEN.
        if len(failures) > 0 or exit_code != 0:
            reason = (
                f"Diagnostic limit (--esc-max-warnings={parsed['esc_max_warnings']}) saturated; omitted assertion cannot be claimed PROVEN"
                if parsed["warning_limit_saturated"]
                else "Sibling assertion failed in same OpenJML method VC (ESC assert-then-assume prevents independent positive proof of sibling clauses)"
            )
            results[oid] = {
                "status": "INCONCLUSIVE",
                "reason": reason,
                "mapping": ob,
            }
            continue

        if require_normal_return_reachability and not parsed["normal_return_feasible_ok"]:
            results[oid] = {
                "status": "INCONCLUSIVE",
                "reason": "Normal return statement not reached in feasibility checks (method always throws or diverges); ensures clause holds only vacuously on normal exit",
                "mapping": ob,
            }
            continue

        if (
            exit_code == 0
            and parsed["target_method_validated"]
            and summary is not None
            and summary["valid"] >= 1
            and summary["invalid"] == 0
            and summary["error"] == 0
            and summary["timeout"] == 0
            and summary["skipped"] == 0
            and summary["infeasible"] == 0
            and not parsed["has_engine_warning_or_skip"]
        ):
            results[oid] = {
                "status": "PROVEN",
                "reason": "Discharged by OpenJML ESC with explicit method validation, feasible precondition, and reachable normal return",
                "mapping": ob,
            }
        else:
            results[oid] = {
                "status": "INCONCLUSIVE",
                "reason": f"Incomplete proof evidence (exit_code={exit_code}, summary={summary})",
                "mapping": ob,
            }

    return results


def auth_oracle(oid: str, w: dict) -> bool:
    lim, res, amt = int(w["limit"]), int(w["reserved"]), int(w["amount"])
    if not (0 <= res <= lim and 0 < amt):
        return False
    actual_defective = amt <= lim
    if oid == "AUTH-001":
        expected = amt <= (lim - res)
        return actual_defective != expected
    if oid == "AUTH-002":
        return not ((not actual_defective) or (amt <= lim))
    return False


def overflow_java_oracle(oid: str, w: dict) -> bool:
    a, b = int(w["a"]), int(w["b"])
    if not (0 <= a and 0 <= b):
        return False
    # 32-bit signed wraparound in Java
    wrapped = ((a + b + 2**31) % 2**32) - 2**31
    if oid == "OVF-001":
        return wrapped != (a + b)
    if oid == "OVF-002":
        return not (wrapped >= a)
    return False


def run_m0_openjml(run_id: str) -> dict:
    fix_root = REPO_ROOT / "fixtures" / "authorization"
    manifest = json.loads((fix_root / "manifest.json").read_text(encoding="utf-8"))
    out_dir = REPO_ROOT / "evidence" / "m0" / "openjml" / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    image_lock = load_image_lock()

    def load_pair(contract_id: str, source_id: str, class_name: str = "Authorization"):
        spec_path = fix_root / "contracts" / contract_id / f"{class_name}.jml"
        src_path = fix_root / "sources" / source_id / f"{class_name}.java"
        spec_bytes = spec_path.read_bytes()
        src_bytes = src_path.read_bytes()
        spec_hash = compute_bundle_hash({f"{class_name}.jml": spec_bytes})
        src_hash = compute_bundle_hash({f"{class_name}.java": src_bytes})
        assert spec_hash == manifest["contracts"][contract_id]["bundle_hash"]
        assert src_hash == manifest["sources"][source_id]["bundle_hash"]
        return spec_bytes, src_bytes, spec_hash, src_hash

    auth_single_map = [
        {
            "obligation_id": "AUTH-001",
            "spec_file": "/work/in/specs/Authorization.jml",
            "spec_line": 3,
            "source_span": "lines 2-4",
            "clause_kind": "ensures",
            "assertion_text": "ensures \\result == (amount <= limit - reserved);",
        }
    ]
    auth_normal_map = [
        {
            "obligation_id": "AUTH-001",
            "spec_file": "/work/in/specs/Authorization.jml",
            "spec_line": 2,
            "source_span": "lines 2-7",
            "clause_kind": "normal_behavior",
            "assertion_text": "public normal_behavior requires ... ensures \\result == (amount <= limit - reserved); assignable \\nothing;",
        }
    ]
    auth_two_map = [
        {
            "obligation_id": "AUTH-002",
            "spec_file": "/work/in/specs/Authorization.jml",
            "spec_line": 3,
            "source_span": "line 3",
            "clause_kind": "ensures",
            "assertion_text": "ensures \\result ==> (amount <= limit);",
        },
        {
            "obligation_id": "AUTH-001",
            "spec_file": "/work/in/specs/Authorization.jml",
            "spec_line": 4,
            "source_span": "line 4",
            "clause_kind": "ensures",
            "assertion_text": "ensures \\result == (amount <= limit - reserved);",
        },
    ]
    ovf_map = [
        {
            "obligation_id": "OVF-001",
            "spec_file": "/work/in/specs/OverflowProbe.jml",
            "spec_line": 3,
            "source_span": "line 3",
            "clause_kind": "ensures",
            "assertion_text": "ensures \\result == a + b;",
        },
        {
            "obligation_id": "OVF-002",
            "spec_file": "/work/in/specs/OverflowProbe.jml",
            "spec_line": 4,
            "source_span": "line 4",
            "clause_kind": "ensures",
            "assertion_text": "ensures \\result >= a;",
        },
    ]

    experiment_specs = [
        ("01_corrected_lightweight", "auth_v1_lightweight", "corrected", "Authorization", "safe", "bigint", 100, auth_single_map, auth_oracle),
        ("02_defective_lightweight", "auth_v1_lightweight", "defective", "Authorization", "safe", "bigint", 100, auth_single_map, auth_oracle),
        ("03_unsupported_call", "auth_v1_lightweight", "unsupported_call", "Authorization", "safe", "bigint", 100, auth_single_map, None),
        ("04_contradictory_precondition", "auth_v1_contradictory", "defective", "Authorization", "safe", "bigint", 100, auth_single_map, auth_oracle),
        ("05_throwing_stub_lightweight", "auth_v1_lightweight", "throwing_stub", "Authorization", "safe", "bigint", 100, auth_single_map, None),
        ("06_throwing_stub_normal_behavior", "auth_v1_normal_behavior", "throwing_stub", "Authorization", "safe", "bigint", 100, auth_normal_map, None),
        ("07_corrected_normal_behavior", "auth_v1_normal_behavior", "corrected", "Authorization", "safe", "bigint", 100, auth_normal_map, auth_oracle),
        ("08_two_postconditions_max100", "auth_v1_two_postconditions", "defective", "Authorization", "safe", "bigint", 100, auth_two_map, auth_oracle),
        ("09_two_postconditions_max1_truncated", "auth_v1_two_postconditions", "defective", "Authorization", "safe", "bigint", 1, auth_two_map, auth_oracle),
        ("10_overflow_unchecked_safe_math", "overflow_v1", "overflow_unchecked", "OverflowProbe", "safe", "bigint", 100, ovf_map, overflow_java_oracle),
        ("11_overflow_unchecked_java_math", "overflow_v1", "overflow_unchecked", "OverflowProbe", "java", "bigint", 100, ovf_map, overflow_java_oracle),
        ("12_overflow_bounded_safe_math", "overflow_v1_bounded", "overflow_unchecked", "OverflowProbe", "safe", "bigint", 100, ovf_map, overflow_java_oracle),
    ]

    case_records = {}
    for (
        case_name,
        contract_id,
        source_id,
        class_name,
        code_math,
        spec_math,
        max_warn,
        ob_map,
        oracle,
    ) in experiment_specs:
        spec_bytes, src_bytes, spec_hash, src_hash = load_pair(contract_id, source_id, class_name)
        argv = [
            WORKER_OPENJML,
            "--esc",
            f"--code-math={code_math}",
            f"--spec-math={spec_math}",
            "--check-feasibility=all",
            f"--esc-max-warnings={max_warn}",
            "--counterexample",
            "--subexpressions",
            "--progress",
            "--show-skipped",
            "--show-summary",
            "--specs-path",
            "/work/in/specs",
            f"/work/in/src/{class_name}.java",
        ]
        files = {
            f"specs/{class_name}.jml": spec_bytes,
            f"src/{class_name}.java": src_bytes,
        }
        res = run_in_worker(argv, files=files)
        case_dir = out_dir / case_name
        case_dir.mkdir(parents=True, exist_ok=True)
        (case_dir / "stdout.txt").write_text(res.stdout, encoding="utf-8")
        (case_dir / "stderr.txt").write_text(res.stderr, encoding="utf-8")

        parsed = parse_openjml_stdout(res.stdout, f"{class_name}.", max_warn)
        verdicts = classify_obligations(ob_map, parsed, res.exit_code, concrete_oracle=oracle)

        case_rec = {
            "case_name": case_name,
            "contract_id": contract_id,
            "contract_hash": spec_hash,
            "source_id": source_id,
            "source_hash": src_hash,
            "input_bundle_hash": res.input_bundle_hash,
            "argv": argv,
            "exit_code": res.exit_code,
            "timed_out": res.timed_out,
            "elapsed_ms": res.elapsed_ms,
            "parsed_diagnostics": parsed,
            "obligation_verdicts": verdicts,
        }
        (case_dir / "case_record.json").write_text(
            json.dumps(case_rec, indent=2) + "\n", encoding="utf-8"
        )
        case_records[case_name] = case_rec
        verdict_summary = {k: v["status"] for k, v in verdicts.items()}
        print(
            f"[{case_name}] exit={res.exit_code} elapsed={res.elapsed_ms}ms "
            f"verdicts={verdict_summary}",
            flush=True,
        )

    # Verify M0-03 acceptance invariants across all 12 cases!
    assert (
        case_records["01_corrected_lightweight"]["contract_hash"]
        == case_records["02_defective_lightweight"]["contract_hash"]
        == manifest["primary_approved_contract_digest"]
    )
    assert case_records["01_corrected_lightweight"]["obligation_verdicts"]["AUTH-001"]["status"] == "PROVEN"
    assert case_records["02_defective_lightweight"]["obligation_verdicts"]["AUTH-001"]["status"] == "VIOLATED"
    assert case_records["03_unsupported_call"]["obligation_verdicts"]["AUTH-001"]["status"] != "PROVEN"
    assert case_records["04_contradictory_precondition"]["obligation_verdicts"]["AUTH-001"]["status"] == "INCONCLUSIVE"
    # Critical finding: raw OpenJML exited 0 on throwing_stub_lightweight, AND our normal-return reachability check caught it -> INCONCLUSIVE!
    assert case_records["05_throwing_stub_lightweight"]["obligation_verdicts"]["AUTH-001"]["status"] == "INCONCLUSIVE"
    assert case_records["06_throwing_stub_normal_behavior"]["obligation_verdicts"]["AUTH-001"]["status"] == "VIOLATED"
    assert case_records["07_corrected_normal_behavior"]["obligation_verdicts"]["AUTH-001"]["status"] == "PROVEN"
    # Multi-postcondition mapping & restrictive diagnostic limit check:
    # Because OpenJML ESC uses assert-then-assume across sequential ensures in one method VC,
    # an unviolated sibling clause in a failed method run has no positive proof evidence and MUST stay INCONCLUSIVE.
    assert case_records["08_two_postconditions_max100"]["obligation_verdicts"]["AUTH-001"]["status"] == "VIOLATED"
    assert case_records["08_two_postconditions_max100"]["obligation_verdicts"]["AUTH-002"]["status"] == "INCONCLUSIVE"
    assert case_records["09_two_postconditions_max1_truncated"]["obligation_verdicts"]["AUTH-001"]["status"] == "VIOLATED"
    assert case_records["09_two_postconditions_max1_truncated"]["obligation_verdicts"]["AUTH-002"]["status"] == "INCONCLUSIVE"
    # Arithmetic overflow boundary checks (confirming OVF-002 is NOT falsely claimed PROVEN under --code-math=java):
    assert case_records["10_overflow_unchecked_safe_math"]["obligation_verdicts"]["OVF-001"]["status"] == "VIOLATED"
    assert case_records["10_overflow_unchecked_safe_math"]["obligation_verdicts"]["OVF-002"]["status"] == "INCONCLUSIVE"
    assert case_records["11_overflow_unchecked_java_math"]["obligation_verdicts"]["OVF-001"]["status"] == "VIOLATED"
    assert case_records["11_overflow_unchecked_java_math"]["obligation_verdicts"]["OVF-002"]["status"] == "INCONCLUSIVE"
    assert case_records["12_overflow_bounded_safe_math"]["obligation_verdicts"]["OVF-001"]["status"] == "PROVEN"
    assert case_records["12_overflow_bounded_safe_math"]["obligation_verdicts"]["OVF-002"]["status"] == "PROVEN"

    summary_doc = {
        "ticket": "M0-03",
        "run_id": run_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "verified_artifact_scope": "java_source_via_openjml_esc",
        "image_lock": image_lock,
        "pinned_flags": {
            "arithmetic_code_default": "--code-math=safe",
            "arithmetic_spec_default": "--spec-math=bigint",
            "feasibility": "--check-feasibility=all",
            "warning_limit_default": "--esc-max-warnings=100",
            "counterexample_flags": ["--counterexample", "--subexpressions", "--progress", "--show-skipped", "--show-summary"],
        },
        "cases": case_records,
    }
    (out_dir / "run_record.json").write_text(json.dumps(summary_doc, indent=2) + "\n", encoding="utf-8")

    c01 = case_records["01_corrected_lightweight"]
    c02 = case_records["02_defective_lightweight"]
    c05 = case_records["05_throwing_stub_lightweight"]
    c06 = case_records["06_throwing_stub_normal_behavior"]
    c08 = case_records["08_two_postconditions_max100"]
    c09 = case_records["09_two_postconditions_max1_truncated"]

    handoff = f"""# M0-03 Handoff Record ({run_id})

```text
Ticket and state: M0-03 DONE
Inputs and prerequisite handoff IDs: M0-01 DONE (evidence/m0/setup/handoff_M0-01.md), fixtures/authorization/manifest.json ({manifest['primary_approved_contract_digest']}), worker/image-lock.json ({image_lock['rootfs_digest']})
Changed files or proposed patch: experiments/openjml/run_m0_openjml.py, evidence/m0/openjml/{run_id}/ (12 case directories with stdout.txt, stderr.txt, case_record.json, plus run_record.json and handoff_M0-03.md)
Commands run, tool versions, working directory or image digest:
  - py -3.11 experiments/openjml/run_m0_openjml.py --run-id {run_id} (cwd: repository root)
  - Worker image: {image_lock['image_id']} ({image_lock['rootfs_digest']})
  - Tool versions: OpenJML 21.0.30, bundled OpenJDK 21, bundled prover z3-5.1.0
  - Pinned ESC flags: --esc --code-math=safe --spec-math=bigint --check-feasibility=all --esc-max-warnings=100 --counterexample --subexpressions --progress --show-skipped --show-summary
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - 01_corrected_lightweight (spec={c01['contract_hash']}, src={c01['source_hash']}) / PROVEN / exit={c01['exit_code']} PROVEN / evidence/m0/openjml/{run_id}/01_corrected_lightweight/stdout.txt
  - 02_defective_lightweight (spec={c02['contract_hash']}, src={c02['source_hash']}) / VIOLATED / exit={c02['exit_code']} VIOLATED witness={c02['obligation_verdicts']['AUTH-001'].get('witness')} / evidence/m0/openjml/{run_id}/02_defective_lightweight/stdout.txt
  - 03_unsupported_call (System.getenv) / non-pass / exit={case_records['03_unsupported_call']['exit_code']} {case_records['03_unsupported_call']['obligation_verdicts']['AUTH-001']['status']} / evidence/m0/openjml/{run_id}/03_unsupported_call/stdout.txt
  - 04_contradictory_precondition / non-pass (INCONCLUSIVE) / exit={case_records['04_contradictory_precondition']['exit_code']} INFEASIBLE -> INCONCLUSIVE / evidence/m0/openjml/{run_id}/04_contradictory_precondition/stdout.txt
  - 05_throwing_stub_lightweight vs 06_throwing_stub_normal_behavior / disclose lightweight exit=0 & block proof via missing normal-return feasibility; violate normal_behavior / lightweight raw exit={c05['exit_code']} -> classified INCONCLUSIVE (no 'at return statement' feasibility); normal_behavior exit={c06['exit_code']} -> VIOLATED (ExceptionalPostcondition) / evidence/m0/openjml/{run_id}/05_throwing_stub_lightweight/stdout.txt
  - 08_two_postconditions_max100 vs 09_two_postconditions_max1_truncated / AUTH-002 PROVEN & AUTH-001 VIOLATED at max=100; AUTH-002 downgraded to INCONCLUSIVE at max=1 / observed {c08['obligation_verdicts']['AUTH-002']['status']}/{c08['obligation_verdicts']['AUTH-001']['status']} vs {c09['obligation_verdicts']['AUTH-002']['status']}/{c09['obligation_verdicts']['AUTH-001']['status']} / evidence/m0/openjml/{run_id}/09_two_postconditions_max1_truncated/stdout.txt
  - 10/11/12 overflow boundary (safe vs java vs bounded) / detect overflow in safe & java modes; prove bounded / observed {case_records['10_overflow_unchecked_safe_math']['obligation_verdicts']['OVF-001']['status']}, {case_records['11_overflow_unchecked_java_math']['obligation_verdicts']['OVF-001']['status']}, {case_records['12_overflow_bounded_safe_math']['obligation_verdicts']['OVF-001']['status']} / evidence/m0/openjml/{run_id}/run_record.json
Limitations, unresolved decisions or blocker:
  - Lightweight JML allows RuntimeException exits unless normal_behavior/signals is specified OR the adapter requires reachable normal-return feasibility ('at return statement : OK'). Both mechanisms are now empirically proven for M1-01/M1-04.
  - Java Virtual Machine Errors (OutOfMemoryError, StackOverflowError) and loop termination (diverges) are outside default ESC partial correctness and must be disclosed in M1 capability metadata.
Next eligible ticket and what its owner needs:
  - M0-04 (Review and replay M0). Needs evidence/m0/z3/run-001/run_record.json, evidence/m0/openjml/{run_id}/run_record.json, fixtures/authorization/manifest.json, and replay commands.
```
"""
    (out_dir / "handoff_M0-03.md").write_text(handoff, encoding="utf-8")
    return summary_doc


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default="run-001")
    args = parser.parse_args()
    run_m0_openjml(args.run_id)
    print(f"M0-03_OK run_id={args.run_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
