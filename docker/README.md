# KAI container image

`kai-verifier` packages the KAI HTTP service with both worker rootfs images, so a host needs
only Docker: no WSL rootfs install, no Python setup.

## What is in the image

- The KAI HTTP service (`kai_verifier.api:app`) on port 8000, running as uid 10001.
- Two worker rootfs images under `/opt/kai-worker`:
  - `rootfs-m0-v1`: Ubuntu 24.04, CPython 3.12.8, Z3 4.13.4, OpenJML 21.0.30
  - `rootfs-m2-v1`: the same plus OPA 1.0.0
- The per-run sandbox from `worker/runner.py` still runs: each verification enters its own
  user, mount, network, PID, IPC and UTS namespaces and `pivot_root`s into a read-only
  worker rootfs. Docker is the outer layer, not a replacement for that sandbox.

The service itself runs on the worker image's CPython and packages
(`PYTHONPATH=/opt/kai-worker/rootfs-m0-v1/opt/pylibs:/app/src:/app`), so the service and the
workers use one set of pinned packages (`docker/constraints.txt`).

## Build

Run from WSL (or any Linux shell with Docker), with the four pinned artifacts in a directory.
`~/.cache/kai-build` already holds them if `worker/build_rootfs.sh` has been run:

- `ubuntu-noble-oci-amd64-root.tar.gz`
- `openjml-ubuntu-24.04-21.0.30.zip`
- `uv-x86_64-unknown-linux-gnu.tar.gz`
- `opa_linux_amd64_static`

```bash
docker build --build-context kai-build="$HOME/.cache/kai-build" -t kai-verifier:dev .
```

- The artifacts are bind-mounted into the build, checked against their SHA-256 hashes in
  `docker/build_worker_rootfs.sh`, and never copied into an image layer.
- The build needs network access: uv downloads CPython 3.12.8 and the Python wheels.
- The build writes `/opt/kai-worker/BUILD-DIGESTS.json` (built and repository-locked
  KAI-ROOTFS-V1 digest per image) and its own `/app/worker/image-lock.json` naming the built
  digests, so reports, `/ready` and cache keys describe the images actually in the container.
  The repository's `worker/image-lock.json` is not changed.
- `--build-arg KAI_REQUIRE_LOCKED_DIGEST=1` fails the build (exit 3) unless the built digests
  equal the repository lock. Today they do not, and cannot: the digest covers files that embed
  the image's absolute path (see `evidence/m5/M5-01/README.md`). Leave it at the default 0
  until the images are re-pinned.

Three builds from scratch (two on 2026-12-12, one on 2026-12-13) gave the same digests:
`rootfs-m0-v1` `sha256:3752c8a1…5a75fb2a`, `rootfs-m2-v1` `sha256:10825327…7d8917`.

## Run

```bash
docker run -d --name kai -p 127.0.0.1:8000:8000 \
  --security-opt seccomp=unconfined \
  kai-verifier:dev
```

- `--security-opt seccomp=unconfined` is required: Docker's default seccomp profile blocks
  `unshare`, `mount` and `pivot_root`, which the per-run sandbox needs. Without it every
  capability reports not ready.
- On hosts that enforce AppArmor (for example Ubuntu with Docker Engine), also add
  `--security-opt apparmor=unconfined`; the `docker-default` profile denies mounts. Not tested
  here: Docker Desktop's VM has no AppArmor.
- `--security-opt systempaths=unconfined` was not needed on Docker Desktop 29.10.1.
- Never use `--privileged`. The container runs as a non-root user and needs no capabilities.
- Add `-e KAI_ENFORCE_ROOTFS_DIGEST=1` to re-hash each worker image before every run and
  refuse it if its digest differs from the container's lock. The build makes every image file
  readable by the service user so this check can run (`evidence/docker/build-20261213/`).
- Publish to `127.0.0.1` unless the service is behind authentication. Set
  `-e KAI_API_TOKEN=<token>` to require a bearer token on the `/v1` endpoints.
- GitHub-hosted runners: untested; they may not allow the nested user namespaces.

## Check

```bash
curl -s http://127.0.0.1:8000/health
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/ready   # 200
```

`/ready` starts one worker per image and returns 200 only if every capability's tools are
present and the sandbox starts. Without `seccomp=unconfined` it returns 503 and lists every
capability in `not_ready_capabilities`.

Replay the frozen corpus against the container from a checkout:

