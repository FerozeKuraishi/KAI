# M2-04 Handoff Record

```text
Ticket and state: M2-04 DONE
Inputs and prerequisite handoff IDs: M1-05 DONE, M2-03 DONE
Changed files or proposed patch: worker/image-lock.json, worker/runner.py, src/kai_verifier/adapters/rego/__init__.py, src/kai_verifier/adapters/rego/worker_rego_runner.py, src/kai_verifier/adapters/rego/rego_adapter.py, tests/test_rego_adapter.py, src/kai_verifier/registry.py, evidence/m2/handoff_M2-04.md
Commands run, tool versions, working directory or image digest:
  - wsl -d Ubuntu --exec ... python3.12 -m pytest tests/test_rego_adapter.py -v (1 passed in 1.28s)
  - Worker image: rootfs-m2-v1 (sha256:fbea381f9c3c1f97f23dfcac27dad8a171f6f06635ebdc7886e0ec3d03e85e1d); retained rootfs-m0-v1 (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f) intact
  - Engine: OPA 1.0.0 (/opt/opa/opa check + eval)
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - Matching policy, missing tenant predicate violation, undefined decision (unmodeled vs modeled) / CHECKED_INSTANCE, VIOLATED, INCONCLUSIVE, CHECKED_INSTANCE / passed / tests/test_rego_adapter.py
Limitations, unresolved decisions or blocker:
  - Concrete point-input evaluation only; undefined decisions fail closed to INCONCLUSIVE without explicit undefined_interpretation.
Next eligible ticket and what its owner needs:
  - M2-05 (orm_capture) integrates next reusing SQLAdapter.
```
