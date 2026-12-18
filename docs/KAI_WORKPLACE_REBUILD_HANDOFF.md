# KAI workplace rebuild and iteration handoff

Prepared 2026-12-16 from repository commit `c32acd5` (code and dependency pins unchanged since `c184c8a`). This is a self-contained functional rebuild brief for a team that may have no public download access. It describes the product contract, the dependencies to check **before coding**, a build order, and acceptance checks. A document cannot supply the third-party binaries or reproduce the original source byte for byte.

## 1. Current answer and intended outcome

**KAI has not been converted out of Python.** The HTTP API, verification core, isolated worker, seven adapters, CI gate, and optional workbench server are Python. The browser page is plain HTML/CSS/JavaScript. Java appears as input to the verifier and in fixtures; it is not the service implementation. The current Python package requires Python 3.11 or newer, while the reference worker image uses CPython 3.12.8.

KAI accepts an artifact, an independently supplied specification, named obligations, and explicit assumptions. It returns a proof within a stated model, a replayed counterexample, a concrete instance check, or an honest non-answer. The primary product is a headless HTTP service; the workbench is an optional client. A local or cloud AI model may help draft code but never decides a verification result.

If a workplace runtime other than Python is required, treat that as a **new port**. Preserve the API and verdict semantics below, and rerun all acceptance checks. Changing the service language does not remove the need for Z3/OpenJML/OPA or an equivalent verified engine for the corresponding capabilities.

## 2. Dependency gate: complete this before the build

Choose a route first: the reference Docker image contains its own Python and packages, while native Linux/WSL development uses an installed Python. Both routes need the source or a reimplementation, approved tool artifacts, and a Linux worker environment. Record **Available / Approved source / Missing / Blocked by policy** for every applicable row. These checks install or download nothing. “Available” means the command actually runs, not merely that an executable name exists.

| Check | Required for | No-download test and pass condition | If unavailable |
| --- | --- | --- | --- |
| Approved source access | Exact source build | Confirm the repository can be transferred or reached through an approved internal Git service. A document-only rebuild is a reimplementation. | Use this brief as the specification and create new source internally. |
| Python 3.11+ and `pip` on the host | Native development route only; **not** needed on the Docker host | Windows: `py -0p`, then run `py -3.12 --version` or `py -3.11 --version` for an interpreter actually listed, and its `-m pip --version`. Linux: `python3 --version` and `python3 -m pip --version`. Verify a real interpreter, not an app-store shim. | Use the Docker route with its embedded Python, port to an approved runtime, or ask for an approved host Python distribution. |
| Pinned host Python packages and build tools | Native development/tests only; Docker builds its own set | Use the compatible interpreter above with `-m pip list --format=freeze`; compare with section 4. For editable package installs, also check `setuptools>=68`. | Use the Docker route, or obtain an approved internal package mirror/complete wheelhouse for native work. |
| Linux x86-64 worker environment | Reference isolated worker in host Linux, WSL2, or a Docker Linux VM | Native Windows/WSL route: `wsl --status` and `wsl -l -v`. Linux/WSL: `uname -srm`; expect Linux and `x86_64`. Docker route: confirm the Docker server runs Linux x86-64. The pinned artifacts target Linux x86-64. | A different architecture/runtime needs a new, separately qualified worker image. |
| User/mount/network/PID namespace support | Every untrusted verification run | Run the Linux commands below, including the `unshare` probe. A successful `id -u` inside a namespace is the initial gate. After deployment, `/ready` checks worker startup and tool presence; real positive/negative requests validate each engine. | Build only contract/API scaffolding until an approved isolation runtime works. Do not run untrusted artifacts directly in the API process. |
| Docker Engine and Buildx, if using containers | Reference container route | `docker version`, `docker buildx version`, `docker image ls`. Docker Compose is needed only for the two-service workbench setup: `docker compose version`. | Use the WSL/Linux worker route, or a workplace-approved isolation platform with equivalent controls. |
| Docker runtime policy | Nested worker sandbox | Confirm the organization permits `--security-opt seccomp=unconfined`; on AppArmor hosts a compatible profile or `apparmor=unconfined` may be needed. The service runs as a non-root user. `/ready` must return HTTP 200 after deployment. | The reference container may start, but verification workers will be unavailable. Arrange a reviewed runtime policy before claiming readiness. |
| Four pinned tool artifacts | Full seven-capability reference container | Confirm each file in section 3 exists in an approved cache and verify its SHA-256. OpenJML includes its JDK 21 and solver; a separate host Java install is not required for this route. OPA is needed when adding Rego, while the current full Docker recipe expects all four inputs. | Ask the internal artifact owner for approved copies; do not silently substitute versions. A staged implementation may defer the affected capability. |
| OCI base image, CPython, wheels | Reference Docker build; these are inside the image, not installed on the host | Confirm an approved local/internal source for the pinned `ubuntu:24.04` base image, CPython 3.12.8, and **all** wheels in section 4. The existing Dockerfile fetches CPython and wheels during build. | The current Docker build is **not offline**. Adapt it to an internal mirror or a verified local wheelhouse and re-pin the resulting image. |
| Capacity | Reference Docker route | Allow approximately 3.2 GB for the completed image, plus room for build layers, caches, and temporary worker images. | Reduce scope or obtain build/storage capacity before starting. |

