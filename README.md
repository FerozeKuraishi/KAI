# KAI — Formal Verification Engine

> **KAI — Formal Verification Engine**
>
> AI generates. KAI verifies.
>
> KAI is an independent, API-first verification service that uses formal reasoning to establish specified properties of software and configuration artifacts or expose counterexamples. It reports the scope, assumptions and limitations of every result, separating proven, violated and inconclusive obligations.

*Break the illusion of correctness.*

---

## Local Service Start (One Command)

Inside WSL2 Ubuntu (where the digest-pinned `rootfs-m0-v1` and `rootfs-m2-v1` isolated worker images are installed):

```bash
PYTHONPATH="$HOME/.local/share/kai-worker/rootfs-m0-v1/opt/pylibs:/mnt/e/KAI/src:/mnt/e/KAI" \
  "$HOME/.local/share/kai-worker/rootfs-m0-v1/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12" \
  -m uvicorn kai_verifier.api:app --host 127.0.0.1 --port 8000
```

When exposing beyond `127.0.0.1`, set `KAI_API_TOKEN` so all `/v1/*` routes enforce `Authorization: Bearer <token>`.

## Endpoints (`KAI-API-V1`, `contract_version: "1.0"`)

- `POST /v1/verifications` — synchronous formal or concrete-instance verification inside an isolated Linux namespace worker (`200` report delivered, `413` payload limit, `422` validation/version error, `503` with `Retry-After` on worker admission saturation).
- `GET /v1/capabilities` — registered capabilities, pinned engine/adapter versions, capability-scoped worker rootfs digests, assurance classes, and mandatory limitations.
- `GET /health` — liveness probe.
- `GET /ready` — isolated worker rootfs and verification engine readiness probe.

## Registered Capabilities & Verified Boundaries (M1–M4 Release)

| Capability ID | Artifact / Spec | Engine (Worker Image) | Assurance Class | Explicit Boundaries |
|---|---|---|---|---|
| `z3_constraints` | `z3_expression` / `z3_typed_v1` | `z3-solver 4.13.4` (`rootfs-m0-v1`) | `deductive` | Verifies strictly the typed expression model (`math_int`, `int32` checked/wrap32, `bool`), never programming-language source code. Independent witness audit enforced. |
| `openjml` | `java` / `jml` | `openjml 21.0.30` + `z3-5.1.0` (`rootfs-m0-v1`) | `deductive` | Deterministic Java 21 methods with external `.jml` specs (`code-math=safe`, `spec-math=bigint`, `check-feasibility=all`). Single-VC sibling-assertion rule, normal-return feasibility check, and JVM `Error`/termination exclusions apply. |
| `sql` | `sql` / `sql_isolation_v1` | `sqlglot 25.34.0` + `z3-solver 4.13.4` (`rootfs-m0-v1`) | `deductive` | Single-table `SELECT` `WHERE` row-selection predicates over non-null columns (`AND`/`OR`/`NOT` precedence, comparisons, `IN`). `NULL`/3VL, `JOIN`s, subqueries, and aggregates fail closed (`UNSUPPORTED`). |
| `orm_capture` | `orm_capture` / `orm_binding_v1` | Reuses `sql` Z3 engine (`rootfs-m0-v1`) | `deductive` | Verifies captured emitted SQL + bound parameters under verified caller identity provenance (`missing provenance -> INCONCLUSIVE`). Covers the captured query path only, not uncaptured ORM repository branches. |
| `configuration` | `configuration` / `config_rules_v1` | `ruamel.yaml 0.18.6` (YAML 1.2) + `jsonschema 4.23.0` (`rootfs-m0-v1`) | `instance_validation` | Concrete JSON and YAML 1.2 instance check (`CHECKED_INSTANCE`) rejecting duplicate keys, anchors/aliases, merge keys, custom tags, and excessive nesting; unknown placeholders return `INCONCLUSIVE`. |
| `terraform` | `terraform` / `tf_ingress_v1` | Plan JSON evaluator (`rootfs-m0-v1`) | `instance_validation` | Offline resolved Terraform plan JSON check for public database ingress (`0.0.0.0/0`, `::/0`, `publicly_accessible=true`). Accompanying HCL is hashed context only; `after_unknown` controlling fields return `INCONCLUSIVE`. |
| `rego` | `rego` / `rego_equiv_v1` | `OPA 1.0.0` `check` + `eval` (`rootfs-m2-v1`) | `instance_validation` | Concrete single-input OPA evaluation comparing candidate policy against approved decision/policy. Undefined Rego outcomes return `INCONCLUSIVE` unless `undefined_interpretation` is modeled. |

## CI Gate Usage (`M4-01`)

```bash
python3 ci/kai_ci_gate.py \
  --url http://127.0.0.1:8000 \
  --policy strict_deductive \
  --request evaluation/cases/dev_oj_01_auth_ok.json
```

See `ci/github-actions-kai-gate.yml` for a complete GitHub Actions pipeline example.

## End-to-End Replay Commands

- **M0 Toolchain Replays:**
  - `py -3.11 experiments/z3/run_m0_z3.py --run-id replay-001`
  - `py -3.11 experiments/openjml/run_m0_openjml.py --run-id replay-001`
- **M1 HTTP Release Gate:**
  - `python3.12 scripts/run_m1_release_gate.py`
- **M3 Frozen 46-Case Corpus Evaluation (34 Held-Out + 12 Dev):**
  - `python3.12 evaluation/run_evaluation.py`
- **Full M1–M4 Verification Test Suite:**
  - `python3.12 -m pytest tests/ -v`
