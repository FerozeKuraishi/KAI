# M2-01 Handoff Record

```text
Ticket and state: M2-01 DONE
Inputs and prerequisite handoff IDs: M1-05 DONE (evidence/m1/release/handoff_M1-05.md)
Changed files or proposed patch: src/kai_verifier/adapters/sql/__init__.py, src/kai_verifier/adapters/sql/worker_sql_runner.py, src/kai_verifier/adapters/sql/sql_adapter.py, tests/test_sql_adapter.py, src/kai_verifier/registry.py, evidence/m2/handoff_M2-01.md
Commands run, tool versions, working directory or image digest:
  - wsl -d Ubuntu --exec ... python3.12 -m pytest tests/test_sql_adapter.py -v (2 passed in 4.33s)
  - Worker image: rootfs-m0-v1 (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f)
  - Tools: sqlglot 25.34.0 + z3-solver 4.13.4
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - Isolated tenant filter, OR-precedence public-row bypass (`WHERE tenant_id = :t OR is_public = true`), missing filter, vacuous predicate / PROVEN, VIOLATED (witness audited), VIOLATED, INCONCLUSIVE / passed / tests/test_sql_adapter.py
  - Unsupported constructs (IS NULL, JOIN, COUNT, DISTINCT, LIKE) / all UNSUPPORTED fail-closed / passed / tests/test_sql_adapter.py
Limitations, unresolved decisions or blocker:
  - Single-table SELECT WHERE predicates over non-null columns only; NULL, JOINs, subqueries, and aggregates fail closed.
Next eligible ticket and what its owner needs:
  - M2-05 (orm_capture) is RELEASED (reuses SQLAdapter). M2-02 (configuration) integrates next in sequence.
```