Quick Windows inventory in PowerShell:

```powershell
foreach ($name in 'py','python','git','wsl','docker','java','opa','z3','dotnet') {
    $found = Get-Command $name -ErrorAction SilentlyContinue
    if ($found) { "${name}: $($found.Source)" } else { "${name}: MISSING" }
}
py -0p
py -m pip config list 2>$null
wsl --status
wsl -l -v
docker version
docker info --format '{{.OSType}}/{{.Architecture}}'
docker buildx version
docker compose version
```

An absent command will print an error in the inventory; that is a recorded **missing** result, not a reason to download it. If Docker is prohibited or absent, skip its version commands. If the workplace mandates another language, record `dotnet --info` (or its equivalent) but keep the engine and sandbox gates.

Quick Linux/WSL isolation probe:

```bash
uname -srm
for tool in unshare pivot_root setpriv prlimit mount tar sha256sum; do
  command -v "$tool" || echo "MISSING: $tool"
done
for tool in python3 java opa z3; do
  command -v "$tool" || echo "OPTIONAL/NOT-ON-HOST: $tool"
done
python3 -m pip config list 2>/dev/null || true
unshare --user --map-root-user --mount --net --pid --ipc --uts \
  --fork --mount-proc sh -c 'id -u'
```

The last command should exit successfully and print `0`. This does not prove that `pivot_root`, read-only mounts, or Docker nesting will work. The deployed `/ready` probe tests worker startup, executable presence, and Python module presence; it does **not** execute every solver or establish that each adapter produces sound results. Run actual cases for every advertised capability.

### Preflight decision

- **All gates available, with approved source/artifacts:** build the reference Python service and run the acceptance sequence.
- **Python available but some tool artifacts unavailable:** implement the shared contract and the capabilities whose approved engines can run in the sandbox. Defer each unavailable capability; do not advertise it until its engine passes.
- **Isolation unavailable:** implement and test request validation, reporting, and non-executing API behavior only. Do not run untrusted artifacts directly in the API process.
- **Python unavailable but another language approved:** port the shared contract first. Implement each adapter only when its engine binding/process and isolation route exist; the current project supplies no completed non-Python port.
- **No approved verifier engines:** develop only the contract and experimental plan. A parser, LLM, or ordinary tests cannot return `PROVEN` for KAI obligations.

## 3. Binary artifacts to inventory and hash

These are reference inputs for the Linux x86-64 worker. Hash the exact files before building; approved internal distribution is an organizational prerequisite.

