# KAI — Verification as a Service
## Project hypothesis and implementation brief (v0.4)

Status: proposed research MVP; supersedes the broader v0.3 product charter. No verification engine results are claimed in this document.

## 1. Mission

Build a headless application exposing a verification endpoint that can be called by an IDE agent, AI code generator, or SDLC pipeline. Given an artifact, independently approved expected behavior, and an explicit execution model, determine which properties are guaranteed to hold, identify concrete failing scenarios, and disclose obligations that cannot be decided. The service is not an AI code reviewer, test runner, code generator, or repair agent. It should not require a UI, RAG, LLM, or enterprise integration in its core.

**Traditional testing:** tests pass, but an untested defect may still exist.

**Formal verification:** establish a property or find a counterexample, where the method can decide it.

**The guarantee is always subject to the correctness of the specification, model and assumptions.**

The intended workflow is to replace conventional test execution for eligible, formally expressible obligations, not eliminate every integration, performance, hardware, or environmental test. A property can be false for some inputs and true for others; never imply that a finite list of witnesses exhausts all failing inputs. The aspiration is a verifier that answers what would fail and why, without enumerating and executing ordinary test cases.

## 2. Research hypotheses

- H1: For a supported deterministic program fragment, the service can prove a contract or produce a counterexample from actual implementation semantics without running its conventional unit tests.
- H2: A common API can normalize results across different artifact types without confusing schema validation, concrete policy evaluation, bounded checking, and deductive proof.
- H3: Symbolic reasoning finds violations not exercised by selected test cases, including numeric boundary and tenant isolation defects.
- H4: Per-obligation evidence and explicit unknowns are sufficient for a caller to make a conservative SDLC gate decision.
- H5: Over time, independently verified translations and adapters expand eligible coverage to database interfaces, infrastructure, and policies without reducing assurance quality.

Test these hypotheses against a fixed corpus of correct, defective, unsupported, and intentionally inconsistent examples. Do not assume their truth.

## 3. Mathematical contract

Let A(x) denote admissible inputs, initial state and environmental assumptions, T(x,y) actual implementation semantics (including termination/exception conditions as appropriate), and P_i(x,y) approved expected property i. Construct the violation formula:

    V_i = A(x) AND T(x,y) AND NOT P_i(x,y)

- SAT: a satisfying model represents a violation in the encoded semantics. Return the witness and trace; mark any abstraction-derived witness as potential until feasibility is established.
- UNSAT: no violating execution exists within the exact encoded domain. A proof claim requires a sound and adequate encoding; a bounded model yields only a bounded guarantee unless completeness is independently established.
- UNKNOWN: the solver cannot decide, times out, or the encoding is insufficient. No pass claim.

Also check feasibility of A and the modeled execution relation, guard against contradictory preconditions and vacuous assertions, and report unreachable properties. Safety (nothing bad happens) is not termination or liveness (something eventually happens); include these as separate obligations when relevant. Model exceptions, side effects, integer overflow, and nondeterminism explicitly. Use mathematical integers only where consistent with real implementation semantics or justified by range proofs.

A finite test suite can be represented as individual fixed-input assertions if its setup, oracles and dependencies are faithfully encoded. Generalized properties are stronger than the original tests. Inferring such generalizations requires independent approval. Arbitrary JUnit, mocks, external APIs, database state and timing behavior cannot be automatically and faithfully converted in general. Existing tests may be supplied as specification inputs, but unsupported constructs must remain unverified. The first release accepts explicit contracts, not arbitrary test code.

## 4. Scope and supported fragments

| Artifact | Initial verification path | Explicit limitations |
|---|---|---|
| Java/Spring Boot | OpenJML ESC for small deterministic methods with JML; later JBMC for bounded bytecode checks | Framework runtime, I/O, reflection, library contracts, concurrency and termination require separate modeling |
| SQL | Restricted SELECT predicate semantics using Z3, later query equivalence engines | Dialect, NULL/three-valued logic, bag semantics, joins, aggregates, collation and row bounds must be explicit; unsupported operators fail closed |
| PL/SQL / PL/pgSQL | Research adapter: restricted procedure subset translated into state transitions with pre/postconditions | Oracle/Postgres semantics, exceptions, triggers, transactions, dynamic SQL and external procedures require separate models; no general proof claim |
| ORM / JPA / Hibernate | Capture actual generated SQL and bound parameters as inputs; verify SQL plus identity/binding contracts | A captured query covers only its captured path; complete mapping from repository call to SQL requires separate proof; no runtime instrumentation needed inside core service |
| Terraform | Accept HCL and resolved plan JSON; parse, evaluate concrete invariants; later symbolic resource graph/unknown-value constraints | No terraform apply; plan proof is not deployed-state proof; provider defaults, computed fields and drift may be unknown |
| JSON / YAML | Strict parsing, schema checks, cross-field constraints | Validation is not a universal proof; reject ambiguous YAML constructs/duplicate keys as appropriate; distinguish concrete instance vs all valid instances |
| OPA Rego | OPA check/eval for concrete policies; later restricted symbolic adapter using partial evaluation and SMT | Partial evaluation alone is not a proof; undefined results, negation, data, built-ins and input universe require explicit semantics |

