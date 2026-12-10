# KAI Capability Registry Contract (`KAI-CAPABILITIES-V1`)

- **Version:** `1.0.0` (`KAI-CAPABILITIES-V1`)
- **Review Status:** **APPROVED & FROZEN (M1-01)**

## 1. Capability Declaration Schema

Every registered adapter in `GET /v1/capabilities` declares only fragments that have passed empirical positive, negative, and vacuity controls in the pinned isolated worker. Unimplemented roadmap fragments (such as JBMC or symbolic PL/SQL) must **never** appear in `GET /v1/capabilities`.

Each capability entry contains:
- `capability_id`: stable identifier (`z3_constraints`, `openjml`)
- `engine`: engine selector accepted in `options.engine`
- `engine_version`: empirically probed tool version inside the worker
- `adapter_version`: `kai_verifier` adapter version (`0.1.0`)
- `worker_image_id` and `worker_rootfs_digest`: capability-scoped immutable worker rootfs identity
- `artifact_kind`: accepted `artifact.kind`
- `language_and_version`: target language/model version
- `supported_fragment`: exact supported syntactic & semantic subset
- `accepted_spec_format`: accepted `specification.format`
- `semantics`: numeric, exception, and execution-model semantics
- `bounds`: `null` for unbounded deductive/SMT proofs within the declared sort, or explicit bound metadata for bounded/instance adapters
- `assurance_class`: `"deductive"` | `"bounded"` | `"instance_validation"`
- `limitations`: mandatory disclosures derived from M0 empirical evidence

## 2. Approved M1 Capabilities

### 2.1 `z3_constraints` (Typed Constraint & Expression Model Verifier)
- **Engine:** `z3` (`z3-solver 4.13.4` on CPython `3.12.8`, isolated inside `rootfs-m0-v1` `sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f`)
- **Artifact Kind / Spec Format:** `z3_expression` / `z3_typed_v1`
- **Supported Fragment:** Quantifier-free linear and polynomial integer/boolean expressions (`math_int`, `int32` with checked-overflow or `wrap32` bitvector semantics, `bool`) with explicit admissible domain $A$, named expressions $T$, and per-obligation guards/assertions $P$.
- **Assurance Class:** `deductive` (over the submitted expression model only)
- **Mandatory Disclosures:**
  - Verifies **only** the submitted typed expression model — never source code in Java or any other programming language.
  - Every `VIOLATED` counterexample is independently re-evaluated by a pure concrete evaluator over $A(w) \land T(w) \land \neg P(w)$.

### 2.2 `openjml` (Java Source Extended Static Checker)
- **Engine:** `openjml` (`openjml 21.0.30` with bundled OpenJDK `21` and `z3-5.1.0`, isolated inside `rootfs-m0-v1` `sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f`)
- **Artifact Kind / Spec Format:** `java` / `jml`
- **Supported Fragment:** Deterministic single-class Java 21 methods verified via external `.jml` specifications (`--specs-path`) using `requires`, `ensures`, `assignable`, and `public normal_behavior` / `signals` under pinned `--code-math=safe --spec-math=bigint --check-feasibility=all --esc-max-warnings=100`.
- **Assurance Class:** `deductive` (partial-correctness deductive verification of actual Java source)
- **Mandatory Disclosures (from `M0-04` gate review):**
  1. **Single-VC Sibling Assertion Limitation:** In a single OpenJML ESC method proof, sequential `ensures` clauses use `assert-then-assume` and skip post-proof feasibility checks when any assertion fails. Consequently, `PROVEN` is emitted for obligations in a method **only** when the entire target method achieves `Method assertions are validated` with zero assertion failures, zero warnings/errors/skips, `exit_code == 0`, and reachable normal-return feasibility; unviolated sibling obligations in a failed method run are reported `INCONCLUSIVE`.
  2. **Exception Semantics:** Lightweight JML constrains normal returns; KAI requires `at return statement : OK` (or `at implicit return : OK`) feasibility for `ensures` proofs and supports `public normal_behavior` when unchecked `RuntimeException` exits must be refuted.
  3. **Out-of-Scope Runtime Phenomena:** JVM `java.lang.Error` (`OutOfMemoryError`, `StackOverflowError`), non-termination (`diverges`), concurrency, reflection, and unmodeled I/O are outside default ESC partial correctness.

## 3. Review Approval Decision

- **Decision:** **APPROVED & FROZEN FOR M1 IMPLEMENTATION**
- **Date:** 2026-12-10