| Artifact | Purpose | Expected SHA-256 (hex) |
| --- | --- | --- |
| `ubuntu-noble-oci-amd64-root.tar.gz` | Ubuntu 24.04 worker root filesystem | `9e5212c621bea2295dc0d73a237e48ef578e337214dbaee1142cc132d2450841` |
| `openjml-ubuntu-24.04-21.0.30.zip` | OpenJML 21.0.30, bundled JDK 21 and solver | `e1abe989d7e14c0d2b50e67fa15199e880fc83b67249e78594541b8e4d271c9a` |
| `uv-x86_64-unknown-linux-gnu.tar.gz` | Reference Python installer | `22034760075b92487b326da5aa1a2a3e1917e2e766c12c0fd466fccda77013c7` |
| `opa_linux_amd64_static` | OPA 1.0.0 for Rego | `3985fb4814b3860511beac516f59c5509eee9fdc83dbe910b67f3999f743b901` |

For the root Dockerfile, the base image is `ubuntu:24.04@sha256:80dd3c3b9c6cecb9f1667e9290b3bc61b78c2678c02cbdae5f0fea92cc6734ab`. Check that this digest is available in the approved image registry or local cache. `docker image inspect 'ubuntu:24.04@sha256:80dd3c3b9c6cecb9f1667e9290b3bc61b78c2678c02cbdae5f0fea92cc6734ab'` tests a local cache without pulling. A locally available Docker daemon does not imply the image is cached.

PowerShell hash inventory, with a path supplied by your workplace:

```powershell
$kaiCacheDir = 'C:\approved\kai-build'  # Replace with the approved local cache path.
foreach ($name in 'ubuntu-noble-oci-amd64-root.tar.gz',
                 'openjml-ubuntu-24.04-21.0.30.zip',
                 'uv-x86_64-unknown-linux-gnu.tar.gz',
                 'opa_linux_amd64_static') {
    $path = Join-Path $kaiCacheDir $name
    if (Test-Path -LiteralPath $path -PathType Leaf) {
        $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
        "${name}: $hash"
    } else { "MISSING: $path" }
}
```

Compare each lowercase hash with the table, character for character. Do not treat the repository's current worker rootfs digests as reproducible build outputs: the existing source lock still names older M0-M4 images. The root Docker build records its newly built digests in the image's own lock. Its strict `KAI_REQUIRE_LOCKED_DIGEST=1` **build argument** currently fails until images are reviewed and re-pinned. Runtime digest enforcement with `KAI_ENFORCE_ROOTFS_DIGEST=1` is off by default; use it only after the image lock matches the installed rootfs and the check passes.

## 4. Python dependency manifest and offline packaging gate

Current `pyproject.toml` direct runtime pins: `fastapi==0.115.6`, `pydantic==2.10.3`, `uvicorn==0.34.0`, `z3-solver==4.13.4.0`, `sqlglot==25.34.0`, `ruamel.yaml==0.18.6`, `jsonschema==4.23.0`. It requires `setuptools>=68` for builds. Development/test extras: `httpx==0.28.1`, `hypothesis==6.122.3`, `pytest==8.3.4`.

The reference worker pins the full resolved set below. For an offline build, confirm the internal mirror or wheelhouse has compatible Linux x86-64/CPython 3.12 wheels (including native-extension packages) plus CPython 3.12.8 itself. A package name in a requirements file is not an available artifact.

```text
annotated-types==0.8.0     anyio==4.16.0             attrs==26.1.0
certifi==2026.11.20        click==8.5.1              fastapi==0.115.6
h11==0.16.0                httpcore==1.0.9           httpx==0.28.1
hypothesis==6.122.3        idna==3.21                iniconfig==2.3.1
jsonschema==4.23.0         jsonschema-specifications==2025.9.1
packaging==26.4            pluggy==1.7.0            pydantic==2.10.3
pydantic-core==2.27.1      pytest==8.3.4             referencing==0.37.0
rpds-py==2026.9.1          ruamel.yaml==0.18.6       ruamel.yaml.clib==0.2.15
sortedcontainers==2.4.0    sqlglot==25.34.0         starlette==0.41.3
typing-extensions==4.16.0  uvicorn==0.34.0           z3-solver==4.13.4.0
```