No assumption that a single solver understands these languages natively. Each adapter translates or invokes a verifier with documented semantics. Native engines may already generate verification conditions; do not implement a general language compiler first. Use Z3 directly for synthetic constraints and restricted fragments. Lean, TLA+, P and broader program verification are future adapters only if useful, not MVP requirements.

## 5. Service architecture

    Caller (IDE agent / pipeline / application)
      -> POST /v1/verifications
      -> request validation, immutable artifact/spec hashes
      -> capability check and obligation normalization
      -> isolated verifier adapter(s)
      -> actual solver or static verification tool
      -> evidence normalization and conservative aggregation
      -> JSON report (or job ID for long-running work)

Suggested implementation: Python 3 + FastAPI, Pydantic models, z3-solver, subprocess-based OpenJML adapter, Docker/isolated worker, JSON result storage (SQLite only if persistent jobs are needed). Java backend is also acceptable if preferred; log the choice. Prefer WSL2/Linux for local toolchains. CPU and RAM are the main initial resources. No LLM in the verification decision path.

Adapters implement a uniform contract: capabilities(), validate_request(), prepare(), verify(), normalize(), collect_evidence(). Treat adapter errors as errors, never as successes. A capability includes artifact language/version, supported constructs, accepted specification format, execution model, bounds, and assurance class. Separate concrete validators from formal adapters. Preserve original artifacts and specification hashes; no silent rewriting by the verifier.

## 6. API proposal

- POST /v1/verifications: submit artifact bundle, specification, scope, assumptions and options. MVP synchronous with strict timeout; later 202 plus job ID for longer jobs.
- GET /v1/verifications/{id}: retrieve status/results if persistent jobs are enabled.
- GET /v1/capabilities: supported languages, fragments, methods, proof boundaries, versions.
- GET /health: liveness; separate readiness for installed engines.

Illustrative request (not yet implemented):

```json
{
  "artifact": {"kind": "java", "files": [{"path": "Authorization.java", "content": "..."}], "entrypoint": "Authorization.approve"},
  "specification": {"format": "jml", "files": [{"path": "Authorization.jml", "content": "..."}], "id": "AUTH-v1"},
  "obligations": [{"id": "AUTH-001", "description": "Approval iff amount is within available credit"}],
  "scope": {"entrypoint": "Authorization.approve", "assumptions": ["0 <= reserved <= limit", "amount > 0", "limit >= 0"], "dependencies": []},
  "options": {"engine": "openjml", "timeout_ms": 30000, "max_counterexamples_per_obligation": 3}
}
```

Actual JML must be delivered through a tool-supported specification layout; the adapter must resolve and validate it before claiming results. Free-text assumptions/descriptions are documentation, not executable constraints: every assumption used in proof must be encoded or explicitly marked unformalized. Each obligation maps to a concrete verifier assertion; an unmapped one is unsupported, not passed.

Illustrative response:

```json
{
  "verification_id": "example-001",
  "overall_status": "VIOLATED",
  "summary": {"requested": 3, "proven": 1, "violated": 1, "inconclusive": 1, "bounded_verified": 0, "checked_instance": 0},
  "results": [
    {"id": "AUTH-001", "status": "VIOLATED", "assurance": "deductive", "counterexamples": [{"input": {"limit": 1000, "reserved": 800, "amount": 300}, "expected": false, "actual": true}], "counterexample_coverage": "representative", "reason": "Existing reservations ignored"},
    {"id": "AUTH-002", "status": "PROVEN", "assurance": "deductive", "scope": "approved valid-input domain"},
    {"id": "AUTH-003", "status": "INCONCLUSIVE", "reason": "Database concurrency not modeled"}
  ],
  "all_requested_properties_proven": false,
  "all_supplied_test_obligations_proven": false,
  "ordinary_test_suite_executed": false,
  "evidence": {"artifact_hash": "<sha256>", "spec_hash": "<sha256>", "engine": "<version>", "elapsed_ms": null, "logs_ref": null},
  "limitations": ["No database transaction model", "Witness list is not exhaustive"]
}
```

