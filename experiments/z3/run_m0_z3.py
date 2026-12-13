"""Host launcher for M0-02: executes experiments/z3/z3_model_check.py inside the
digest-pinned isolated worker and records complete evidence under evidence/m0/z3/<run-id>/.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(os.environ["KAI_ROOT"]).resolve() if os.environ.get("KAI_ROOT") else Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from worker.bundle_hash import compute_bundle_hash
from worker.runner import WORKER_PYTHON, load_image_lock, run_in_worker


def run_m0_z3(run_id: str) -> dict:
    script_path = REPO_ROOT / "experiments" / "z3" / "z3_model_check.py"
    script_bytes = script_path.read_bytes()
    manifest_path = REPO_ROOT / "fixtures" / "authorization" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    files = {"z3_model_check.py": script_bytes}
    script_hash = compute_bundle_hash(files)
    argv = [WORKER_PYTHON, "/work/in/z3_model_check.py"]
    res = run_in_worker(argv, files=files)

    out_dir = REPO_ROOT / "evidence" / "m0" / "z3" / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "z3_model_check.py").write_bytes(script_bytes)
    (out_dir / "stdout.txt").write_text(res.stdout, encoding="utf-8")
    (out_dir / "stderr.txt").write_text(res.stderr, encoding="utf-8")

    parsed_output = json.loads(res.stdout) if res.exit_code == 0 else None
    image_lock = load_image_lock()

    record = {
        "ticket": "M0-02",
        "run_id": run_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "verified_artifact_scope": "z3_expression_model_only",
        "primary_reference_contract_digest": manifest["primary_approved_contract_digest"],
        "input_bundle_hash": script_hash,
        "worker_command": argv,
        "image_id": res.image_id,
        "rootfs_digest": res.rootfs_digest,
        "image_lock": image_lock,
        "exit_code": res.exit_code,
        "timed_out": res.timed_out,
        "elapsed_ms": res.elapsed_ms,
        "parsed_report": parsed_output,
    }
    (out_dir / "run_record.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    if res.exit_code != 0 or parsed_output is None:
        raise RuntimeError(f"M0-02 worker run failed (exit={res.exit_code}): {res.stderr}")

    cases = parsed_output["cases"]
    assert parsed_output["domain_feasibility"]["solver_result"] == "sat"
    assert parsed_output["int32_subtraction_range_proof"]["in_int32_range_proven"] is True
    assert cases["defective_expression"]["verdict"] == "VIOLATED"
    assert cases["defective_expression"]["witness_evaluation"]["defective_mismatches_expected"] is True
    assert cases["defective_expression"]["witness_evaluation"]["corrected_matches_expected"] is True
    assert cases["corrected_expression"]["verdict"] == "PROVEN"
    assert cases["contradictory_precondition_control"]["verdict"] == "INCONCLUSIVE"

    handoff = f"""# M0-02 Handoff Record ({run_id})

```text
Ticket and state: M0-02 DONE
Inputs and prerequisite handoff IDs: M0-01 DONE (evidence/m0/setup/handoff_M0-01.md), fixtures/authorization/manifest.json ({manifest['primary_approved_contract_digest']}), worker/image-lock.json ({res.rootfs_digest})
Changed files or proposed patch: experiments/z3/z3_model_check.py, experiments/z3/run_m0_z3.py, evidence/m0/z3/{run_id}/ (z3_model_check.py, stdout.txt, stderr.txt, run_record.json, handoff_M0-02.md)
Commands run, tool versions, working directory or image digest:
  - py -3.11 experiments/z3/run_m0_z3.py --run-id {run_id} (cwd: repository root)
  - Worker argv: {argv}
  - Worker image: {res.image_id} ({res.rootfs_digest})
  - Versions: Python {parsed_output['python_version']}, z3-solver {parsed_output['z3_version']}
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - Domain feasibility & int32 subtraction range proof / sat & overflow unsat / sat & overflow unsat / evidence/m0/z3/{run_id}/run_record.json (input={script_hash}, exit=0)
  - Defective expression model (amount <= limit) / SAT -> VIOLATED + witness validated / SAT -> VIOLATED, witness={cases['defective_expression']['witness']} (defective={cases['defective_expression']['witness_evaluation']['defective_expr_value']}, expected={cases['defective_expression']['witness_evaluation']['expected_spec_value']}, corrected={cases['defective_expression']['witness_evaluation']['corrected_expr_value']}) / evidence/m0/z3/{run_id}/stdout.txt
  - Corrected expression model (amount <= limit - reserved) / UNSAT -> PROVEN (expression model) / UNSAT -> PROVEN / evidence/m0/z3/{run_id}/stdout.txt
  - Contradictory precondition vacuity control / non-pass (INCONCLUSIVE) / domain unsat -> INCONCLUSIVE (raw violation query unsat blocked by vacuity guard) / evidence/m0/z3/{run_id}/stdout.txt
Limitations, unresolved decisions or blocker:
  - Proves/refutes ONLY the mathematical-integer expression model with int32 range bounds; makes zero claim about Java source compilation, AST, or exception semantics.
Next eligible ticket and what its owner needs:
  - M0-04 (once M0-03 also completes). Supply evidence/m0/z3/{run_id}/run_record.json and replay command `py -3.11 experiments/z3/run_m0_z3.py --run-id replay-z3`.
```
"""
    (out_dir / "handoff_M0-02.md").write_text(handoff, encoding="utf-8")
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default="run-001")
    args = parser.parse_args()
    rec = run_m0_z3(args.run_id)
    print(f"M0-02_OK run_id={args.run_id} input_hash={rec['input_bundle_hash']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