```bash
python3.12 evaluation/run_evaluation.py --run-id container-<date> --url http://127.0.0.1:8000
```

Run the test suite inside the image (tests and fixtures mounted read-only):

```bash
docker run --rm --security-opt seccomp=unconfined \
  -v "$PWD/tests:/app/tests:ro" -v "$PWD/fixtures:/app/fixtures:ro" \
  -v "$PWD/evaluation:/app/evaluation:ro" -v "$PWD/scripts:/app/scripts:ro" \
  -v "$PWD/docs:/app/docs:ro" -v "$PWD/evidence/m0:/app/evidence/m0:ro" \
  -v "$PWD/ci:/app/ci:ro" -v "$PWD/evidence/demo:/app/evidence/demo:ro" \
  --entrypoint /opt/kai-worker/rootfs-m0-v1/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12 \
  kai-verifier:dev -m pytest -p no:cacheprovider tests
```

## Limits

- Image size is about 3.2 GB: OpenJML and the two near-identical rootfs trees.
- The sandbox's resource limits are per-process rlimits (`prlimit`). Add container-level
  limits (`--memory`, `--cpus`, `--pids-limit`) for a hard ceiling on the whole service.
- Files that are root-only in the Ubuntu base (for example `/etc/shadow`) are unreadable to
  the workers. The verification tools do not use them.

## Workbench UI container (`kai-workbench:dev`)

The Live Workbench & Measurement Dashboard (`tools/workbench/`) has its own lightweight,
non-root image (`kai-workbench:dev`, built from `docker/Dockerfile.workbench`):

- Runs as uid `10001` (`kai`) with Docker's default seccomp profile (no `seccomp=unconfined`, no
  OpenJML, Z3, or OPA inside the UI container).
- Serves the web UI on port `8080` and forwards verification requests over HTTP to `KAI_VERIFIER_URL`.
- Stores custom cases and verification run history in `/data/workbench` (`KAI_WORKBENCH_DATA_DIR`).

### Build UI image only

```bash
docker build -f docker/Dockerfile.workbench -t kai-workbench:dev .
```

### Run full stack with Docker Compose

When `kai-verifier:dev` and `kai-workbench:dev` are already built:

```bash
docker compose up -d --no-build
```

To rebuild only the UI service after UI changes:

```bash
docker compose up -d --build kai-workbench
```

Note: Do not run `docker compose up -d --build` without a service name unless `~/.cache/kai-build`
is populated for rebuilding `kai-verifier:dev`. Compose mounts named volume `kai-workbench-data` at
`/data/workbench` plus read-only `./evaluation` and `./evidence/m3`.

### Optional: repair drafting (fix-and-resubmit loop)

On a `VIOLATED` or `POTENTIAL_VIOLATION` result, the Live tab offers **Draft a repair from this
counterexample**. The Workbench sends the artifact, the read-only specification and the
counterexamples through `scripts/model_dispatch.py`. The reply is shown as `PROPOSED`;
**Load draft & re-verify** replaces only the artifact file and re-runs KAI, and history records
that run with source `repair`. Nothing is accepted until KAI reports `PROVEN`.

The model is chosen on the server only, through environment variables passed by Compose:

| Variable | Meaning |
|---|---|
| `KAI_REPAIR_MODEL` | Model name, for example a Claude, Gemini or Ollama model. Empty: no model call; the UI shows the exact prompt to copy into any model, and a box to paste the corrected file back. |
| `KAI_MODEL_PROVIDER` | Optional: `ollama`, `openai`, `anthropic` or `gemini` (otherwise inferred from the model name). |
| `KAI_MODEL_HOST` | Optional base URL, for local servers. |
| `KAI_MODEL_API_KEY` | Key for a cloud provider. |

Drafts and prompts are kept under `/data/workbench/repair_runs/`. Terraform plans and ORM
captures are generated output, so the loop asks you to fix their source instead.

### Run UI standalone against a host or WSL verifier

```bash
docker run -d --name kai-workbench -p 127.0.0.1:8080:8080 \
  --add-host=host.docker.internal:host-gateway \
  -e KAI_VERIFIER_URL=http://host.docker.internal:8000 \
  -v kai-workbench-data:/data/workbench \
  -v "$PWD/evaluation:/app/evaluation:ro" \
  -v "$PWD/evidence/m3:/app/evidence/m3:ro" \
  kai-workbench:dev
```

