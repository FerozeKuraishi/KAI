# M1-01 Handoff Record

```text
Ticket and state: M1-01 DONE
Inputs and prerequisite handoff IDs: M0-04 DONE (evidence/m0/review.md, evidence/m0/handoff_M0-04.md), docs/contracts/bundle-hashing.md, FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md §§3, 5-7
Changed files or proposed patch: docs/contracts/api-v1.md, docs/contracts/capabilities-v1.md, evidence/m1/handoff_M1-01.md
Commands run, tool versions, working directory or image digest:
  - Interface specification review against M0 empirical evidence (rootfs-m0-v1 sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f)
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - Endpoints, status lattice, admission/payload limits, HTTP 413/422/503 separation / specified & frozen / approved / docs/contracts/api-v1.md
  - Numeric sort separation (math_int vs int32 checked/wrap32) & independent witness validation rule / specified & frozen / approved / docs/contracts/api-v1.md
  - Illustrative examples (success, violation+timeout, skipped assertion/warning on exit 0, zero/duplicate obligations 422, absent test manifest null, missing engine) / all covered & marked illustrative / approved / docs/contracts/api-v1.md
  - Capability registry contract with M0-04 Java ESC disclosures (single-VC sibling assertion rule, normal-return feasibility, JVM Error exclusion) / specified & frozen / approved / docs/contracts/capabilities-v1.md
Limitations, unresolved decisions or blocker:
  - None. Interface is frozen for M1-02, M1-03, M1-04, and M1-05.
Next eligible ticket and what its owner needs:
  - M1-02 (Implement the shared contract and worker boundary) is RELEASED. Needs docs/contracts/bundle-hashing.md, docs/contracts/api-v1.md, docs/contracts/capabilities-v1.md, and worker/runner.py.
```