If source transfer is allowed, use `docker/constraints.txt` as the machine-readable lock. `pip install -e .[dev]` is a development convenience **only after** package acquisition is approved. The current root Dockerfile uses `uv` to obtain CPython and wheels over the network; it cannot be used as an air-gapped recipe unchanged. For a truly offline rebuild, supply an internally reviewed base image, CPython archive, and wheelhouse, change the build recipe to use only those local inputs, verify their hashes, then record fresh worker digests.

## 5. Functional contract to recreate

### API and data flow

Implement these endpoints first:

| Endpoint | Required behavior |
| --- | --- |
| `GET /health` | Liveness only; HTTP 200 if the process is alive. No worker execution. |
| `GET /ready` | Start one probe worker per registered image and check declared executables/modules exist; HTTP 200 if those checks pass, otherwise 503 with missing capability details. Follow with actual verification cases to test engine behavior. |
| `GET /v1/capabilities` | Return only empirically supported, versioned capabilities, with worker digest, engine version, assurance class, fragment, semantics, and limitations. |
| `POST /v1/verifications` | Synchronous request validation, capability selection, isolated execution, evidence normalization, witness audit, aggregation, and JSON report. A delivered non-pass report still uses HTTP 200. |

`POST` accepts `contract_version: "1.0"` and five objects: `artifact` (`kind`, `entrypoint`, files), `specification` (`id`, `format`, `supplied_by`, files), nonempty `obligations` with unique IDs, `scope` (entrypoint and assumptions/dependencies), and `options` (engine, timeout, witness limit). Each file is `{ "path": "relative/posix/path", "content": "UTF-8 text" }`. The core flow is:

```text
HTTP limits and strict JSON decoding
  -> validate paths, files, obligations, option ranges and contract version
  -> hash artifact and specification separately
  -> choose one declared adapter from the capability registry
  -> admit bounded work and launch a fresh isolated worker
  -> parse actual engine evidence and independently replay any witness
  -> normalize every requested obligation and aggregate the report
  -> cache only under the full request/toolchain identity
```

The request body cap is 2 MiB; expanded files together 4 MiB; each file 1 MiB; at most 64 files **per bundle**; path depth 8; JSON depth 32. `timeout_ms` is 500 to 120000; witness limit is 1 to 10. Default admission is 2 active workers, 4 waiting requests, 2 seconds wait, then HTTP 503 with `Retry-After: 5`. Reject oversized input with 413, malformed/ambiguous input or invalid version with 422, and missing/wrong bearer token with 401 when `KAI_API_TOKEN` is configured. Reject duplicate JSON keys and non-finite numbers. Read request bodies with a cumulative cap instead of buffering unlimited data.

Sample valid SQL request to use as an early integration fixture:

```json
{
  "contract_version": "1.0",
  "artifact": {
    "kind": "sql", "entrypoint": "orders.select",
    "files": [{"path": "query.sql", "content": "SELECT id FROM orders WHERE tenant_id = :t"}]
  },
  "specification": {
    "id": "tenant-isolation-v1", "format": "sql_isolation_v1",
    "supplied_by": "workplace-independent-spec-owner",
    "files": [{
      "path": "spec.json",
      "content": "{\"dialect\":\"postgres\",\"table\":\"orders\",\"columns\":{\"id\":\"int\",\"tenant_id\":\"string\"},\"tenant_column\":\"tenant_id\",\"parameters\":{\"t\":\"string\"},\"caller_tenant_param\":\"t\",\"non_null_columns\":true,\"obligations\":{\"TENANT-1\":{\"kind\":\"tenant_isolation\"}}}"
    }]
  },
  "obligations": [{"id": "TENANT-1", "description": "Every selected row belongs to the caller tenant"}],
  "scope": {"entrypoint": "orders.select"},
  "options": {"engine": "sql", "timeout_ms": 15000}
}
```

