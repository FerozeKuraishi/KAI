# M0-04 Handoff Record

```text
Ticket and state: M0-04 DONE
Inputs and prerequisite handoff IDs: M0-01 DONE (evidence/m0/setup/handoff_M0-01.md), M0-02 DONE (evidence/m0/z3/run-001/handoff_M0-02.md), M0-03 DONE (evidence/m0/openjml/run-001/handoff_M0-03.md), fixtures/authorization/manifest.json
Changed files or proposed patch: evidence/m0/review.md, evidence/m0/handoff_M0-04.md, evidence/m0/z3/replay-001/, evidence/m0/openjml/replay-001/
Commands run, tool versions, working directory or image digest:
  - py -3.11 experiments/z3/run_m0_z3.py --run-id replay-001 (cwd: E:\KAI)
  - py -3.11 experiments/openjml/run_m0_openjml.py --run-id replay-001 (cwd: E:\KAI)
  - Worker image: rootfs-m0-v1 (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f)
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - Z3 replay parity (run-001 vs replay-001) / identical hash & verdicts / matched (sha256:ed636145c6e788d9789b88808ae216957646a053984addf816fceedb92d399e6) / evidence/m0/z3/replay-001/run_record.json
  - OpenJML 12-case replay parity (run-001 vs replay-001) / identical contract hash sha256:cd2bb2a12803eadd0264a1a562682a65ba4c5796e34b2e28faf1318bfdfd838b & identical verdicts / matched across all 12 cases, 0 false proofs / evidence/m0/openjml/replay-001/run_record.json
  - Witness audits ((limit=1,reserved=1,amount=1) and (a=2147483647,b=1)) / satisfy A(w) AND T(w) AND NOT P(w) / both verified / evidence/m0/review.md
Limitations, unresolved decisions or blocker:
  - Recorded single-VC sibling-assertion rule, normal-return feasibility requirement, and JVM Error/termination boundaries for M1-01 Java capability contract.
Next eligible ticket and what its owner needs:
  - M1-01 (Review the API and capability contracts) is RELEASED. Needs evidence/m0/review.md, docs/contracts/bundle-hashing.md, and docs/adr/0003-verification-semantics-and-trust-boundary.md.
```
