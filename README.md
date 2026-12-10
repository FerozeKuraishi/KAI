# KAI — Formal Verification Engine

> **KAI — Formal Verification Engine**
>
> AI generates. KAI verifies.
>
> KAI is an independent, API-first verification service that uses formal reasoning to establish specified properties of software and configuration artifacts or expose counterexamples. It reports the scope, assumptions and limitations of every result, separating proven, violated and inconclusive obligations.

*Break the illusion of correctness.*

---

## Local Service Start (One Command)

Inside WSL2 Ubuntu (where the digest-pinned `rootfs-m0-v1` isolated worker rootfs is installed):

```bash
PYTHONPATH="$HOME/.local/share/kai-worker/rootfs-m0-v1/opt/pylibs:/mnt/e/KAI/src:/mnt/e/KAI" \
  "$HOME/.local/share/kai-worker/rootfs-m0-v1/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12" \
  -m uvicorn kai_verifier.api:app --host 127.0.0.1 --port 8000
```

When exposing beyond `127.0.0.1`, set `KAI_API_TOKEN` so all `/v1/*` routes enforce `Authorization: Bearer <token>`.

## Endpoints

- `POST /v1/verifications` — synchronous formal/instance verification in an isolated Linux worker (`200` report delivered, `413` payload limit, `422` malformed request, `503` with `Retry-After` on worker admission saturation).
- `GET /v1/capabilities` — registered capabilities, pinned engine/adapter versions, worker rootfs digests, assurance classes, and mandatory limitations.
- `GET /health` — service liveness check.
- `GET /ready` — isolated worker rootfs and verification engine readiness check.

## Request Example (`openjml` Java ESC)

```json
{
  "contract_version": "1.0",
  "artifact": {
    "kind": "java",
    "entrypoint": "Authorization.approve",
    "files": [
      {
        "path": "Authorization.java",
        "content": "public class Authorization {\n    public static boolean approve(int limit, int reserved, int amount) {\n        return amount <= limit - reserved;\n    }\n}\n"
      }
    ]
  },
  "specification": {
    "id": "auth_v1_lightweight",
    "format": "jml",
    "supplied_by": "independent-spec-owner",
    "files": [
      {
        "path": "Authorization.jml",
        "content": "public class Authorization {\n    //@ requires 0 <= reserved && reserved <= limit && 0 < amount;\n    //@ ensures \\result == (amount <= limit - reserved);\n    //@ assignable \\nothing;\n    public static boolean approve(int limit, int reserved, int amount);\n}\n"
      }
    ]
  },
  "obligations": [
    {
      "id": "AUTH-001",
      "description": "Approval iff amount <= limit - reserved",
      "locator": {"file": "Authorization.jml", "line": 3, "clause_kind": "ensures"}
    }
  ],
  "scope": {"entrypoint": "Authorization.approve"},
  "options": {"engine": "openjml", "timeout_ms": 30000}
}
```

## Supported Capabilities & Boundaries (M1 Release)

| Capability ID | Artifact / Spec | Engine (Worker Digest) | Assurance Class | Explicit Boundaries |
|---|---|---|---|---|
| `z3_constraints` | `z3_expression` / `z3_typed_v1` | `z3-solver 4.13.4` (`rootfs-m0-v1`) | `deductive` | Verifies the typed expression model (`math_int`, `int32` checked/wrap32, `bool`) only — never programming language source code. Concrete witness audit enforced. |
| `openjml` | `java` / `jml` | `openjml 21.0.30` + `z3-5.1.0` (`rootfs-m0-v1`) | `deductive` | Deterministic Java 21 methods with external `.jml` specs (`code-math=safe`, `spec-math=bigint`, `check-feasibility=all`). Single-VC sibling-assertion rule, normal-return feasibility check, and JVM `Error`/termination exclusions apply. |

## Replay & Verification Commands

- M0 toolchain & replay:
  - `py -3.11 experiments/z3/run_m0_z3.py --run-id replay-001`
  - `py -3.11 experiments/openjml/run_m0_openjml.py --run-id replay-001`
- M1 HTTP release gate & test suite (inside WSL2):
  - `python3.12 -m pytest tests/ -v`
  - `python3.12 scripts/run_m1_release_gate.py`