The passing query should return `PROVEN` only when the SQL adapter's declared model and proof obligations actually discharge. A sibling fixture with `OR tenant_id = ''` must produce a validated `VIOLATED` witness; an unsupported CTE must return `UNSUPPORTED`. Do not hard-code these labels from the fixture name.

### Report and trust rules

For each obligation, identify admissible inputs **A**, implementation or declared-model semantics **T**, and the desired property **P**. Check whether A and the relevant execution/guard are feasible, then whether A ∧ T ∧ ¬P is satisfiable, or use the native engine's corresponding proof evidence. For each result, report status, assurance, verified artifact, scope, bounds, reason, and any counterexamples. Report evidence including artifact/spec hashes, specification supplier, engine and adapter versions, worker digest, effective arguments, assumptions, elapsed time, timeout, warnings, and bounded log excerpts. Always report `ordinary_test_suite_executed: false` for a verification run.

Verdicts: `PROVEN` (deductive claim inside the stated model), `VIOLATED` (independently validated witness), `POTENTIAL_VIOLATION`, `BOUNDED_VERIFIED`, `CHECKED_INSTANCE` (concrete input only), `INCONCLUSIVE`, `UNSUPPORTED`, `ERROR`. For a mixed report, precedence is:

```text
VIOLATED > ERROR > POTENTIAL_VIOLATION > UNSUPPORTED >
INCONCLUSIVE > CHECKED_INSTANCE > BOUNDED_VERIFIED > PROVEN
```

`all_requested_properties_proven` is true only when every requested obligation is deductively `PROVEN`, proof admissibility/non-vacuity passed, and there are no warnings, timeouts, required unformalized assumptions, or unverified dependencies. Missing obligation results are `ERROR`; zero results are `ERROR`. A purported violation without a concrete witness becomes `INCONCLUSIVE`; a witness that fails independent replay becomes `ERROR`. Keep formal executable assumptions separate from descriptive text. A proof does not establish unmodeled dependencies or the correctness of the specification.

### Bundle identity and cache

Validate relative POSIX paths: no drive prefix, leading/trailing slash, backslash, empty/`.`/`..` segment, NUL, exact duplicate, Unicode NFC collision, or case-folded collision. Preserve file bytes, including line endings. For each artifact bundle and spec bundle separately, sort records by UTF-8 path bytes. Hash `KAI-BUNDLE-V1\x00`, then a big-endian uint32 file count, then for every record a big-endian uint32 path-byte length, path bytes, big-endian uint64 content-byte length, and exact content bytes. Format as `sha256:<lowercase hex>`.

Cache key `KAI-CACHE-V2` hashes canonical compact, sorted-key JSON of the entire validated request (replacing files with bundle hashes), plus capability semantics/bounds, effective engine, engine/adapter version, worker image ID/digest, and cache schema version. Do not cache timeouts or `ERROR` reports. Changed specification supplier, descriptive assumptions, obligation descriptions, request order, or toolchain version must miss the cache. A cache hit must identify itself in the response and preserve correct attribution.

### Worker boundary

Dispatch every parser and verifier that touches submitted input into a fresh Linux worker. Stream input into a bounded temporary filesystem; mount it read-only after staging. Give the worker a read-only, digest-identified rootfs, disposable scratch space, no network or host filesystem access, no inherited host secrets, no Linux capabilities, and `no_new_privs`. Enforce wall time, CPU, memory/JVM heap, process count, file size, and output byte caps; clean up on success, error, and timeout. The API process and trusted launcher stay outside the per-run sandbox. A Docker container is an outer layer; the per-run worker isolation remains necessary.

## 6. Capability order and verified boundaries

Register a capability only after its positive, negative, unsupported, and vacuity controls pass in the pinned worker. These are the seven reference capabilities:

