"""Self-contained OPA v1.0.0 check + eval runner executed INSIDE capability-scoped
isolated worker rootfs-m2-v1 (M2-04).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from typing import Any

OPA_BIN = "/opt/opa/opa"
BUILTIN_CALL_RE = re.compile(r"\b([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*)\s*\(")
REGO_KEYWORDS = {"if", "in", "not", "some", "every", "with", "as", "import", "package", "default", "else"}


def detect_builtins(rego_source: str) -> list[str]:
    found: set[str] = set()
    for m in BUILTIN_CALL_RE.finditer(rego_source):
        name = m.group(1)
        if name not in REGO_KEYWORDS:
            found.add(name)
    return sorted(found)


def run_opa_eval(policy_path: str, data_path: str, input_path: str, decision_path: str) -> tuple[bool, bool, Any, str]:
    """Return (ok, is_defined, value, raw_err)."""
    proc = subprocess.run(
        [
            OPA_BIN,
            "eval",
            "--format=json",
            "--data",
            policy_path,
            "--data",
            data_path,
            "--input",
            input_path,
            decision_path,
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return False, False, None, (proc.stderr or proc.stdout).strip()
    doc = json.loads(proc.stdout)
    results = doc.get("result")
    if not results:
        return True, False, None, ""
    exprs = results[0].get("expressions") or []
    if not exprs:
        return True, False, None, ""
    return True, True, exprs[0].get("value"), ""


def main() -> int:
    with open("/work/in/job.json", "r", encoding="utf-8") as f:
        job = json.load(f)

    spec = job["spec"]
    decision_path = str(spec["decision_path"])
    undefined_mode = spec.get("undefined_interpretation")  # None (default non-pass) or {"treat_undefined_as": <val>}
    has_approved_policy = bool(job.get("has_approved_policy", False))

    ver_proc = subprocess.run([OPA_BIN, "version"], capture_output=True, text=True)
    opa_version = ver_proc.stdout.splitlines()[0].strip() if ver_proc.returncode == 0 and ver_proc.stdout else "unknown"

    # 1. Run `opa check` on candidate policy (and approved policy if provided)
    chk_targets = ["/work/in/candidate.rego"]
    if has_approved_policy:
        chk_targets.append("/work/in/approved.rego")

    for target in chk_targets:
        chk = subprocess.run([OPA_BIN, "check", target], capture_output=True, text=True)
        if chk.returncode != 0:
            print(
                json.dumps(
                    {
                        "status": "ERROR",
                        "reason": f"OPA syntax/type check failed on {target}: {(chk.stderr or chk.stdout).strip()}",
                        "opa_version": opa_version,
                    }
                )
            )
            return 0

    with open("/work/in/candidate.rego", "r", encoding="utf-8") as pf:
        cand_src = pf.read()
    builtins_used = detect_builtins(cand_src)

    # 2. Evaluate approved decision (either from approved.rego or explicit spec.approved_decision)
    if has_approved_policy:
        ok_a, def_a, approved_val, err_a = run_opa_eval(
            "/work/in/approved.rego", "/work/in/data.json", "/work/in/input.json", decision_path
        )
        if not ok_a:
            print(json.dumps({"status": "ERROR", "reason": f"OPA eval failed on approved policy: {err_a}", "opa_version": opa_version}))
            return 0
        if not def_a:
            if isinstance(undefined_mode, dict) and "treat_undefined_as" in undefined_mode:
                approved_val = undefined_mode["treat_undefined_as"]
            else:
                print(
                    json.dumps(
                        {
                            "status": "INCONCLUSIVE",
                            "reason": f"Approved policy decision at {decision_path!r} is undefined without explicit undefined_interpretation",
                            "opa_version": opa_version,
                            "builtins": builtins_used,
                        }
                    )
                )
                return 0
    else:
        if "approved_decision" not in spec:
            print(json.dumps({"status": "ERROR", "reason": "Spec must supply either approved.rego or approved_decision", "opa_version": opa_version}))
            return 0
        approved_val = spec["approved_decision"]

    # 3. Evaluate candidate policy on explicit concrete input
    ok_c, def_c, cand_val, err_c = run_opa_eval(
        "/work/in/candidate.rego", "/work/in/data.json", "/work/in/input.json", decision_path
    )
    if not ok_c:
        print(json.dumps({"status": "ERROR", "reason": f"OPA eval failed on candidate policy: {err_c}", "opa_version": opa_version}))
        return 0

    if not def_c:
        if isinstance(undefined_mode, dict) and "treat_undefined_as" in undefined_mode:
            cand_val = undefined_mode["treat_undefined_as"]
        else:
            print(
                json.dumps(
                    {
                        "status": "INCONCLUSIVE",
                        "decision_path": decision_path,
                        "approved_decision": approved_val,
                        "candidate_decision": "UNDEFINED",
                        "builtins": builtins_used,
                        "opa_version": opa_version,
                        "reason": f"Candidate Rego decision at {decision_path!r} is undefined on concrete input and no undefined_interpretation is modeled",
                    }
                )
            )
            return 0

    if cand_val == approved_val:
        print(
            json.dumps(
                {
                    "status": "CHECKED_INSTANCE",
                    "decision_path": decision_path,
                    "approved_decision": approved_val,
                    "candidate_decision": cand_val,
                    "builtins": builtins_used,
                    "opa_version": opa_version,
                    "reason": f"Candidate Rego decision at {decision_path!r} matched approved decision ({approved_val!r}) on concrete input",
                }
            )
        )
        return 0

    print(
        json.dumps(
            {
                "status": "VIOLATED",
                "decision_path": decision_path,
                "approved_decision": approved_val,
                "candidate_decision": cand_val,
                "builtins": builtins_used,
                "opa_version": opa_version,
                "reason": f"Candidate Rego decision ({cand_val!r}) diverged from approved decision ({approved_val!r}) at {decision_path!r}",
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
