# KAI container image: build specification (orchestrator-written, 2026-12-12)

Goal: one OCI image `kai-verifier` that runs the KAI HTTP service and contains both worker
rootfs images, so verification runs need no WSL setup. Inside the container the service keeps
its existing isolation: each verification run uses `unshare` + `pivot_root` into a read-only
worker rootfs (worker/runner.py, Linux code path). Docker does NOT replace that sandbox.

## Verified facts
- Base image: `ubuntu:24.04@sha256:80dd3c3b9c6cecb9f1667e9290b3bc61b78c2678c02cbdae5f0fea92cc6734ab`
  (already used by worker/Dockerfile). Its util-linux provides unshare, setpriv, prlimit;
  coreutils provides timeout and env; bash and tar are present.
- Pinned inputs (from worker/build_rootfs.sh, worker/build_rootfs_m2.sh, worker/image-lock.json),
  supplied to the build as a named build context `kai-build` (a directory holding these files):
  - ubuntu-noble-oci-amd64-root.tar.gz  sha256 9e5212c621bea2295dc0d73a237e48ef578e337214dbaee1142cc132d2450841
  - openjml-ubuntu-24.04-21.0.30.zip    sha256 e1abe989d7e14c0d2b50e67fa15199e880fc83b67249e78594541b8e4d271c9a
  - uv-x86_64-unknown-linux-gnu.tar.gz  sha256 22034760075b92487b326da5aa1a2a3e1917e2e766c12c0fd466fccda77013c7
  - opa_linux_amd64_static              sha256 3985fb4814b3860511beac516f59c5509eee9fdc83dbe910b67f3999f743b901
- docker/constraints.txt pins every Python package in the reference /opt/pylibs.
- worker/rootfs_digest.py: `python3 worker/rootfs_digest.py <rootfs-dir>` prints `sha256:<hex>`.
- The worker python inside a rootfs is
  `<rootfs>/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12`.
- worker/runner.py reads `KAI_WORKER_BASE` (absolute Linux path) and looks for
  `${KAI_WORKER_BASE}/<image-id>`; image IDs are rootfs-m0-v1 and rootfs-m2-v1.
- worker/runner.py reads worker/image-lock.json relative to its own file, so /app/worker must
  hold runner.py and image-lock.json.
- The service: `python3.12 -m uvicorn kai_verifier.api:app`, health at GET /health,
  per-capability readiness at GET /ready (503 when any capability's tools are missing or the
  worker cannot start). Optional bearer token env var KAI_API_TOKEN.
- Python must never write __pycache__ into a worker rootfs (it changes the digest):
  PYTHONDONTWRITEBYTECODE=1 everywhere, during build and at runtime.

## Files to produce
1. `docker/build_worker_rootfs.sh` (bash, runs as root in a builder stage):
   usage `build_worker_rootfs.sh <inputs-dir> <out-dir> <repo-dir>`, where `<repo-dir>` holds
   `worker/` (rootfs_digest.py, image-lock.json) and `docker/constraints.txt`.
   - `set -euo pipefail`; `export PYTHONDONTWRITEBYTECODE=1`.
   - Verify all four input hashes with `sha256sum -c` before using any of them.
   - Extract uv to a temp dir (strip 1 component).
   - m0 = `<out-dir>/rootfs-m0-v1`: extract the noble tar with
     `--no-same-owner --no-same-permissions --exclude='dev/*' --exclude='./dev/*'`.
   - `UV_PYTHON_INSTALL_DIR=<m0>/opt/uv-python uv python install 3.12.8`; locate python3.12.
   - Extract the OpenJML zip into `<m0>/opt/openjml` with that python, preserving symlinks
     (zip external_attr S_ISLNK) and file permission bits, exactly as build_rootfs.sh does.
   - mkdir dev proc tmp opt work/in work/scratch .oldroot inside m0.
   - `uv pip install --python <py> --target <m0>/opt/pylibs --constraint <repo-dir>/docker/constraints.txt`
     the same 10 top-level packages as build_rootfs.sh.
   - Remove every __pycache__ under m0; `chmod -R a+rX <m0>/opt`.
   - m2 = `<out-dir>/rootfs-m2-v1`: `cp -a` of m0, then `install -D -m 0755` OPA to
     `<m2>/opt/opa/opa`; check the first line of `opa version` is `Version: 1.0.0`
     (capture output in a variable; do not pipe into head).
   - Compute both digests with `<py> <repo-dir>/worker/rootfs_digest.py`, read locked digests
     from `<repo-dir>/worker/image-lock.json` (capability_images.<id>.rootfs_digest), and write
     `<out-dir>/BUILD-DIGESTS.json` with, per image: built, locked, match (bool).
   - If env `KAI_REQUIRE_LOCKED_DIGEST=1` and any image does not match, exit 3. Default 0:
     report only (the locked digests have known drift, see evidence/m5/M5-01/README.md).
   - Never modify image-lock.json.
2. `Dockerfile` at repo root, multi-stage:
   - stage `worker-images` FROM the pinned base; `RUN --mount=type=bind,from=kai-build,target=/in-cache`
     (no COPY of the 490 MB zip into a layer) plus COPY of worker/ and docker/ to /build/repo; run
     `bash /build/repo/docker/build_worker_rootfs.sh /in-cache /opt/kai-worker /build/repo`. Build arg KAI_REQUIRE_LOCKED_DIGEST
     (default 0) passed through.
   - final stage FROM the same pinned base: non-root user `kai` uid/gid 10001; COPY
     /opt/kai-worker from the builder; COPY src/, worker/, tools/ and pyproject.toml to /app;
     ENV KAI_WORKER_BASE=/opt/kai-worker, PYTHONDONTWRITEBYTECODE=1, PYTHONUNBUFFERED=1,
     PYTHONPATH=/opt/kai-worker/rootfs-m0-v1/opt/pylibs:/app/src:/app; USER 10001; WORKDIR /app;
     EXPOSE 8000; HEALTHCHECK on /health using the worker python and urllib (no curl in image);
     CMD exec-form uvicorn on 0.0.0.0:8000.
   - OCI labels: org.opencontainers.image.title=kai-verifier, .source path note not needed.
3. `.dockerignore` at repo root: allow-list style. Ignore everything (`*`), then re-include
   only Dockerfile, pyproject.toml, src/, worker/, tools/, docker/; then exclude
   `**/__pycache__` and `**/*.pyc`.
4. Run requirements (for docs): nested user namespaces need
   `--security-opt seccomp=unconfined --security-opt apparmor=unconfined --security-opt systempaths=unconfined`
   (default seccomp blocks unshare/mount/pivot_root; masked /proc paths block mounting a new
   procfs). Do NOT use --privileged. Without these options /ready must return 503.
