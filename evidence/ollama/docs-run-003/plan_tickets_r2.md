### M3-02  Evaluate an independently authored held-out corpus

**Owner and inputs.** Evaluation owner. Independently authored held-out corpus (minimum 30 cases) derived from capability specifications, containing correct, defective, unsupported and intentionally inconsistent inputs. Labels for held-out cases are kept out of the repository (or encrypted) and are not visible to implementation agents until the release candidate is frozen. Written adjudication rules are provided by the evaluation owner. The evaluation owner, not the implementer, runs and adjudicates the held-out evaluation. Use the same per-case time/resource budgets, seeds and property translation process as baseline tests.

**Work.** Freeze the new corpus manifest (artifact/spec hashes, sealed labels, adjudication rules) together with the release candidate commit and engine/worker image versions before running. Only then unseal labels. Relabel the M3-01 results as a development evaluation (i.e., treat M3-01 cases as development cases for reporting purposes). Report results separately for development and held-out evaluations, with denominators by capability and class. Document any case used to repair an adapter after evaluation; repaired cases remain regression controls.

**Acceptance.** Publish the held-out case manifest, replay command, pinned environment, per-case results and denominators. Report violation detection on labeled defects, proven coverage, false verification claims, unknown rate, witness validity, p50/p95 latency and resource use. Count setup failures and timeouts separately. Include the same metrics as M3-01 (violation detection on labeled defects, proven coverage, false verification claims, unknown rate, witness validity, p50/p95 latency and resource use). Later independent measurements need fresh held-out cases.

====

## M5  Harden the release

M5 aims to ensure reproducible, reliable and secure release characteristics through concrete engineering checks.

### M5-01  Reproducible worker images

**Owner and inputs.** Release engineering owner. Rootfs-m2-v1 source (worker/build_rootfs.sh absent) and OPA 1.0.0 binary.

**Work.** Add a build recipe for rootfs-m2-v1 that pins the OPA binary SHA-256 in worker/image-lock.json. Rebuild both rootfs-m0-v1 and rootfs-m2-v1 from a clean cache and compare digests; they must match the original pinned hashes. Verify that the recipe produces identical images when run in isolation.

**Acceptance.** The worker image build succeeds with pinned hash; rebuilding from clean cache yields identical digest. The handoff records the recipe version and hash. A mismatch is recorded and explained (for example archive timestamps) before any image is re-pinned, and earlier images needed to replay M0-M4 evidence are retained.

### M5-02  Working CI recipe

**Owner and inputs.** Integration owner. KAI_API_URL and token; existing service; optional self-hosted runner.

**Work.** Create a CI recipe that calls the existing KAI service via KAI_API_URL and token. The recipe must fail clearly (non-zero exit / error message) when the service is not ready (e.g., readiness loop times out). Provide a documented self-hosted runner recipe (WSL2 or Linux host with the worker images and unprivileged user namespaces); evaluate packaging the API as a container and record the decision in an ADR, since workers need user namespaces.

**Acceptance.** Running the CI recipe against a fresh checkout fails visibly if the API is not ready, succeeds when ready. The recipe documents the health/ready exemption for startup probes.

### M5-03  Core test coverage

**Owner and inputs.** Test owner. M1-02 list of test requirements.

**Work.** Implement tests covering every item from M1-02: path/archive limits, duplicate or unsafe paths, scratch cleanup, redaction, timeouts, missing tools, output limits, worker start failure, saturation, cancellation, killed workers, slot release after failure, API responsiveness during solver work, and every pair of statuses through aggregation.

**Acceptance.** All M1-02 requirements are exercised by test functions; test results are reported with status pairs verified. No test is omitted.

### M5-04  Cache key specification

**Owner and inputs.** Cache owner. M4 commit message (10-dimension provenance cache) and M4 handoff (6 dimensions tested: input, contract, assumption, bound, engine version, worker digest).

**Work.** Write a single, explicit list of cache dimensions that matches M4-01 requirements (artifact and spec hashes, obligations, formal assumptions, dependency identities, model semantics, bounds, effective options, tool/adapter versions). For each dimension, create one invalidation test that changes only that dimension and verifies cache miss. Reconcile the discrepancy between the planned 10 dimensions and the tested 6 dimensions by adding the missing dimensions to the list and testing them.

**Acceptance.** The written list is published; each dimension has an invalidation test that produces a cache miss when that dimension changes. The list reflects all dimensions required by M4-01.

### M5-05  Authentication tests

**Owner and inputs.** Security owner. KAI token mechanism.

**Work.** Generate 401 test cases covering constant-time comparison for token validation. Include health/ready exemption: a valid health endpoint should not require token authentication. Test both positive (valid token succeeds) and negative (missing/invalid token fails with 401) paths.

**Acceptance.** All 401 cases fail as expected; health endpoint responds without a token requirement; code review confirms the comparison uses hmac.compare_digest.

### M5-06  Portable replay

**Owner and inputs.** Release owner. Replay commands and README.

**Work.** Modify replay commands and README to use KAI_ROOT environment variable instead of hard-coded /mnt/e/KAI and interpreter path inside rootfs. Ensure replay works on a fresh clone without local mounts.

**Acceptance.** Replay succeeds using only KAI_ROOT; no hard-coded absolute paths remain in command strings.

### M5-07  Per-adapter registration

**Owner and inputs.** Registry owner. src/kai_verifier/registry.py currently imports all seven adapters by hand.

**Work.** Change registration so adapters register themselves or each adapter gets one registry entry file. Allow M2-style adapters to be built and registered in parallel with separate write paths. Update registry.py or entry files accordingly.

**Acceptance.** All adapters register without manual edits in registry.py; parallel builds produce correct registry state; handoff records the registration method.

====

Deferred work

M2-06 (PL/SQL or PL/pgSQL balance procedures, symbolic Rego) and async jobs (202 and GET /v1/verifications/{id}) remain deferred.

- **M2-06**: Trigger – after M3-02 and M5-03 pass, introduce one spike at a time as described in M2-06. Perform evaluation only for cases that meet the PL/SQL/PL/pgSQL balance procedure specification.

- **Async jobs**: Trigger – schedule when a supported case’s measured p95 approaches the configured request timeout, or when a caller explicitly requests async verification. The async endpoint (202 and GET /v1/verifications/{id}) will be added only for such cases.

=====