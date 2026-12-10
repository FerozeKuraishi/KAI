# M1-04 Handoff Record

```text
Ticket and state: M1-04 DONE
Inputs and prerequisite handoff IDs: M1-02 DONE (evidence/m1/handoff_M1-02.md), M0-03 DONE (evidence/m0/openjml/run-001/handoff_M0-03.md), docs/contracts/api-v1.md
Changed files or proposed patch: src/kai_verifier/adapters/openjml/__init__.py, src/kai_verifier/adapters/openjml/openjml_adapter.py, tests/test_openjml_adapter.py, evidence/m1/handoff_M1-04.md
Commands run, tool versions, working directory or image digest:
  - wsl -d Ubuntu --exec ... python3.12 -m pytest tests/test_openjml_adapter.py -v (cwd: /mnt/e/KAI)
  - Worker image: rootfs-m0-v1 (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f)
  - Engine: openjml 21.0.30 (bundled OpenJDK 21, z3-5.1.0)
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - Adapter conformance & M0 corrected/defective/unsupported/contradictory/throwing_stub(lightweight & normal_behavior)/overflow/multi-postcondition fixtures / all match M0-04 audited verdicts, 0 false proofs / passed / tests/test_openjml_adapter.py
  - Unmapped ID / missing locator, warning on nominal exit code 0, and witnessless failed proof / UNSUPPORTED, INCONCLUSIVE, INCONCLUSIVE / passed / tests/test_openjml_adapter.py
Limitations, unresolved decisions or blocker:
  - Enforces single-VC sibling-assertion rule, normal-return feasibility requirement, and discloses JVM Error/termination boundaries.
Next eligible ticket and what its owner needs:
  - M1-05 (Integrate the endpoint and exercise release decisions) is RELEASED. Supply OpenJMLAdapter alongside Z3ConstraintAdapter.
```
