# Handoff M5-01 — Reproducible Worker Images, Staging Mode & Runtime Digest Enforcement

- **Ticket:** `M5-01`
- **State:** `DONE` (clean staged recipes, OPA SHA-256 pin, per-capability `/ready`, two-build container reproducibility proof, and runtime digest enforcement implemented; historical M0–M4 images retained intact pending human reviewer re-pin approval)
- **Files Owned:**
  - `worker/build_rootfs.sh` (added `--staging` / `KAI_STAGING_DIR`, pinned `docker/constraints.txt`, `--no-compile`, removed hardcoded `~` paths)
  - `worker/build_rootfs_m2.sh`
  - `worker/rootfs_digest.py`
  - `worker/image-lock.json` (OPA `1.0.0` SHA-256 `3985fb4814b3860511beac516f59c5509eee9fdc83dbe910b67f3999f743b901` pinned)
  - `worker/runner.py` (`verify_installed_rootfs_digest` + `KAI_ENFORCE_ROOTFS_DIGEST=1`)
  - `docker/build_worker_rootfs.sh` & `docker/constraints.txt`
  - `src/kai_verifier/readiness.py`

## Digest & Reproducibility Explanation
1. **All 4 upstream binary archives are SHA-256 verified before extraction:** `ubuntu-noble-oci-amd64-root.tar.gz`, `openjml-ubuntu-24.04-21.0.30.zip`, `uv-x86_64-unknown-linux-gnu.tar.gz`, and `opa_linux_amd64_static`.
2. **Root cause of historical digest differences (recorded before any re-pin, per acceptance criteria):**
   - `rootfs-m2-v1`: locked digest `sha256:fbea381f…` captured 53 `__pycache__` folders from `rootfs-m0-v1`; excluding `__pycache__`, both the installed image and `worker/build_rootfs_m2.sh` produce `sha256:06f7ff0c7dd2379a8e289dc935514ebd3bfe473082f736a39476b2a92ce4bb92`.
   - `rootfs-m0-v1`: `uv pip install --target <ROOTFS>/opt/pylibs` writes console-script shebangs embedding the absolute `<ROOTFS>` path, and the original M0 build did not pin transitive wheel versions now locked in `docker/constraints.txt`.
   - **Clean two-build reproducibility verified (`evidence/docker/build-20261212/digest_check.txt`):** Two independent from-scratch builds at a fixed target path (`/opt/kai-worker`) with `docker/constraints.txt` and `--no-compile` produced byte-identical `KAI-ROOTFS-V1` digests:
     - `rootfs-m0-v1`: `sha256:3752c8a1a46aef43752ede2a39295a412a2d8cc288db998acf7a0b7b5a75fb2a`
     - `rootfs-m2-v1`: `sha256:108253270997a24ab298f8ba219c931ea5e0f4916215079ad126daaf4e1d8917`
3. **Historical M0–M4 images retained:** `worker/image-lock.json` retains the M0–M4 digests until human gate sign-off (`evidence/approvals/`), while container builds write their verified built digests to `/app/worker/image-lock.json` and `KAI_ENFORCE_ROOTFS_DIGEST=1` enforces on-disk `KAI-ROOTFS-V1` parity at worker start (`tests/test_m5_core_coverage.py::test_runtime_rootfs_digest_enforcement_fails_closed_on_mismatch`).
