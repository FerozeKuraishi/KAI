# KAI Verification API Contract (`KAI-API-V1`)

- **Contract Version:** `1.0.0` (`KAI-API-V1`)
- **Review Status:** **APPROVED & FROZEN (M1-01)**
- **Reviewed Against:** `evidence/m0/review.md`, `docs/contracts/bundle-hashing.md`, `FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md` §§3, 5–7

> **Note:** All JSON payloads in this specification are **illustrative schema examples**, not verification claims.

---

## 1. Endpoints

| Method & Path | Purpose | Success HTTP Status |
|---|---|---|
| `POST /v1/verifications` | Synchronously verify an immutable artifact & specification bundle inside an isolated worker | `200 OK` (report delivered, including delivered non-passes such as `VIOLATED`, `INCONCLUSIVE`, `UNSUPPORTED`, or verification-time `ERROR`) |
| `GET /v1/capabilities` | Return currently registered, empirically verified adapter capabilities and digests | `200 OK` |
| `GET /health` | Process liveness probe (does not invoke verification workers) | `200 OK` |
| `GET /ready` | Engine readiness probe (verifies pinned worker rootfs digest and registered engine availability) | `200 OK` when ready; `503 Service Unavailable` when worker rootfs or required engine is missing |

Authentication: Localhost (`127.0.0.1` / `::1`) runs unauthenticated by default for local IDE/CI use; when `KAI_API_TOKEN` is set (mandatory whenever bound beyond localhost), requests to `/v1/*` must present `Authorization: Bearer <token>` (`401 Unauthorized` otherwise).

---

## 2. Admission, Payload, and Path Limits

Enforced **before** starting an isolated worker:

| Limit | Configured M1 Default | HTTP Response on Breach |
|---|---|---|
| `max_request_bytes` | `2,097,152` (2 MiB raw HTTP body) | `413 Payload Too Large` |
| `max_expanded_bundle_bytes` | `4,194,304` (4 MiB total across artifact + spec files) | `413 Payload Too Large` |
| `max_single_file_bytes` | `1,048,576` (1 MiB per file) | `413 Payload Too Large` |
| `max_file_count` | `64` files per bundle | `422 Unprocessable Entity` |
| `max_path_depth` | `8` POSIX path segments | `422 Unprocessable Entity` |
| `max_json_nesting_depth` | `32` levels | `422 Unprocessable Entity` |
| `max_active_workers` | `2` concurrent isolated workers (sized to 768 MiB JVM heap + OS overhead) | — |
| `max_waiting_requests` | `4` queued requests (`admission_wait_timeout_ms = 2000`) | `503 Service Unavailable` with `Retry-After: 5` header |

