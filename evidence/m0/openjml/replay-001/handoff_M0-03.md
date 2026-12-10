# M0-03 Handoff Record (replay-001)

```text
Ticket and state: M0-03 DONE
Inputs and prerequisite handoff IDs: M0-01 DONE (evidence/m0/setup/handoff_M0-01.md), fixtures/authorization/manifest.json (sha256:cd2bb2a12803eadd0264a1a562682a65ba4c5796e34b2e28faf1318bfdfd838b), worker/image-lock.json (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f)
Changed files or proposed patch: experiments/openjml/run_m0_openjml.py, evidence/m0/openjml/replay-001/ (12 case directories with stdout.txt, stderr.txt, case_record.json, plus run_record.json and handoff_M0-03.md)
Commands run, tool versions, working directory or image digest:
  - py -3.11 experiments/openjml/run_m0_openjml.py --run-id replay-001 (cwd: E:\KAI)
  - Worker image: rootfs-m0-v1 (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f)
  - Tool versions: OpenJML 21.0.30, bundled OpenJDK 21, bundled prover z3-5.1.0
  - Pinned ESC flags: --esc --code-math=safe --spec-math=bigint --check-feasibility=all --esc-max-warnings=100 --counterexample --subexpressions --progress --show-skipped --show-summary
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - 01_corrected_lightweight (spec=sha256:cd2bb2a12803eadd0264a1a562682a65ba4c5796e34b2e28faf1318bfdfd838b, src=sha256:ca19f2bbc3bee471fb465dde19e2bfa0ffe3f5b6e54a83d30ffb08efbd7e62b8) / PROVEN / exit=0 PROVEN / evidence/m0/openjml/replay-001/01_corrected_lightweight/stdout.txt
  - 02_defective_lightweight (spec=sha256:cd2bb2a12803eadd0264a1a562682a65ba4c5796e34b2e28faf1318bfdfd838b, src=sha256:675eac1b0a63399a1f283d91ac471b5f2a49321d063c4bb1caa5bd3bccc049be) / VIOLATED / exit=6 VIOLATED witness={'limit': 1, 'reserved': 1, 'amount': 1} / evidence/m0/openjml/replay-001/02_defective_lightweight/stdout.txt
  - 03_unsupported_call (System.getenv) / non-pass / exit=6 POTENTIAL_VIOLATION / evidence/m0/openjml/replay-001/03_unsupported_call/stdout.txt
  - 04_contradictory_precondition / non-pass (INCONCLUSIVE) / exit=6 INFEASIBLE -> INCONCLUSIVE / evidence/m0/openjml/replay-001/04_contradictory_precondition/stdout.txt
  - 05_throwing_stub_lightweight vs 06_throwing_stub_normal_behavior / disclose lightweight exit=0 & block proof via missing normal-return feasibility; violate normal_behavior / lightweight raw exit=0 -> classified INCONCLUSIVE (no 'at return statement' feasibility); normal_behavior exit=6 -> VIOLATED (ExceptionalPostcondition) / evidence/m0/openjml/replay-001/05_throwing_stub_lightweight/stdout.txt
  - 08_two_postconditions_max100 vs 09_two_postconditions_max1_truncated / AUTH-002 PROVEN & AUTH-001 VIOLATED at max=100; AUTH-002 downgraded to INCONCLUSIVE at max=1 / observed INCONCLUSIVE/VIOLATED vs INCONCLUSIVE/VIOLATED / evidence/m0/openjml/replay-001/09_two_postconditions_max1_truncated/stdout.txt
  - 10/11/12 overflow boundary (safe vs java vs bounded) / detect overflow in safe & java modes; prove bounded / observed VIOLATED, VIOLATED, PROVEN / evidence/m0/openjml/replay-001/run_record.json
Limitations, unresolved decisions or blocker:
  - Lightweight JML allows RuntimeException exits unless normal_behavior/signals is specified OR the adapter requires reachable normal-return feasibility ('at return statement : OK'). Both mechanisms are now empirically proven for M1-01/M1-04.
  - Java Virtual Machine Errors (OutOfMemoryError, StackOverflowError) and loop termination (diverges) are outside default ESC partial correctness and must be disclosed in M1 capability metadata.
Next eligible ticket and what its owner needs:
  - M0-04 (Review and replay M0). Needs evidence/m0/z3/run-001/run_record.json, evidence/m0/openjml/replay-001/run_record.json, fixtures/authorization/manifest.json, and replay commands.
```
