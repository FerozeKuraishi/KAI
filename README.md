<div align="center">

<img src="docs/assets/kai-hero.svg" width="100%" alt="KAI: The Genjutsu Breaker. AI generates. KAI verifies. A passing test suite is cracked by one counterexample and sealed with 解. Break the illusion of correctness.">

<br>

**A formal verification service for code and configuration.**<br>
Send an artifact and a specification. Get back a proof, a concrete counterexample, or an honest *"can't tell"*,<br>
with the scope and assumptions of every answer spelled out.

![status](https://img.shields.io/badge/status-pre--release-DC2626?style=for-the-badge&labelColor=09090C)
![python](https://img.shields.io/badge/python-3.12-27272A?style=for-the-badge&logo=python&logoColor=F4F4F5&labelColor=09090C)
![docker](https://img.shields.io/badge/docker-ready-27272A?style=for-the-badge&logo=docker&logoColor=F4F4F5&labelColor=09090C)
![engines](https://img.shields.io/badge/engines-Z3%20%C2%B7%20OpenJML%20%C2%B7%20OPA-27272A?style=for-the-badge&labelColor=09090C)
![false proofs](https://img.shields.io/badge/false%20proofs-0%20(self--assessed)-7F1D1D?style=for-the-badge&labelColor=09090C)
![license](https://img.shields.io/badge/license-MIT-27272A?style=for-the-badge&labelColor=09090C)

<sub>**[01 · THE ILLUSION](#why-kai)** &nbsp;//&nbsp; **[02 · THE RELEASE](#see-it-catch-a-bug)** &nbsp;//&nbsp; **[03 · THE BREAKER](#how-it-works)** &nbsp;//&nbsp; **[04 · THE SEAL](#verdicts)** &nbsp;//&nbsp; **[05 · BREAK ONE](#quick-start)** &nbsp;//&nbsp; **[THE MANUAL](#status-and-scope)** &nbsp;//&nbsp; **[解 GENESIS](GENESIS.md)**</sub>

</div>

<br>

<img src="docs/assets/kai-ch01.svg" width="100%" alt="01 // The illusion: A passing test is the illusion agreeing with itself.">

## Why KAI

AI-generated code arrives fluent and confident. The tests pass, the reviewer nods, and the diff looks like every other diff that turned out fine. *Nothing in what you see is false, but what you see isn't everything that's true.*

Tests show that code works on the inputs someone thought to try. KAI checks it against a specification for **every input the model covers**, and when the property fails, it hands back the input that breaks it.

| | |
|---|---|
| **Proof or counterexample** | Z3, OpenJML and OPA do the reasoning. Every `VIOLATED` comes with a witness, and KAI replays that witness independently before reporting it. |
| **Fails closed** | Anything outside a capability's verified boundary returns `UNSUPPORTED` or `INCONCLUSIVE`. It is never reported as `PROVEN`. |
| **Honest about scope** | Each result states what was checked, under which assumptions and bounds, and how strong the assurance is: `deductive` or `instance_validation`. |
| **Sandboxed per run** | Every verification runs in fresh Linux user, mount, network and PID namespaces, with no network and a read-only, digest-pinned toolchain. |
| **Reproducible evidence** | Reports carry hashes of the artifact, spec, input bundle and worker image, so a result can be traced back to exactly what was checked. |
| **Built for CI** | One HTTP call, and a gate script that turns the report into an exit code for your pipeline. |

<br>

<img src="docs/assets/kai-ch02.svg" width="100%" alt="02 // The release: Ask what it would take to make it fail, and then look.">

## See it catch a bug

A multi-tenant query must only return rows that belong to the caller's tenant. Here are three variants, verified through the HTTP API inside the container:

<img src="docs/assets/kai-catch.svg" width="100%" alt="Three versions of a multi-tenant query: the plain tenant filter is PROVEN; adding OR tenant_id = '' is VIOLATED with a witness; wrapping it in a CTE is UNSUPPORTED.">

<details>
<summary>The three queries as text</summary>

```sql
SELECT id FROM orders WHERE tenant_id = :t
-- PROVEN        for every caller and every row

SELECT id FROM orders WHERE tenant_id = :t OR tenant_id = ''
-- VIOLATED      witness: caller 'A' receives a row owned by tenant ''

WITH orders AS (SELECT id, tenant_id FROM other_orders)
SELECT id FROM orders WHERE tenant_id = :t
-- UNSUPPORTED   CTEs are outside the verified boundary, so KAI refuses to guess
```

</details>

The `VIOLATED` report shows the seam: the exact counterexample, already replayed against the query.

```json
{
  "status": "VIOLATED",
  "assurance": "deductive",
  "counterexamples": [{
    "input":    { "caller_tenant": "A", "bound_parameters": { "t": "A" },
                  "selected_row": { "id": 0, "tenant_id": "" } },
    "expected": { "row_tenant": "A" },
    "actual":   { "row_tenant": "" }
  }],
  "witness_validated": true,
  "reason": "Query selects row belonging to tenant '' when caller tenant is 'A'"
}
```

Full report: [evidence/docker/build-20261212/review-cases/sql_empty_string_bypass.container.json](evidence/docker/build-20261212/review-cases/sql_empty_string_bypass.container.json).

<br>

<img src="docs/assets/kai-ch03.svg" width="100%" alt="03 // The breaker stands apart: The caster cannot be the one who breaks the spell.">

## How it works

A model that grades its own code is still inside its own technique, and so is a test suite written by the same hand. KAI doesn't trust the generator, the author of the tests, or itself.

<img src="docs/assets/kai-pipeline.svg" width="100%" alt="The caster submits an artifact and a spec with POST /v1/verifications. In a sealed run with fresh namespaces, no network, a read-only rootfs and a digest-pinned toolchain, the KAI API admits the request, an engine (Z3, OpenJML, OPA, sqlglot) decides, and every counterexample is replayed. The verdict report feeds a CI gate that exits 0, 1 or 2.">

1. **Admit.** The API validates the request against the v1 contract and its size limits, then routes it to a capability.
2. **Decide.** The capability's engine runs in a fresh sandbox: new user, mount, network and PID namespaces (`unshare` + `pivot_root`), no network, and a read-only, digest-pinned toolchain.
3. **Replay.** Every counterexample is checked again, independently, before it is reported.
4. **Gate.** The report carries hashes of everything that was checked, and the CI gate turns it into an exit code.

<br>

<img src="docs/assets/kai-ch04.svg" width="100%" alt="04 // What the seal reveals: Knowing where your sight ends is also a kind of sight.">

## Verdicts

When the illusion breaks, KAI tells you only what it saw, and nothing it didn't.

<img src="docs/assets/kai-verdicts.svg" width="100%" alt="PROVEN: there was no illusion. VIOLATED: the seam is visible. CHECKED_INSTANCE: real, and only this. INCONCLUSIVE: sight ran out. UNSUPPORTED: outside its sight.">

| Verdict | Meaning |
|---|---|
| `PROVEN` | The property holds for every input within the stated scope. |
| `VIOLATED` | A concrete, independently validated counterexample exists. |
| `CHECKED_INSTANCE` | This concrete configuration, plan or policy input satisfies the rules. This is not a proof over all inputs. |
| `INCONCLUSIVE` | The engine could not decide, for example on a timeout, an unknown value or missing evidence. |
| `UNSUPPORTED` | The input is outside the capability's verified boundary, so KAI declines it instead of guessing. |

A verifier that always has an answer is just another genjutsu. A `PROVEN` that wasn't earned would be KAI casting the very illusion it exists to break, so KAI fails closed.

<br>

<img src="docs/assets/kai-ch05.svg" width="100%" alt="05 // Break one yourself: Correct is not what you accept. It is what survives being questioned.">

## Quick start

With Docker, there's nothing else to install. Build the image once; [docker/README.md](docker/README.md) lists the four pinned artifacts the build needs.

```bash
docker build --build-context kai-build="$HOME/.cache/kai-build" -t kai-verifier:dev .
docker run -d --name kai -p 127.0.0.1:8000:8000 --security-opt seccomp=unconfined kai-verifier:dev

curl -s http://127.0.0.1:8000/ready            # every capability reports ready
curl -sS -X POST http://127.0.0.1:8000/v1/verifications \
  -H 'Content-Type: application/json' \
  -d @evaluation/cases/dev_z3_01_auth_ok.json  # run a verification
```

To run without Docker on Windows 11 with WSL2, see [Prerequisites and worker images](#prerequisites-and-worker-images) and [Start the service](#start-the-service).

<br>
<img src="docs/assets/kai-divider.svg" width="100%" alt="The manual">

## Status and scope

Tickets M0-01 through M4-01 are recorded `DONE` in the `evidence/<milestone>/` handoffs. Every gate review so far was performed by an agent role; no named person has recorded an approval yet. See [Status](KAI_IMPLEMENTATION_PLAN.md#status) and [Human approval gates](KAI_IMPLEMENTATION_PLAN.md#human-approval-gates) in the plan.

The M3 corpus (46 cases: 12 development, 34 labelled held-out) was generated by the same agent that wrote the adapters, in the same commit. Treat its results (0 false proofs, 15/15 held-out defects detected, 18/18 valid witnesses) as a self-assessed development evaluation until an independently authored held-out corpus is evaluated (planned ticket M3-02).

Not supported:

- PL/SQL and PL/pgSQL (M2-06 not started)
- Symbolic Rego over unbounded inputs
- SQL `NULL`/three-valued logic, `JOIN`s, subqueries and aggregates (these fail closed as `UNSUPPORTED`)
- End-to-end ORM repository proof
- Asynchronous jobs (`202` and `GET /v1/verifications/{id}`)

## Prerequisites and worker images

KAI runs on Windows 11 with WSL2 Ubuntu. The worker isolates each job with unprivileged user namespaces (`unshare -Urmnpf --mount-proc`), no network, read-only inputs and `pivot_root`.

- Worker images live under `$HOME/.local/share/kai-worker/<image-id>` (override with `KAI_WORKER_BASE`).
- The download cache is `$HOME/.cache/kai-build` (override with `KAI_BUILD_CACHE`).
- Image pins and digests are in [worker/image-lock.json](worker/image-lock.json).

**rootfs-m0-v1** (Z3, OpenJML, SQL, configuration, Terraform). Inside WSL, run `bash worker/build_rootfs.sh`. It verifies these artifacts by SHA-256, and they must already be in the cache directory: `ubuntu-noble-oci-amd64-root.tar.gz`, `openjml-ubuntu-24.04-21.0.30.zip` and `uv-x86_64-unknown-linux-gnu.tar.gz`. Then check the setup with `python3 worker/verify_m0_setup.py`.

**rootfs-m2-v1** (Rego). Adds the OPA 1.0.0 static binary at `/opt/opa/opa` (rootfs digest `sha256:fbea381f9c3c1f97f23dfcac27dad8a171f6f06635ebdc7886e0ec3d03e85e1d`).

`worker/build_rootfs_m2.sh` builds rootfs-m2-v1 from the installed rootfs-m0-v1 in an empty staging directory. It verifies the OPA artifact (`opa_linux_amd64_static` in the build cache) against the SHA-256 from the official v1.0.0 release, now pinned in `image-lock.json`, and compares the staged image's digest with the lock. It never edits the lock or the installed image, and exits `3` on a digest mismatch. A clean build currently gives `sha256:06f7ff0c…`, not the pinned digest, because the pinned image also contains 53 `__pycache__` directories; see `evidence/m5/M5-01/README.md`. Re-pinning waits for M5-01 review.

## Install

For development: `pip install -e .[dev]`. This needs Python 3.11 or later.

| Runtime pin | Version |
|---|---|
| fastapi | 0.115.6 |
| pydantic | 2.10.3 |
| uvicorn | 0.34.0 |
| z3-solver | 4.13.4.0 |
| sqlglot | 25.34.0 |
| ruamel.yaml | 0.18.6 |
| jsonschema | 4.23.0 |

The `dev` extras add httpx, hypothesis and pytest.

## Start the service

Run this inside WSL, from the checkout directory, after installing the worker images:

```bash
bash scripts/serve.sh
```

`scripts/serve.sh` works out the checkout path from its own location. It uses the worker image's Python and packages from `KAI_WORKER_BASE` (default `~/.local/share/kai-worker`). Set `KAI_HOST` and `KAI_PORT` to change the address; the default is `127.0.0.1:8000`.

## Run in a container

The `kai-verifier` image packages the service with both worker images, so a host needs only Docker. Each verification run still uses the per-run sandbox from `worker/runner.py` inside the container. Full build, run and test instructions are in [docker/README.md](docker/README.md).

```bash
# From WSL, with the four pinned artifacts in ~/.cache/kai-build
docker build --build-context kai-build="$HOME/.cache/kai-build" -t kai-verifier:dev .
docker run -d --name kai -p 127.0.0.1:8000:8000 --security-opt seccomp=unconfined kai-verifier:dev
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/ready   # 200
```

- `--security-opt seccomp=unconfined` is required. Docker's default seccomp profile blocks `unshare`, `mount` and `pivot_root`, and `/ready` then returns 503 for every capability. Do not use `--privileged`.
- The image records the digests it built in its own `/app/worker/image-lock.json`. These do not match the repository lock yet (`rootfs-m0-v1` `sha256:3752c8a1…`, `rootfs-m2-v1` `sha256:10825327…`); re-pinning waits for M5-01 review.
- `docker compose up -d` starts the verifier on port 8000 and the [workbench](http://127.0.0.1:8080) on port 8080. After changing the UI, rebuild its image with `docker compose up -d --build kai-workbench`. See [docker-compose.yml](docker-compose.yml).
- In the workbench, open **Quick guide** for the credit approval walkthrough. Hover, focus or tap the question marks in Input and Output for help. Pick a case using the title, then select **Run verification** or press Ctrl+Enter (⌘+Enter on Mac). The workbench stores submitted requests in its local history. See the [UX handoff plan](docs/WORKBENCH_UX_PLAN.md) for follow-up work and browser checks.
- Build evidence from 2026-12-12 (98 tests passing in the container, `/ready` results) is in [evidence/docker/build-20261212/](evidence/docker/build-20261212/).

## Authentication and limits

When `KAI_API_TOKEN` is set, `/v1/capabilities` and `/v1/verifications` require `Authorization: Bearer <token>`. A missing or wrong token returns `401` with `WWW-Authenticate: Bearer`. `/health` and `/ready` are not authenticated. Set the token whenever the service listens beyond `127.0.0.1`.

| Setting | Default |
|---|---|
| `KAI_MAX_ACTIVE_WORKERS` | 2 |
| `KAI_MAX_WAITING_REQUESTS` | 4 |
| `KAI_ADMISSION_WAIT_MS` | 2000 |

These limits are fixed in code:

- Request size: 2 MiB
- Expanded bundle: 4 MiB
- Single file: 1 MiB
- Files per request: 64
- Path depth: 8
- JSON nesting depth: 32
- `Retry-After`: 5 seconds

## Endpoints (`KAI-API-V1`, `contract_version: "1.0"`)

- `POST /v1/verifications` runs a synchronous formal or concrete-instance verification inside an isolated Linux namespace worker. It returns:
  - `200`: report delivered
  - `401`: missing or invalid token
  - `413`: payload limit exceeded
  - `422`: validation or version error
  - `503` with `Retry-After`: worker admission is saturated
- `GET /v1/capabilities` lists registered capabilities, pinned engine and adapter versions, capability-scoped worker rootfs digests, assurance classes and mandatory limitations. Returns `401` for a missing or invalid token.
- `GET /health` is the liveness probe (unauthenticated).
- `GET /ready` checks, for each registered capability, that its assigned worker image starts and contains the tools that capability needs (unauthenticated). It returns `503` and lists the failing capabilities in `not_ready_capabilities` when any is missing.

## Request example

Run this from the checkout directory in WSL:

```bash
curl -sS -X POST http://127.0.0.1:8000/v1/verifications \
  -H 'Content-Type: application/json' \
  -d @evaluation/cases/dev_z3_01_auth_ok.json
```

The request file submits an `int32` expression model (`artifact.kind: z3_expression`) and a `z3_typed_v1` specification with preconditions and one obligation, `OB-1`. It asks for the `z3` engine with a 15-second timeout, under `contract_version: "1.0"`.

The report below is abbreviated, with fields omitted. It comes from the M1 release run ([m1_release_evidence.json](evidence/m1/release/m1_release_evidence.json)) and is for an OpenJML case, not the request above:

```json
{
  "verification_id": "kai-c2c51ce2e39d",
  "contract_version": "1.0",
  "overall_status": "PROVEN",
  "summary": {"requested": 1, "proven": 1, "violated": 0, "potential_violation": 0,
              "bounded_verified": 0, "checked_instance": 0, "inconclusive": 0,
              "unsupported": 0, "error": 0},
  "results": [{
    "id": "AUTH-001",
    "status": "PROVEN",
    "assurance": "deductive",
    "verified_artifact": "java_source",
    "scope": "Java source Authorization.approve under JML auth_v1_lightweight (code-math=safe, spec-math=bigint, check-feasibility=all)",
    "counterexamples": [],
    "counterexample_coverage": "none",
    "reason": "Discharged by OpenJML ESC (Authorization.jml:3) with feasible precondition and reachable normal return"
  }],
  "all_requested_properties_proven": true,
  "all_supplied_test_obligations_proven": null,
  "ordinary_test_suite_executed": false,
  "evidence": {
    "artifact_hash": "sha256:ca19f2bbc3bee471fb465dde19e2bfa0ffe3f5b6e54a83d30ffb08efbd7e62b8",
    "spec_hash": "sha256:cd2bb2a12803eadd0264a1a562682a65ba4c5796e34b2e28faf1318bfdfd838b"
  }
}
```

## Registered capabilities and verified boundaries (M1–M4 release)

| Capability ID | Artifact / Spec | Engine (Worker Image) | Assurance Class | Explicit Boundaries |
|---|---|---|---|---|
| `z3_constraints` | `z3_expression` / `z3_typed_v1` | `z3-solver 4.13.4` (`rootfs-m0-v1`) | `deductive` | Verifies strictly the typed expression model (`math_int`, `int32` checked/wrap32, `bool`), never programming-language source code. Independent witness audit enforced. |
| `openjml` | `java` / `jml` | `openjml 21.0.30` + `z3-5.1.0` (`rootfs-m0-v1`) | `deductive` | Deterministic Java 21 methods with external `.jml` specs (`code-math=safe`, `spec-math=bigint`, `check-feasibility=all`). Proof evidence must come from exactly one completed proof block for the entrypoint (`Class.method`, or `Class.method(int,int)` for overloads); a missing or ambiguous target returns `INCONCLUSIVE`. Single-VC sibling-assertion rule, normal-return feasibility check, and JVM `Error`/termination exclusions apply. |
| `sql` | `sql` / `sql_isolation_v1` | `sqlglot 25.34.0` + `z3-solver 4.13.4` (`rootfs-m0-v1`) | `deductive` | Single-table `SELECT` `WHERE` row-selection predicates over non-null columns, including empty strings (`AND`/`OR`/`NOT` precedence, comparisons, `IN`). `NULL`/3VL, CTEs, `JOIN`s, subqueries, aggregates and any other `SELECT` clause outside `WHERE`/`ORDER BY`/`LIMIT`/`OFFSET` fail closed (`UNSUPPORTED`). |
| `orm_capture` | `orm_capture` / `orm_binding_v1` | Reuses `sql` Z3 engine (`rootfs-m0-v1`) | `deductive` | Verifies captured emitted SQL + bound parameters under verified caller identity provenance (`missing provenance -> INCONCLUSIVE`). Covers the captured query path only, not uncaptured ORM repository branches. |
| `configuration` | `configuration` / `config_rules_v1` | `ruamel.yaml 0.18.6` (YAML 1.2) + `jsonschema 4.23.0` (`rootfs-m0-v1`) | `instance_validation` | Concrete JSON and YAML 1.2 instance check (`CHECKED_INSTANCE`) rejecting duplicate keys, anchors/aliases, merge keys, custom tags, and excessive nesting; unknown placeholders return `INCONCLUSIVE`. |
| `terraform` | `terraform` / `tf_ingress_v1` | Plan JSON evaluator (`rootfs-m0-v1`) | `instance_validation` | Offline resolved Terraform plan JSON check for public database ingress (`0.0.0.0/0`, `::/0`, `publicly_accessible=true`). Accompanying HCL is hashed context only; `after_unknown` controlling fields return `INCONCLUSIVE`. |
| `rego` | `rego` / `rego_equiv_v1` | `OPA 1.0.0` `check` + `eval` (`rootfs-m2-v1`) | `instance_validation` | Concrete single-input OPA evaluation comparing candidate policy against approved decision/policy. Undefined Rego outcomes return `INCONCLUSIVE` unless `undefined_interpretation` is modeled. |

## CI gate

```bash
python3 ci/kai_ci_gate.py \
  --url http://127.0.0.1:8000 \
  --policy strict_deductive \
  --request evaluation/cases/dev_oj_01_auth_ok.json
```

| Option | Meaning |
|---|---|
| `--url` | Service URL; defaults to `KAI_API_URL`, then `http://127.0.0.1:8000` |
| `--token` | Bearer token; defaults to `KAI_API_TOKEN` |
| `--policy` | `strict_deductive` (default) or `allow_concrete_instance` |
| `--timeout-sec` | Request timeout; default 35 |

| Exit code | Meaning |
|---|---|
| `0` | Policy satisfied |
| `1` | Policy not satisfied: a violation, a partial report, or an assurance class the policy doesn't allow |
| `2` | Transport error or timeout |

The workflow [ci/github-actions-kai-gate.yml](ci/github-actions-kai-gate.yml) calls an existing KAI service. Set its URL in the repository variable `KAI_API_URL` and the token in the secret `KAI_API_TOKEN`. The workflow fails with an error if the URL is unset or the service is not ready. It does not start KAI on a GitHub-hosted runner, because the pinned worker images and unprivileged user namespaces are not available there.

## Replay and tests

### Windows host (PowerShell, from the project root)

These launch the worker inside WSL.

- M0 toolchain replays:
  - `py -3.11 experiments/z3/run_m0_z3.py --run-id replay-001`
  - `py -3.11 experiments/openjml/run_m0_openjml.py --run-id replay-001`

### WSL (from the checkout directory)

`scripts/run_python.sh` runs any script or `-m` module with the worker image's Python, `PYTHONPATH` and `PYTHONDONTWRITEBYTECODE=1`, from any checkout path.

- M0 toolchain replays: `bash scripts/run_python.sh experiments/z3/run_m0_z3.py --run-id <new-run-id>` (and `experiments/openjml/run_m0_openjml.py`)
- M1 HTTP release gate: `bash scripts/run_python.sh scripts/run_m1_release_gate.py`
- M3 corpus evaluation (46 cases; self-assessed, see Status): `bash scripts/run_python.sh evaluation/run_evaluation.py --run-id <new-run-id>`. It checks the frozen manifest and every request hash before running, and writes to `evidence/m3/runs/<run-id>/` without changing the corpus or the historical M3 reports.
- M4 live CI gate check: `bash scripts/run_python.sh scripts/verify_m4_live_ci.py`
- Test suite (122 tests): `bash scripts/run_python.sh -m pytest tests/`. Without `PYTHONDONTWRITEBYTECODE=1`, running with `opt/pylibs` on `PYTHONPATH` writes `__pycache__` files into the worker image and changes its digest.

## Repository layout

- `src/kai_verifier/`: API, shared core and `adapters/`
- `worker/`: isolated runner, rootfs build, bundle hashing, image lock
- `docker/`: container image build script, Python constraints and run guide (with `Dockerfile` at the root)
- `fixtures/`: M0 authorization fixtures
- `experiments/`: M0 Z3 and OpenJML experiments
- `evaluation/`: frozen corpus and evaluator
- `ci/`: CI gate CLI and workflow example
- `scripts/`: `serve.sh`, `run_python.sh`, release gates, live CI checks, and the optional [model_dispatch.py](scripts/model_dispatch.py), which sends drafting packets to any model: a local server (Ollama, or an OpenAI-compatible server such as LM Studio, vLLM or llama.cpp), a command-line model, or a cloud API (Anthropic, Gemini, OpenAI). `--prepare-only` writes the prompts without calling a model. Replies are `PROPOSED` drafts only and never decide a verification result. `ollama_dispatch.py` remains as a wrapper for existing packets.
- `tests/`
- `docs/`: ADRs and contracts
- `evidence/`: handoffs and raw run records per milestone

## Documentation

- [Genesis](GENESIS.md): why the project is called KAI, and the creed behind it
- [Implementation plan](KAI_IMPLEMENTATION_PLAN.md): status, approval gates, tickets
- [Project identity](KAI_PROJECT_IDENTITY.md)
- [Technical brief (v0.4)](FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md): the file keeps its pre-rename name; its title reads KAI
- ADRs:
  - [0001 project identity and naming](docs/adr/0001-project-identity-and-naming.md)
  - [0002 isolation runtime and worker boundary](docs/adr/0002-isolation-runtime-and-worker-boundary.md)
  - [0003 verification semantics and trust boundary](docs/adr/0003-verification-semantics-and-trust-boundary.md)
- Contracts:
  - [API v1](docs/contracts/api-v1.md)
  - [Capabilities v1](docs/contracts/capabilities-v1.md)
  - [Bundle hashing](docs/contracts/bundle-hashing.md)
- Evidence:
  - [M0 review](evidence/m0/review.md)
  - [M3 evaluation report](evidence/m3/evaluation_report.md)

## License

KAI is released under the [MIT License](LICENSE).

The worker images bundle third-party tools under their own licenses, including Z3, OpenJML, OPA and the pinned Python packages. Those licenses apply to the tools themselves. The README art in [docs/assets/](docs/assets/) is generated by [build_art.py](docs/assets/build_art.py) and embeds subsets of Oswald, JetBrains Mono, Inter and Noto Serif JP, all under the SIL Open Font License.

<br>
<img src="docs/assets/kai-creed.svg" width="100%" alt="The creed. Every illusion is built from what you already believe. A passing test is the illusion agreeing with itself. Correct is not what you accept; it is what survives being questioned. The caster cannot be the one who breaks the spell. Show the seam, or say you could not find it; never pretend there was none. Knowing where your sight ends is also a kind of sight. AI generates. KAI verifies.">

<div align="center">

**[解 &nbsp;Read the Genesis →](GENESIS.md)**

</div>