This is a synthetic API example, not the result of running a tool. A production report includes assumptions, bounds, semantics/dialect, entrypoints, source locations, proof/solver result, unverified dependencies, proof artifact or logs where available, and adapter versions. A separate flag for all supplied test obligations is true only if the full relevant test manifest is present, faithfully represented and proven. It is null or false if no such manifest was supplied. A verified subset never implies all tests pass.

## 7. Result semantics and release gate

Per obligation:
- PROVEN: universal property established within declared semantics, with required assumptions and adequate scope.
- VIOLATED: feasible counterexample to the approved property in the declared scope.
- POTENTIAL_VIOLATION: abstract witness not yet validated against implementation semantics.
- BOUNDED_VERIFIED: no violation found in a stated finite bound; do not imply unbounded proof.
- CHECKED_INSTANCE: concrete document, plan or policy evaluation passed; not a universal proof.
- INCONCLUSIVE: unknown, timeout, insufficient contracts, incomplete model or failed proof without a confirmed counterexample.
- UNSUPPORTED: capability absent or semantic construct not supported.
- ERROR: invalid request, tool failure or adapter failure; invalid specs may also be diagnosed separately.

For complete universal claims require every requested obligation to be PROVEN, admissibility/non-vacuity checks to pass, no unverified relevant dependencies, and no unsupported scope. Any confirmed violation takes precedence in the overall status. Otherwise incomplete statuses remain explicit, not converted to PROVEN. Concrete or bounded gates may be accepted by callers only through explicit policy and must preserve assurance labels. Zero obligations never counts as verified. Engine warnings or missing assertion mappings must block a proof claim. HTTP success means report delivered, not property verified.

Counterexamples: return representative input, pre-state, path/trace, expected versus actual, relevant source and property. Where supported, enumerate distinct failure classes via additional blocking constraints or report a symbolic failure predicate. Never promise enumeration of all failing inputs in infinite domains. Optional concrete replay can confirm a witness, but is a separate evidence operation, not a required conventional test-suite run. If replay is unavailable and witness feasibility cannot be justified, label potential.

## 8. First executable experiment

Use an isolated Java method with an independently supplied contract. All arithmetic here is safe for valid nonnegative int inputs because reserved <= limit. Include tests of invalid inputs as a separate contract if required.

```java
public class Authorization {
    //@ requires 0 <= reserved && reserved <= limit && 0 < amount;
    //@ ensures \result == (amount <= limit - reserved);
    //@ assignable \nothing;
    public static boolean approve(int limit, int reserved, int amount) {
        return amount <= limit; // deliberately defective
    }
}
```

Use the JML syntax accepted by the pinned OpenJML version (the rendered JML keywords are `\result` and `\nothing`, each with one literal backslash). The adapter should run static checking (ESC), not runtime assertion checking. Check the correct version `return amount <= limit - reserved;` under identical contract. Save exact command, tool version, outputs and exit status. Confirm which assertions are actually verified and whether reported failures are concrete witnesses or incomplete proofs. Include an intentionally unsupported library call and contradictory assumption negative control. A verifier pipeline test may run known fixtures; that does not make the product a conventional test runner.

For a Z3-only learning exercise, independently encode the rule and the buggy implementation as expressions and search for violations. A successful Z3 exercise proves only that expression model, not the Java source. Do not report it as Java verification.

```python
from z3 import Ints, Solver, And, sat, unsat
limit, reserved, amount = Ints('limit reserved amount')
valid = And(0 <= reserved, reserved <= limit, amount > 0, limit <= 2147483647, amount <= 2147483647)
expected = amount <= limit - reserved
for actual in (amount <= limit, amount <= limit - reserved):
    s = Solver()
    s.add(valid, actual != expected)
    r = s.check()
    print(r, s.model() if r == sat else '')
```

Expected (not executed here): SAT for defective expression, UNSAT for corrected expression. Model may differ from the illustrative witness. Check actual output and pin dependency versions.

## 9. Database, infrastructure and policy experiments

After first endpoint works, add one narrow adapter at a time:

