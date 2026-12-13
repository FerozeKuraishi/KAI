# M5-01 progress: rootfs-m2-v1 recipe, OPA pin and per-capability readiness

Recorded 2026-12-11. M5-01 is **not** complete: neither image has been re-pinned, and rootfs-m0-v1 has not been rebuilt from a clean cache.

## Done

- **OPA checksum.** `sha256:3985fb4814b3860511beac516f59c5509eee9fdc83dbe910b67f3999f743b901`, taken from the official release file `https://github.com/open-policy-agent/opa/releases/download/v1.0.0/opa_linux_amd64_static.sha256`. It matches the cached artifact and the installed `/opt/opa/opa`. It is now pinned in `worker/image-lock.json`.
- **Build recipe.** `worker/build_rootfs_m2.sh` copies the installed rootfs-m0-v1 into an empty staging directory, removes `__pycache__` directories, installs the verified OPA binary, and compares the digest with the lock. It never edits the lock or the installed image.
- **Readiness.** `GET /ready` now probes every registered capability in its assigned image (`src/kai_verifier/readiness.py`).
- **`KAI_WORKER_BASE`.** `worker/runner.py` now honours it, as the README already documented, so a disposable worker installation can be tested.

## Digest comparison

| Image | Lock | Installed, as is | Installed, `__pycache__` excluded | Clean staged build |
|---|---|---|---|---|
| rootfs-m2-v1 | `fbea381f…` | `fbea381f…` | `06f7ff0c…` | `06f7ff0c…` |
| rootfs-m0-v1 | `1311f7ae…` | `5de7043b…` | `dd4d95bd…` | not rebuilt |

**rootfs-m2-v1 mismatch, explained.** The pinned digest includes 53 `__pycache__` directories copied from rootfs-m0-v1 when the image was staged. Excluding them, the installed image hashes to the same digest as the clean build. Re-pinning to `sha256:06f7ff0c7dd2379a8e289dc935514ebd3bfe473082f736a39476b2a92ce4bb92` needs reviewer sign-off.

**rootfs-m0-v1 drift, not fully explained.** Running tests with the image's `opt/pylibs` on `PYTHONPATH`, as the README instructed, writes `__pycache__` files into the image. Excluding them still leaves a difference from the lock. The image also contains an `/opt/venv` that `build_rootfs.sh` does not create, and `opt/pylibs` was modified on 2026-12-09 23:44, after the lock was written. Excluding `/opt/venv` too does not reproduce the lock (`d3ebcc37…`). Finding the cause needs a clean rebuild in staging. That was not done here, because `build_rootfs.sh` rebuilds the live image in place and rewrites `image-lock.json`.

## Acceptance checks run

- Staged build: `bash worker/build_rootfs_m2.sh` → OPA hash `OK`, `Version: 1.0.0`, exit `3` (mismatch above).
- Rego cases against the staged image (served with `KAI_WORKER_BASE` set to the disposable installation): reports in `staged-image/`. `dev_rego_01` and `ho_rego_01` → `CHECKED_INSTANCE`, `ho_rego_02` → `VIOLATED` (witness validated), `ho_rego_03` → `INCONCLUSIVE`, all matching the corpus labels.
- Readiness (`scripts/check_ready_rego.py` against a disposable installation built from a hard-linked rootfs-m0-v1 and the staged rootfs-m2-v1):
  - all tools present → `200`, `not_ready_capabilities: []`
  - OPA removed → `503`, `not_ready_capabilities: ["rego"]`, `missing: ["/opt/opa/opa"]`
  - OPA restored → `200`

## Still open in M5-01

- Rebuild rootfs-m0-v1 from a clean cache in staging (the build script needs a staging mode first) and explain its digest.
- Re-pin both images after review.
- Enforce the image digest at worker start. The runner reports the locked digest without recomputing it.
