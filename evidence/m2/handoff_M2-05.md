# M2-05 Handoff Record

```text
Ticket and state: M2-05 DONE (MILESTONE M2 PRODUCTION ADAPTERS COMPLETE)
Inputs and prerequisite handoff IDs: M2-01 DONE, M2-02 DONE, M2-03 DONE, M2-04 DONE
Changed files or proposed patch: src/kai_verifier/adapters/orm_capture/__init__.py, src/kai_verifier/adapters/orm_capture/orm_capture_adapter.py, tests/test_orm_capture_adapter.py, src/kai_verifier/registry.py, evidence/m2/handoff_M2-05.md
Commands run, tool versions, working directory or image digest:
  - wsl -d Ubuntu --exec ... python3.12 -m pytest tests/test_orm_capture_adapter.py -v
  - Worker image: rootfs-m0-v1 (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f)
  - Reused engine: M2-01 SQL Z3 + sqlglot 25.34.0 verifier
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - Correct tenant binding with verified identity provenance / PROVEN (scoped to captured query path) / passed / tests/test_orm_capture_adapter.py
  - Another tenant's bound parameter ('tenant_beta' vs caller 'tenant_alpha') / VIOLATED (concrete witness audited) / passed / tests/test_orm_capture_adapter.py
  - Missing caller identity provenance / INCONCLUSIVE (fail-closed) / passed / tests/test_orm_capture_adapter.py
Limitations, unresolved decisions or blocker:
  - Covers strictly the captured query path and bound parameters; end-to-end ORM repository code-to-SQL mapping requires separate verification.
  - M2-06 remains conditional research (deferred from production capability registry until independent translation proofs exist).
Next eligible ticket and what its owner needs:
  - M3-01 (Freeze and evaluate the corpus across all 7 registered capabilities: z3_constraints, openjml, sql, configuration, terraform, rego, orm_capture).
```
