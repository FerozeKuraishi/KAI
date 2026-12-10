# ADR 0003: Verification Semantics, Exception Coverage, and Trust Boundary

- **Status:** Accepted
- **Date:** 2026-12-09
- **Milestone:** M0-01

## Context

Formal verification results are meaningful only relative to an explicit specification, execution semantics, and admissibility domain. Silent simplifications — such as equating an SMT expression hand-model with Java source verification, ignoring 32-bit overflow, ignoring vacuous preconditions, or letting unchecked exceptions satisfy a normal-return postcondition — can produce false confidence.

## Decision

1. **Violation Relation and Non-Vacuity:**
   - Every obligation is evaluated relative to admissible domain $A$, implementation or declared model semantics $T$, and approved property $P$ via $V = A \land T \land \neg P$.
   - Feasibility of $A$, modeled execution feasibility, and assertion/guard reachability must be checked; contradictory preconditions or unreachable assertions fail closed (`INCONCLUSIVE`), never `PROVEN`.
2. **Artifact Claim Separation:**
   - Z3 expression checks establish properties of the **submitted expression model** under its declared numeric sort (`math_int` vs fixed-width machine integers) — never verification of Java source code.
   - OpenJML ESC checks establish properties of **submitted Java source** against an independently hashed JML specification resolved via `--specs-path`.
3. **JML Exception Semantics (`lightweight` vs `normal_behavior`):**
   - In JML, a lightweight `requires` / `ensures` / `assignable` specification constrains *normal returns* while permitting unchecked `RuntimeException` exits unless constrained by `normal_behavior` or `signals` / `signals_only`.
   - M0 freezes the original brief §8 lightweight contract verbatim (`auth_v1_lightweight`) and pairs it with an unchecked-exception stub (`throwing_stub`) and a separately versioned `normal_behavior` contract (`auth_v1_normal_behavior`) so OpenJML's exact treatment of exceptional exits is empirically demonstrated and recorded before freezing the M1 Java capability contract.
   - Unchecked `java.lang.Error` (e.g., `OutOfMemoryError`, `StackOverflowError`) and non-termination (`diverges`) remain outside partial-correctness ESC proof claims unless separately specified and discharged; reports must disclose this scope explicitly.
4. **Fail-Closed Diagnostics and Witness Audit:**
   - Non-zero tool exits, engine warnings, skipped assertions, truncated diagnostic limits, unmapped obligation IDs, or unsupported constructs block `PROVEN` claims.
   - Counterexample witnesses for expression and SQL adapters must be concretely re-evaluated against $A(w) \land T(w) \land \neg P(w)$ before reporting `VIOLATED`.
