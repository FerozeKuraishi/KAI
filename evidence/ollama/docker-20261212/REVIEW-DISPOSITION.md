# Disposition: local-model review of the container build (2026-12-12)

Packet `review_container_build` (granite4.2:8b, `packets-granite-review.json`) reviewed `Dockerfile`, `.dockerignore` and `docker/build_worker_rootfs.sh` against `SPEC.md`.

| Attempt | Output budget | Outcome |
|---|---|---|
| attempt-001 | 900 tokens | `BLOCKED`: output budget reached inside finding 2 |
| attempt-002 | 2000 tokens | Interrupted: prompt recorded, no reply or record |
| attempt-003 | 2000 tokens | `BLOCKED`: output budget reached after six points |

The model reasons at length instead of listing defects, so every attempt hit its output limit. Attempt-003 still covered all five acceptance points (a)–(e).

## Points raised in attempt-003

1. **Container `image-lock.json` vs repository lock** (`docker/build_worker_rootfs.sh`, `Dockerfile`). The model concluded this is acceptable: the script reads the repository lock and writes only `<out-dir>/image-lock.json`. **No change.**
2. **SHA-256 checks** (`docker/build_worker_rootfs.sh`). All four inputs are checked with `sha256sum -c` before use. The model agreed. **No change.**
3. **`__pycache__` removal** (`docker/build_worker_rootfs.sh`). Removal happens alongside `PYTHONDONTWRITEBYTECODE=1`. The model agreed. **No change.**
4. **HEALTHCHECK has no error handling** (`Dockerfile`). Rejected: the check is declared with `--start-period=10s --retries=3`, so a failure while the service is starting is expected and tolerated. A non-zero exit when `/health` cannot be reached is the intended unhealthy signal. **No change.**
5. **Final-stage environment** (`Dockerfile`). Matches SPEC. **No change.**
6. **`.dockerignore`** sends only Dockerfile, pyproject.toml, src/, worker/, tools/ and docker/. `docker/` is used only in the builder stage. The model agreed. **No change.**
7. **Digest command quoting** (`docker/build_worker_rootfs.sh` lines 117–118, cut off). Rejected: `M0_DIGEST="$("${PY312}" ... "${M0}")"` is valid bash quoting, and the build produced the digests recorded in `evidence/docker/build-20261212/digest_check.txt`.

## Result

No defects to act on. The executable evidence in `evidence/docker/build-20261212/` (build exit 0, 98 tests passing in the container, `/ready` 200 with `seccomp=unconfined` and 503 without it) stands. On 2026-12-12 the existing `kai-verifier:dev` image (`5a12f4c476b2`) was run again with `--security-opt seccomp=unconfined`: `/ready` returned 200, `READY`, `not_ready_capabilities: []`.
