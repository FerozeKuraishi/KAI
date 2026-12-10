# M0-04 Review and Replay Gate Report

- **Gate Status:** **PASS** (releases `M1-01`)
- **Date:** 2026-12-10
- **Pinned Worker Image:** `rootfs-m0-v1` (`sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f`)
- **Primary Approved Contract (`auth_v1_lightweight`):** `sha256:cd2bb2a12803eadd0264a1a562682a65ba4c5796e34b2e28faf1318bfdfd838b`

## 1. Replay Verification

Both real engines executed inside the isolated Linux namespace worker (`NoNewPrivs=1`, `CapEff=0`, `--net` offline, read-only `/work/in`, `noexec` `/tmp` and `/work/scratch`, host filesystem unmounted via `pivot_root`) and were independently replayed under distinct run IDs (`run-001` and `replay-001`):

- **Z3 Expression Model Replay (`M0-02`):**
  - Command: `py -3.11 experiments/z3/run_m0_z3.py --run-id replay-001`
  - Original & Replay Input Bundle Digest: `sha256:ed636145c6e788d9789b88808ae216957646a053984addf816fceedb92d399e6`
  - Tools: CPython `3.12.8`, `z3-solver 4.13.4`
  - Evidence: `evidence/m0/z3/run-001/run_record.json`, `evidence/m0/z3/replay-001/run_record.json`
- **OpenJML Java Source ESC Replay (`M0-03`):**
  - Command: `py -3.11 experiments/openjml/run_m0_openjml.py --run-id replay-001`
  - Tools: `openjml 21.0.30`, bundled OpenJDK `21`, bundled SMT prover `z3-5.1.0`
  - Pinned ESC Options: `--esc --code-math=safe --spec-math=bigint --check-feasibility=all --esc-max-warnings=100 --counterexample --subexpressions --progress --show-skipped --show-summary --specs-path /work/in/specs`
  - Evidence: `evidence/m0/openjml/run-001/run_record.json`, `evidence/m0/openjml/replay-001/run_record.json`

All 3 Z3 cases and all 12 OpenJML ESC cases reproduced identical hashes, exit codes, diagnostics, and per-obligation verdicts across `run-001` and `replay-001`.

## 2. Case-by-Case Observations

### 2.1 Z3 Expression Model (`M0-02` — Expression Model Scope Only)

| Case | Solver Result | Verdict | Observed Evidence |
|---|---|---|---|
| Domain feasibility & `int32` range proof (`limit - reserved`) | `sat` (domain) / `unsat` (overflow) | Range-safe | `0 <= reserved <= limit <= 2147483647` implies `0 <= limit - reserved <= 2147483647`, matching 32-bit signed `int` subtraction. |
| Defective expression (`amount <= limit`) | `sat` | `VIOLATED` | Witness `{"limit": 1, "reserved": 1, "amount": 1}` validated against expression semantics. |
| Corrected expression (`amount <= limit - reserved`) | `unsat` | `PROVEN` | Verified strictly for the mathematical-integer expression model with `int32` bounds (not Java source). |
| Contradictory precondition (`0 < amount && amount <= 0`) | Domain `unsat` | `INCONCLUSIVE` | Raw violation query was `unsat`, but domain feasibility check blocked vacuous `PROVEN`. |

### 2.2 OpenJML Java Source ESC (`M0-03` — Actual Java Source Scope)

| Case | Contract Digest | Source Digest | Raw Exit | Classified Verdict | Key Evidence |
|---|---|---|---|---|---|
| `01_corrected_lightweight` | `sha256:cd2bb2a1...` | `sha256:6b21a53f...` | `0` | `AUTH-001: PROVEN` | `Method assertions are validated`, all 11 feasibility checks `OK` including `at return statement : OK`. |
| `02_defective_lightweight` | `sha256:cd2bb2a1...` | `sha256:675eac1b...` | `6` | `AUTH-001: VIOLATED` | Identical contract digest as `01`; failed `Postcondition` at `Authorization.jml:3` with witness `limit=1, reserved=1, amount=1`. |
| `03_unsupported_call` (`System.getenv`) | `sha256:cd2bb2a1...` | `sha256:6a4c28bf...` | `6` | `AUTH-001: POTENTIAL_VIOLATION` | Unconstrained environment dependency fails postcondition (`REF!val!43 != NULL` on `limit=2147483647, reserved=1, amount=2147483647`); fails closed. |
| `04_contradictory_precondition` | `sha256:56cf0d08...` | `sha256:675eac1b...` | `6` | `AUTH-001: INCONCLUSIVE` | `--check-feasibility=all` reports `INFEASIBLE` (`Summary: Infeasible: 1`). |
| `05_throwing_stub_lightweight` | `sha256:cd2bb2a1...` | `sha256:a6258709...` | `0` | `AUTH-001: INCONCLUSIVE` | Raw OpenJML exits `0` (`at throw statement : OK`), but absence of `at return statement : OK` detects unreached normal return and blocks `PROVEN`. |
| `06_throwing_stub_normal_behavior` | `sha256:c17b249f...` | `sha256:a6258709...` | `6` | `AUTH-001: VIOLATED` | `public normal_behavior` refutes unchecked exception via `ExceptionalPostcondition` (`limit=0, reserved=0, amount=1`). |
| `07_corrected_normal_behavior` | `sha256:c17b249f...` | `sha256:6b21a53f...` | `0` | `AUTH-001: PROVEN` | Discharges both normal postcondition and `signals () false`. |
| `08_two_postconditions_max100` | `sha256:908cef26...` | `sha256:675eac1b...` | `6` | `AUTH-001: VIOLATED`, `AUTH-002: INCONCLUSIVE` | `AUTH-001` (`jml:4`) fails with concrete trace; sibling `AUTH-002` (`jml:3`) kept `INCONCLUSIVE` (see §4 limitation). |
| `09_two_postconditions_max1_truncated` | `sha256:908cef26...` | `sha256:675eac1b...` | `6` | `AUTH-001: VIOLATED`, `AUTH-002: INCONCLUSIVE` | `--esc-max-warnings=1` saturated; omitted sibling obligation stays `INCONCLUSIVE`. |
| `10_overflow_unchecked_safe_math` | `sha256:d8d7023c...` | `sha256:88488a9d...` | `6` | `OVF-001: VIOLATED`, `OVF-002: INCONCLUSIVE` | `--code-math=safe` catches `ArithmeticOperationRange: overflow in int sum` at `a=2147483647, b=1` (`-2147483648 != 2147483648`). |
| `11_overflow_unchecked_java_math` | `sha256:d8d7023c...` | `sha256:88488a9d...` | `6` | `OVF-001: VIOLATED`, `OVF-002: INCONCLUSIVE` | `--code-math=java` wraps `2147483647 + 1` to `-2147483648`, violating `OVF-001`; `OVF-002` protected from ESC `assert-then-assume` false proof! |
| `12_overflow_bounded_safe_math` | `sha256:7f4d1d86...` | `sha256:88488a9d...` | `0` | `OVF-001: PROVEN`, `OVF-002: PROVEN` | `a <= 2147483647 - b` discharges overflow range and both postconditions (`Summary: Valid: 2`). |