| ID and engine | Input/spec | Assurance and boundary |
| --- | --- | --- |
| `z3_constraints` / Z3 4.13.4 | `z3_expression` / `z3_typed_v1` | Deductive over a typed expression model (`math_int`, `int32` checked or wrap32, bool). It does not verify original source. Audit solver witnesses with a separate concrete evaluator. |
| `openjml` / OpenJML 21.0.30 | Java 21 source / external JML | Deductive partial correctness of deterministic methods. Require evidence for exactly the requested method, no skipped/warning assertion, feasible precondition and reachable normal return. Disclose JVM Error, nontermination, concurrency, reflection, and I/O exclusions. |
| `sql` / sqlglot 25.34.0 + Z3 | SQL / `sql_isolation_v1` | Deductive tenant row selection for a restricted single-table, non-null `SELECT` predicate. Empty strings are in scope. Reject CTEs, joins, subqueries, aggregates, NULL/three-valued logic, and unsupported clauses. |
| `orm_capture` / SQL verifier | Captured SQL and bindings / `orm_binding_v1` | Deductive for the captured query path only, with verified caller-identity provenance. Missing provenance is `INCONCLUSIVE`; it is not proof of all ORM branches. |
| `configuration` / YAML + JSON Schema | JSON/YAML / `config_rules_v1` | `CHECKED_INSTANCE` for concrete configuration. Reject duplicate YAML keys, aliases, merges, custom tags, excessive depth; unresolved placeholders are `INCONCLUSIVE`. |
| `terraform` / plan evaluator | Resolved Terraform plan JSON / `tf_ingress_v1` | `CHECKED_INSTANCE` for public database ingress, including `0.0.0.0/0`, `::/0`, and `publicly_accessible`. Unknown controlling fields are `INCONCLUSIVE`; HCL is hashed context, not the evaluated plan. |
| `rego` / OPA 1.0.0 | Rego policy + concrete input / `rego_equiv_v1` | `CHECKED_INSTANCE` by comparing candidate and approved decision/policy for one input. Undefined decisions require explicit modeling or `INCONCLUSIVE`. |

### Minimum content shapes for the other six adapters

Use the request envelope in section 5 for every adapter. The entries below describe the **contents** of the named files, plus the `artifact.kind` / `options.engine` / `specification.format` selectors. They are enough to start independent fixtures; exact compatibility still requires running the reference contract and evaluation cases if those files may be transferred.

