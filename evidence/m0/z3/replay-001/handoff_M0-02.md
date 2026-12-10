# M0-02 Handoff Record (replay-001)

```text
Ticket and state: M0-02 DONE
Inputs and prerequisite handoff IDs: M0-01 DONE (evidence/m0/setup/handoff_M0-01.md), fixtures/authorization/manifest.json (sha256:cd2bb2a12803eadd0264a1a562682a65ba4c5796e34b2e28faf1318bfdfd838b), worker/image-lock.json (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f)
Changed files or proposed patch: experiments/z3/z3_model_check.py, experiments/z3/run_m0_z3.py, evidence/m0/z3/replay-001/ (z3_model_check.py, stdout.txt, stderr.txt, run_record.json, handoff_M0-02.md)
Commands run, tool versions, working directory or image digest:
  - py -3.11 experiments/z3/run_m0_z3.py --run-id replay-001 (cwd: E:\KAI)
  - Worker argv: ['/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12', '/work/in/z3_model_check.py']
  - Worker image: rootfs-m0-v1 (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f)
  - Versions: Python 3.12.8, z3-solver 4.13.4
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - Domain feasibility & int32 subtraction range proof / sat & overflow unsat / sat & overflow unsat / evidence/m0/z3/replay-001/run_record.json (input=sha256:ed636145c6e788d9789b88808ae216957646a053984addf816fceedb92d399e6, exit=0)
  - Defective expression model (amount <= limit) / SAT -> VIOLATED + witness validated / SAT -> VIOLATED, witness={'limit': 1, 'reserved': 1, 'amount': 1} (defective=True, expected=False, corrected=False) / evidence/m0/z3/replay-001/stdout.txt
  - Corrected expression model (amount <= limit - reserved) / UNSAT -> PROVEN (expression model) / UNSAT -> PROVEN / evidence/m0/z3/replay-001/stdout.txt
  - Contradictory precondition vacuity control / non-pass (INCONCLUSIVE) / domain unsat -> INCONCLUSIVE (raw violation query unsat blocked by vacuity guard) / evidence/m0/z3/replay-001/stdout.txt
Limitations, unresolved decisions or blocker:
  - Proves/refutes ONLY the mathematical-integer expression model with int32 range bounds; makes zero claim about Java source compilation, AST, or exception semantics.
Next eligible ticket and what its owner needs:
  - M0-04 (once M0-03 also completes). Supply evidence/m0/z3/replay-001/run_record.json and replay command `py -3.11 experiments/z3/run_m0_z3.py --run-id replay-z3`.
```
