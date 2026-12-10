# M1-05 Handoff Record (Milestone M1 Release Gate)

```text
Ticket and state: M1-05 DONE (MILESTONE M1 PASSED)
Inputs and prerequisite handoff IDs: M1-01 DONE, M1-02 DONE, M1-03 DONE, M1-04 DONE, M0-04 DONE
Changed files or proposed patch: src/kai_verifier/registry.py, src/kai_verifier/api.py, tests/test_api_m1.py, scripts/run_m1_release_gate.py, README.md, evidence/m1/release/m1_release_evidence.json, evidence/m1/release/handoff_M1-05.md
Commands run, tool versions, working directory or image digest:
  - wsl -d Ubuntu --exec ... python3.12 -m pytest tests/ -v (15 passed)
  - wsl -d Ubuntu --exec ... python3.12 scripts/run_m1_release_gate.py (M1_RELEASE_GATE_PASS)
  - Worker image: rootfs-m0-v1 (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f)
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - HTTP reproduction of M0 OpenJML & Z3 suites / exact spec_hash sha256:cd2bb2a12803eadd0264a1a562682a65ba4c5796e34b2e28faf1318bfdfd838b & audited verdicts / matched 100% / evidence/m1/release/m1_release_evidence.json
  - HTTP /health, /ready (200 & 503), /v1/capabilities, 401 Bearer auth, 413 payload limits, 422 zero/duplicate obligations, 503 Retry-After admission saturation & 200 recovery / all verified / passed / tests/test_api_m1.py
  - Mixed status precedence (VIOLATED + INCONCLUSIVE -> VIOLATED) & test manifest flags (null/true/false) / all verified / passed / tests/test_api_m1.py
Limitations, unresolved decisions or blocker:
  - First usable headless KAI verification engine is complete for z3_constraints and openjml.
Next eligible ticket and what its owner needs:
  - M2-01 (sql), M2-02 (configuration), M2-03 (terraform), and M2-04 (rego) are RELEASED (drafted on disjoint adapter directories and integrated one adapter at a time into registry.py; M2-05 depends on M2-01).
```