| Selectors | Artifact file content | Specification file content and obligation mapping |
| --- | --- | --- |
| `z3_expression` / `z3` / `z3_typed_v1` | First file is JSON with nonempty `variables: [{name, type}]`, where type is `math_int`, `int32`, or `bool`; optional `numeric_mode.int32_overflow` is `checked` or `wrap32` (default `checked`); optional named `definitions` map holds typed ASTs. | First file is JSON with `assertions: {"OB-1": {"property": <Boolean AST>, "guard": <optional Boolean AST>}}`; optional `preconditions` array. AST terminals are `{ "var": "name" }` or `{ "const": value, "type": "sort" }`; operators use `{ "op": "add|sub|mul|neg|eq|ne|lt|le|gt|ge|and|or|not|implies|iff|ite", "args": [...] }`. Request obligation IDs must match assertion keys. |
| `java` / `openjml` / `jml` | One or more `.java` source files; entrypoint names the exact `Class.method` or overloaded signature. | External `.jml` file(s), with `requires`, `ensures`, `assignable`, or supported behavior clauses. Every request obligation needs `locator: {file: <exact JML path>, line: <actual 1-based clause line>, clause_kind: "ensures|normal_behavior|assignable"}`. Missing or unmapped locators are `UNSUPPORTED`. |
| `configuration` / `configuration` / `config_rules_v1` | First file is a concrete `.json`, `.yaml`, or `.yml` document. | First file is JSON with a substantive `schema` (JSON Schema Draft 2020-12) and/or `cross_field_rules`; optional `max_nesting_depth` (default 16), `unknown_sentinels`. Rules have `id` and `op`; comparison ops `lt|lte|gt|gte|eq|neq` use `left_path` and `right_path`; `implies_eq` uses `if_path`, `if_equals`, `then_path`, `then_equals`. |
| `terraform` / `terraform_plan` / `tf_ingress_v1` | A `.json` Terraform plan with `resource_changes` and each relevant change's `after` and `after_unknown`. Optional `.tf`/`.tfvars` are hashed context only. | First file is JSON with `protected_db_ports` (example `[5432,3306,1433]`) and `prohibited_cidrs` (example `["0.0.0.0/0","::/0"]`); `rule: "no_public_database_ingress"` is a descriptive identifier. No Terraform CLI or cloud credentials are needed to evaluate the resolved plan. |
| `rego` / `opa` / `rego_equiv_v1` | Candidate `.rego` policy, with entrypoint such as `data.authz.allow`. | A JSON file with `decision_path`, concrete `input`, and optional `data` and `undefined_interpretation`; also provide an approved `.rego` policy or JSON `approved_decision` for comparison. This checks one input, not all possible inputs. |
| `orm_capture` / `orm_capture` / `orm_binding_v1` | First file is JSON containing `emitted_sql` and object `bound_parameters`; include `identity_provenance: {authenticated_tenant: <value>, verified_binding_chain: true, source: <description>}` and optional `captured_path`. | First file is JSON with `table`, `columns` type map, `tenant_column`, optional `dialect`/`parameters`, `required_tenant_parameter`, and `non_null_columns: true`. The SQL parameter must be bound to the verified caller tenant for a deductive result. |

For a Java smoke fixture, the reference uses `Authorization.java` with `approve(int limit, int reserved, int amount)` returning `amount <= limit - reserved`. Its external `Authorization.jml` has a non-contradictory `requires` clause, an `ensures` clause on line 3, and `assignable \nothing`; the request obligation's locator points to that exact file, line, and `ensures`. For a Terraform smoke fixture, a plan change for `aws_db_instance` with `after.publicly_accessible: false` is a passing concrete instance. For Rego, compare a candidate and approved `data.authz.allow` policy on the same fixed input/data.

PL/SQL, PL/pgSQL, symbolic Rego over unbounded inputs, arbitrary SQL, and end-to-end ORM repository proof are **not implemented**. A workplace rebuild can start with the two M1 engines (Z3 and OpenJML), then add M2 capabilities one by one. Do not register an unavailable adapter just to make `/v1/capabilities` look complete.

## 7. Implementation sequence and acceptance checks

| Stage | Build | Evidence needed before advancing |
| --- | --- | --- |
| 0. Feasibility | Complete the dependency gate. Run one Z3 expression experiment and one OpenJML Java/JML experiment with positive, defect, and vacuity controls. Freeze the independent specification. | Record exact tool versions, commands, stdout/stderr, hashes, and which claim each tool actually establishes. If unavailable, stop capability work here. |
| 1. Shared core | Request/report models, strict ingestion, limits, path validation, bundle hashing, admission controller, adapter registry, worker launcher, conservative aggregation. | Test malformed JSON, oversized/chunked body, path collisions, empty/duplicate obligations, timeouts, warning downgrades, and missing adapter results. |
| 2. First engines | Z3 typed model adapter and OpenJML Java adapter through the isolated worker. | Re-run positive, defect, overflow/exception, vacuity, missing-target, and warning cases through HTTP; check actual engine evidence and witness replay. |
| 3. Additional fragments | SQL, configuration, Terraform plan, Rego, then ORM capture dependent on SQL. | For each, publish its exact fragment and assurance class; check unsupported syntax and unknown values fail closed. |
| 4. Evaluation | Freeze a development corpus, then obtain a separately authored and adjudicated held-out corpus. | Measure false proof claims, defect detection, witness validity, coverage, runtime, and partial results. Do not use implementer-authored “held-out” labels as independent validation. |
| 5. Integration and iteration | Version contracts, CI gate, cache, auth, readiness, optional workbench. Review fixes as small tickets. | CI exit 0 only when selected policy is met, 1 for a verification non-pass, 2 for transport failure; cache attribution and invalidation pass; `/ready` is 200; full test suite and frozen corpus replay pass. |