- SQL: prove tenant isolation of a supported single-table selection over non-null tenant IDs. Find witness for missing tenant predicate. State that only supported predicate semantics are modeled; extend to NULL and bag semantics before broader claims.
- PL/SQL: verify a restricted balance update transition from actual supported procedure syntax; check nonnegative balance and conservation. Until translation is implemented, an SMT hand model is only an experiment.
- ORM: accept actual query, binding contract and identity provenance from caller; distinguish query verification from end-to-end Java/ORM proof.
- Terraform: ingest plan JSON, detect public database ingress; classify concrete policy evaluation as CHECKED_INSTANCE. A future symbolic graph adapter explores unknown fields with explicit assumptions; no cloud deployment.
- JSON/YAML: validate concrete configuration, then reason over a supported set of cross-field constraints. Test duplicate keys, missing/unknown values and parser ambiguity.
- Rego: compare approved and candidate decision for a small declared role/action/tenant domain. Exhaustive finite-domain evaluation or sound symbolic translation may establish the property over that domain; ordinary opa test is not proof. Check undefined decision and missing tenant predicate. Document data and built-in semantics.

Each adapter must reject unsupported features rather than silently dropping them. Cross-artifact guarantees require separate composition contracts; leave for later.

## 10. Milestones and exit criteria

M0 — toolchain experiment: run the Z3 example and OpenJML static verification on correct/defective Java; save evidence; document limitations. Do not build a UI.

M1 — API MVP: implement POST endpoint, capabilities, request/response models, one Z3 constraint adapter and one OpenJML Java adapter. Correct implementation proves, defective implementation yields witness or accurately classified proof failure. Unknown, timeout, missing contract, malformed request, contradictory assumptions and unsupported features never pass. Unit tests for the service itself are necessary engineering controls, independent of what it verifies.

M2 — database and policy: add restricted SQL, JSON/YAML and concrete Terraform/Rego adapters with assurance tags; add symbolic Rego and procedure adapters only after soundness experiments. ORM caller can provide emitted queries and bindings.

M3 — evaluation: compare against a frozen corpus (target 40+ labeled correct/defective/unsupported cases); report violation detection, proven coverage, false verification claims, unknown rate, p50/p95 latency, resource use, and counterexample validity. Compare against conventional unit/property tests as research baseline; never invent metrics. Target zero false proof claims on the corpus, not proof of absence of verifier bugs. Record timeouts and setup failures separately.

M4 — integration: versioned contracts, CI gate, async jobs if required, artifact provenance, caching keyed by inputs/spec/assumptions/tool version. Add other languages only after capability boundaries are documented. No AI generation, repair or UI unless later requested.

## 11. Security and reproducibility

Accept untrusted artifacts only inside isolated workers. No network, no host mounts or secrets, non-root, read-only inputs, bounded memory/CPU/time/processes/output, sanitized paths, no shell interpolation, safe temp directories and cleanup. Never execute arbitrary Maven/Gradle plugins or build scripts in the service. Compile only via controlled toolchains in sandbox. No Terraform apply, cloud credentials, production databases or live API calls. Limit archive size and traversal, redact secrets in evidence, authenticate endpoint when exposed beyond localhost. Pin versions, record commands and hashes; replay reports using same inputs. Resource exhaustion maps to inconclusive/error. Do not run agent-generated code outside isolation. Dependency stubs are assumptions, not proof of dependency correctness.

## 12. IDE agent kickoff instructions

Read this file completely. This v0.4 supersedes earlier product plans. Implement a headless verifier API, not a UI, test generator, RAG, or code repair platform. Start M0 only: check environment and actual tool availability, pin versions, execute solver and OpenJML experiments with independent contracts, and report real outputs. If a tool cannot run, document the blocker and do not fake verification. Create ADRs for semantics and trust boundaries; keep an experiment log. Once M0 works, propose M1 API schema and capability contract for review, then implement the endpoint. Separate actual code verification from hand-written model verification. Treat all unknowns, unsupported features and vacuity as non-passes. Never weaken contracts to make a proof succeed. Ensure every claim is supported by actual tool evidence. Prefer the smallest working vertical slice over broad unsupported language coverage.

## 13. Primary references

- OpenJML static deductive verification: https://www.openjml.org/tutorial/Introduction
- OpenJML counterexamples: https://www.openjml.org/tutorial/InspectingCounterexamples
- Z3 solver results: https://microsoft.github.io/z3guide/programming/Z3%20Python/Introduction/
- JBMC: https://www.cprover.org/jbmc/
- OPA Terraform: https://www.openpolicyagent.org/docs/terraform
- OPA partial evaluation API: https://www.openpolicyagent.org/docs/rest-api
- Terraform plan JSON: https://developer.hashicorp.com/terraform/internals/json-format
- JSON Schema: https://json-schema.org/learn/getting-started-step-by-step

These are starting references, not a claim of verified compatibility with the eventual implementation.