Validation errors that reject malformed requests before execution (`422 Unprocessable Entity`):
- `obligations` is empty (`[]`).
- Any obligation `id` is empty/whitespace or duplicated within `obligations`.
- Any file path violates `KAI-BUNDLE-V1` (`docs/contracts/bundle-hashing.md`: traversal `..`, leading/trailing `/`, `\`, NUL byte, exact duplicate, NFC collision, or case-insensitive collision).
- `timeout_ms` outside `[500, 120000]` or `max_counterexamples_per_obligation` outside `[1, 10]`.
- The selected adapter cannot accept the bundle (`error: "adapter_validation_error"`): wrong `artifact.kind` or `specification.format`, or an embedded JSON document that is malformed or lacks required top-level keys. Two engines report malformed embedded JSON in a `200` report with `status: "ERROR"` instead: `z3` for its model and specification, and `terraform_plan` for the plan file.

---

## 3. Request Schema (`POST /v1/verifications`)

```json
{
  "contract_version": "1.0",
  "artifact": {
    "kind": "java | z3_expression | sql | configuration | terraform | rego | orm_capture",
    "entrypoint": "Authorization.approve",
    "files": [
      {"path": "Authorization.java", "content": "public class Authorization { ... }"}
    ]
  },
  "specification": {
    "id": "AUTH-v1",
    "format": "jml | z3_typed_v1 | sql_isolation_v1 | config_rules_v1 | tf_ingress_v1 | rego_equiv_v1 | orm_binding_v1",
    "supplied_by": "independent-spec-owner",
    "files": [
      {"path": "Authorization.jml", "content": "public class Authorization { ... }"}
    ]
  },
  "obligations": [
    {
      "id": "AUTH-001",
      "description": "Approval iff amount is within available credit",
      "locator": {
        "file": "Authorization.jml",
        "line": 3,
        "clause_kind": "ensures"
      }
    }
  ],
  "scope": {
    "entrypoint": "Authorization.approve",
    "formal_assumptions": [],
    "descriptive_assumptions": ["Inputs represent single-request credit state"],
    "requires_unformalized_assumptions": false,
    "unverified_dependencies": [],
    "test_manifest": null
  },
  "options": {
    "engine": "openjml",
    "timeout_ms": 30000,
    "max_counterexamples_per_obligation": 1
  }
}
```

### 3.1 Assumption Separation
- `formal_assumptions`: Executable typed constraints understood by the target adapter and included in $A(x)$ and provenance hashes.
- `descriptive_assumptions`: Human documentation only — **never** interpreted as executable constraints. If `requires_unformalized_assumptions` is `true` (or `unverified_dependencies` is non-empty), `all_requested_properties_proven` is forced `false` and universal `PROVEN` obligations are downgraded to `INCONCLUSIVE` when their proof relies on unmodeled dependencies.

### 3.2 Restricted Typed Expression Format (`z3_typed_v1`)
For `artifact.kind == "z3_expression"` and `specification.format == "z3_typed_v1"`, the JSON model declares:
- **Variables:** `[{"name": "limit", "type": "math_int | int32 | bool"}]`
  - `math_int`: unbounded mathematical integers ($\mathbb{Z}$).
  - `int32`: signed 32-bit two's-complement machine integers ($[-2^{31}, 2^{31}-1]$). Every variable is constrained to $[-2147483648, 2147483647]$ and arithmetic operations specify `"overflow_mode": "checked"` (generating explicit range-safety sub-obligations; overflow -> violation/non-pass) or `"wrap32"` (32-bit `BitVec(32)` two's-complement semantics). Any undeclared numeric type (`float`, `int64` until implemented, etc.) is rejected as `UNSUPPORTED`.
  - `bool`: Boolean sort.
- **Allowed AST Operators:**
  - Arithmetic: `add`, `sub`, `mul`, `neg` (no division/modulo until zero-division semantics are declared).
  - Comparisons: `eq`, `ne`, `lt`, `le`, `gt`, `ge`.
  - Boolean: `and`, `or`, `not`, `implies`, `iff`, `ite`.
  - Terminals: `{"var": "<name>"}`, `{"const": <int|bool>}`.
- **Obligations:** Each obligation maps `id` to a named assertion `{ "guard": <optional bool AST>, "expected": <AST>, "actual_var_or_expr": <AST> }`.
- **Independent Witness Validation:** Before reporting `VIOLATED`, a separate pure-Python concrete evaluator checks $A(w) \land T(w) \land \neg P(w)$ on the solver's candidate witness $w$. Any disagreement between Z3 and the concrete evaluator produces `ERROR` (never a false `VIOLATED`).

### 3.3 Tested JML Layout (`jml`)
For `artifact.kind == "java"` and `specification.format == "jml"`:
- Artifact Java sources stage into `/work/in/src/<path>`; JML specification files stage into `/work/in/specs/<path>` untouched (preserving exact `KAI-BUNDLE-V1` hashes).
- Each obligation `id` must provide a `locator` (`{file, line, clause_kind}` where `clause_kind` is `ensures`, `normal_behavior`, or `assignable`) verified to match an actual JML clause at that 1-based line in `specification.files`. An obligation without a valid locator returns `UNSUPPORTED`.

---

## 4. Verdict Semantics, Precedence Lattice, and Release Flags

### 4.1 Per-Obligation Verdicts
`PROVEN`, `VIOLATED`, `POTENTIAL_VIOLATION`, `BOUNDED_VERIFIED`, `CHECKED_INSTANCE`, `INCONCLUSIVE`, `UNSUPPORTED`, `ERROR` (per `KAI_IMPLEMENTATION_PLAN.md` M1-01 table).

### 4.2 Deterministic `overall_status` Precedence
For any delivered non-empty result list (after downgrading any nominal proof with unmet evidence/warning/dependency requirements to `INCONCLUSIVE`), `overall_status` is the highest-priority status present in:

```text
VIOLATED > ERROR > POTENTIAL_VIOLATION > UNSUPPORTED > INCONCLUSIVE > CHECKED_INSTANCE > BOUNDED_VERIFIED > PROVEN
```

Defensively, if an internal adapter bug ever returned zero results, `overall_status` becomes `ERROR` with all proof flags `false`.

### 4.3 Release Gate Flags
- `all_requested_properties_proven` (`bool`): `true` **iff** `len(results) > 0`, every requested obligation has `status == "PROVEN"` and `assurance == "deductive"`, admissibility & non-vacuity passed, zero engine warnings occurred, `requires_unformalized_assumptions == false`, and `unverified_dependencies == []`. Mixed `PROVEN` + `BOUNDED_VERIFIED` or `CHECKED_INSTANCE` always yields `false`.
- `all_supplied_test_obligations_proven` (`bool | null`): `null` when `scope.test_manifest` is `null`/absent; `true` **iff** `test_manifest` is present, marked `complete_and_faithful == true`, every `manifest.obligation_ids` entry is included in `obligations`, and every one achieved `PROVEN`; `false` otherwise.
- `ordinary_test_suite_executed` (`bool`): Always `false` for KAI formal/instance verification runs.

---

## 5. Reviewed Illustrative Request & Report Examples

### 5.1 Example A — Universal Deductive Success (`PROVEN`, absent test manifest -> `null`)
*(Illustrative)*
```json
{
  "verification_id": "verif-illustrative-success",
  "contract_version": "1.0",
  "overall_status": "PROVEN",
  "summary": {
    "requested": 1,
    "proven": 1,
    "violated": 0,
    "potential_violation": 0,
    "bounded_verified": 0,
    "checked_instance": 0,
    "inconclusive": 0,
    "unsupported": 0,
    "error": 0
  },
  "results": [
    {
      "id": "AUTH-001",
      "status": "PROVEN",
      "assurance": "deductive",
      "verified_artifact": "java_source",
      "scope": "Authorization.approve under auth_v1_lightweight with reachable normal return",
      "locator": {"file": "Authorization.jml", "line": 3, "clause_kind": "ensures"},
      "counterexamples": [],
      "counterexample_coverage": "none",
      "witness_validated": null,
      "reason": "Discharged by OpenJML 21.0.30 ESC with feasible precondition and reachable normal return"
    }
  ],
  "all_requested_properties_proven": true,
  "all_supplied_test_obligations_proven": null,
  "ordinary_test_suite_executed": false,
  "evidence": {
    "artifact_hash": "sha256:6b21a53f...",
    "spec_hash": "sha256:cd2bb2a1...",
    "engine": "openjml",
    "engine_version": "openjml 21.0.30 (z3-5.1.0)",
    "adapter_version": "0.1.0",
    "worker_image_id": "rootfs-m0-v1",
    "worker_rootfs_digest": "sha256:1311f7ae...",
    "entrypoint": "Authorization.approve",
    "formal_assumptions": [],
    "descriptive_assumptions": [],
    "bounds": null,
    "unverified_dependencies": [],
    "queue_wait_ms": 1,
    "elapsed_ms": 2700,
    "raw_exit_code": 0,
    "warnings": [],
    "stdout_excerpt": "Completed proving methods in Authorization...",
    "stderr_excerpt": ""
  },
  "limitations": [
    "Lightweight JML constrains normal returns; JVM Error subclasses and non-termination are outside default ESC partial correctness."
  ]
}
```

### 5.2 Example B — Confirmed Violation Mixed with Timeout (`VIOLATED` takes precedence)
*(Illustrative)*
- Obligations: `OB-1` -> `VIOLATED` (confirmed counterexample), `OB-2` -> `INCONCLUSIVE` (`reason: "Solver exceeded timeout_ms=1000"`).
- Aggregation: `overall_status: "VIOLATED"`, `summary: {"requested": 2, "violated": 1, "inconclusive": 1, ...}`, `all_requested_properties_proven: false`.

### 5.3 Example C — Skipped Assertion or Warning on Exit Code `0`
*(Illustrative)*
- Tool exits `0` with `Skipping proof attempt` or `warning:`.
- Normalization downgrades nominal pass to `status: "INCONCLUSIVE"`, `overall_status: "INCONCLUSIVE"`, `all_requested_properties_proven: false`.

### 5.4 Example D — Zero Obligations (`obligations: []`) or Duplicate IDs
*(Illustrative)*
- Rejected before worker execution with HTTP `422 Unprocessable Entity`:
```json
{
  "error": "validation_error",
  "detail": "obligations must contain at least one unique obligation ID"
}
```

### 5.5 Example E — Missing or Unregistered Engine
*(Illustrative)*
- Unknown `options.engine` value -> HTTP `422` if not in schema enum, or delivered HTTP `200` report with per-obligation `status: "UNSUPPORTED"` / `"ERROR"` (when registered engine binary fails readiness inside worker) and `overall_status: "ERROR"`, `all_requested_properties_proven: false`.

---

## 6. M1-01 Interface Review Decision

- **Decision:** **APPROVED & FROZEN FOR M1 IMPLEMENTATION**
- **Reviewer:** KAI Integration & Interface Owner
- **Date:** 2026-12-10
- **Gate Note:** Releases `M1-02` (`src/kai_verifier/` shared contract and worker boundary).