For each change, keep a ticket with: hypothesis or bug, affected contract, files changed, expected positive/negative/unsupported behavior, actual commands/results, worker digest, reviewer, and unresolved limits. Save each replay under a new run ID. The reference repository currently reports 122 tests; run the workplace suite in its own environment rather than inheriting that result.

### Reference container commands, only after the dependency gate

These require the source tree and approved base image/artifacts. Run the first command **only** if approved network access can supply CPython and wheels, or after the Dockerfile/build script has been adapted and tested to use approved internal offline inputs. Merely possessing an internal source does not make the unmodified Dockerfile offline.

```bash
docker build --build-context kai-build="$HOME/.cache/kai-build" -t kai-verifier:dev .
docker run --pull=never -d --name kai -p 127.0.0.1:8000:8000 \
  --security-opt seccomp=unconfined kai-verifier:dev
curl -sS http://127.0.0.1:8000/health
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/ready
```

Point `--build-context kai-build=...` at the **approved Linux-visible cache path** from section 3; the example uses the reference `~/.cache/kai-build`. `/ready` must return `200` before capability tests; `503` means at least one worker/tool presence check failed. On a host enforcing AppArmor, an approved compatible runtime profile may be required. Use the repository root `Dockerfile`; the separate `worker/Dockerfile` is not the documented full-service container recipe. Run `python3 ci/kai_ci_gate.py --url http://127.0.0.1:8000 --policy strict_deductive --request path/to/request.json` after a known-good request exists. `docker compose up -d` starts the optional workbench at port 8080 as well as the API at 8000. The workbench shows editable live request JSON, batch corpus runs, and capability/readiness information through an HTTP proxy to the headless API.

## 8. Current reference status and source map

This reference is **pre-release**. The implemented M0-M5 engineering tickets have agent `DONE` handoffs; M2-06 procedure/symbolic-policy research and M3-02 independent evaluation have not started. Human approval of the gates is outstanding. The original 46-case corpus (12 development, 34 labeled held-out) was authored by the implementing agent and is a development evaluation. The current worker image digest lock has not been re-pinned to the container rebuild outputs. These are review tasks for the workplace team, not evidence to carry over as completed acceptance.

If the source can be transferred internally, use this map to inspect or compare an implementation:

| Concern | Reference location |
| --- | --- |
| Python package pins | `pyproject.toml`; full worker constraints in `docker/constraints.txt` |
| HTTP API, models, aggregation, cache, registry | `src/kai_verifier/{api,models,aggregation,cache,registry}.py` |
| Isolated execution and rootfs lock | `worker/runner.py`, `worker/image-lock.json` |
| Seven adapters | `src/kai_verifier/adapters/` |
| API, capability, bundle, cache contracts | `docs/contracts/{api-v1,capabilities-v1,bundle-hashing,cache-key}.md` |
| Build and runtime | Root `Dockerfile`, `docker/README.md`, `docker/build_worker_rootfs.sh`, `docker-compose.yml` |
| Evaluation and CI | `evaluation/`, `ci/kai_ci_gate.py`, `ci/SELF_HOSTED_CI_RECIPE.md` |
| Optional workbench | `tools/workbench/server.py`, `tools/workbench/static/index.html` |
| Engineering plan/status | `KAI_IMPLEMENTATION_PLAN.md` and `evidence/approvals/` |

Third-party binaries and Python packages have their own licenses; have the workplace artifact owner review the internally supplied set. The optional model dispatcher, Ollama, cloud AI APIs, and a GPU are **not** runtime requirements for verification.