## 3. Independent Witness Audit

Audited concrete witness $w = (\text{limit}=1, \text{reserved}=1, \text{amount}=1)$ returned by both Z3 (`M0-02`) and OpenJML ESC (`M0-03` case `02_defective_lightweight`):

1. **Precondition $A(w)$:** $0 \le 1 \land 1 \le 1 \land 0 < 1 \land 1 \le 2147483647 \implies \text{true}$.
2. **32-bit Java Arithmetic $T(w)$:**
   - Defective Java body `amount <= limit`: $1 \le 1 \implies \text{true}$.
   - Approved postcondition `amount <= limit - reserved`: $1 - 1 = 0$ (no 32-bit overflow), $1 \le 0 \implies \text{false}$.
3. **Violation Formula $A(w) \land T(w) \land \neg P(w)$:** $\text{true} \land (\text{result} = \text{true}) \land (\text{true} \neq \text{false}) \implies \text{true}$ (**Confirmed Feasible Violation**).

Audited overflow witness $w_{\text{ovf}} = (a=2147483647, b=1)$ from `10_overflow_unchecked_safe_math` / `11_overflow_unchecked_java_math`:

1. **Precondition:** $0 \le 2147483647 \land 0 \le 1 \implies \text{true}$.
2. **Java 32-bit two's-complement sum:** $(2147483647 + 1) \equiv -2147483648 \pmod{2^{32}}$.
3. **Bigint specification sum:** $2147483647 + 1 = +2147483648 \neq -2147483648$ (**Confirmed Feasible Violation**).

## 4. Mandatory Capability Limitations Recorded for M1-01 (`openjml` Java Capability)

1. **Single-VC `assert-then-assume` Sibling Assertion Rule:** In a single OpenJML ESC method proof, sequential `ensures` clauses compile into one verification condition where a failed upstream assertion is assumed true for downstream assertions (`assert E1; assume E1; assert E2`), and post-proof feasibility checks are skipped for `INVALID` methods. As empirically demonstrated in `11_overflow_unchecked_java_math`, claiming `PROVEN` from lack of a diagnostic on `OVF-002` would yield a false proof. Therefore, **the `openjml` adapter may only emit `PROVEN` for obligations in a method when the entire method achieves `Method assertions are validated` with zero failures, zero errors/warnings/skips, `exit_code == 0`, and verified normal-return feasibility**; unviolated sibling clauses in a failed method run must be reported `INCONCLUSIVE`.
2. **Exception & Normal-Return Semantics:** Lightweight JML (`requires`/`ensures`/`assignable`) permits unchecked `RuntimeException` exits unless `normal_behavior` / `signals` is specified. KAI's `openjml` adapter requires reachable normal-return feasibility (`at return statement : OK` or `at implicit return : OK`) before declaring any `ensures` obligation `PROVEN`, and recommends `public normal_behavior` when total normal-return guarantees (excluding `RuntimeException`) are intended.
3. **Unmodeled Execution Boundaries:** JVM `java.lang.Error` subclasses (`OutOfMemoryError`, `StackOverflowError`), non-termination (`diverges`), reflection, concurrency, and native I/O are outside default OpenJML ESC partial-correctness guarantees and must be explicitly disclosed in capability `limitations`.

## 5. Gate Decision

**M0 GATE PASSED.** Both real verification engines (`z3-solver 4.13.4` and `openjml 21.0.30` with `z3-5.1.0`) run reproducibly inside the digest-pinned isolated Linux worker with zero false proof claims and audited counterexamples. **`M1-01` is hereby released.**
