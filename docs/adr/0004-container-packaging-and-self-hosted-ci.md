# ADR 0004: Container Packaging, Nested User Namespaces, and Self-Hosted CI Recipe

- **Status:** Accepted (`M5-02`)
- **Date:** 2026-12-13
- **Related:** `ADR 0002` (Isolation Runtime and Worker Boundary), `Dockerfile`, `docker/README.md`, `ci/github-actions-kai-gate.yml`

## Context

KAI isolates every verification request inside a fresh Linux user, mount, network, PID, IPC, and UTS namespace (`unshare -Urmnpf --mount-proc`), pivoting (`pivot_root`) into a read-only, digest-pinned Ubuntu 24.04 worker rootfs (`rootfs-m0-v1` or `rootfs-m2-v1`) with loopback down and all Linux capabilities cleared (`CapEff=0`).

Two operational questions arose for CI and team deployment (`M5-02`):
1. Can `kai-verifier` be packaged as a single OCI container without sacrificing per-request worker isolation or mounting `/var/run/docker.sock`?
2. How should CI pipelines (such as GitHub Actions) invoke KAI when standard hosted runners restrict unprivileged nested user/mount namespaces or lack the 3.2 GB pre-staged rootfs toolchains?

## Options Considered

1. **Docker-out-of-Docker (`/var/run/docker.sock` mounted into API container):**
   - *Rejected.* Mounting the host Docker socket grants root-equivalent host control to the API container and adds ~300–600 ms of containerd startup latency per verification call.
2. **Container without inner `unshare`/`pivot_root` (running solvers directly in the API container's filesystem/network):**
   - *Rejected.* Violates `ADR 0002`: consecutive requests would share `/tmp`, network access to the API socket, and process visibility.
3. **Single non-root OCI image (`uid 10001`) embedding both read-only worker rootfs trees under `/opt/kai-worker`, retaining per-request `unshare` + `pivot_root` (`--security-opt seccomp=unconfined`):**
   - *Accepted.* Docker's default seccomp filter blocks `unshare`, `mount`, and `pivot_root` syscalls even for unprivileged user namespaces. Running as non-root `USER 10001:10001` with `--security-opt seccomp=unconfined` (and `--security-opt apparmor=unconfined` on AppArmor-enforcing Linux hosts) — **never** `--privileged` and with zero host socket mounts — preserves the exact per-run air-gapped `pivot_root` sandbox while packaging the entire service + solvers into one reproducible image.
   - If a deployment host omits `seccomp=unconfined`, `GET /ready` probes each worker image and fails closed with `HTTP 503 NOT_READY` (`evidence/docker/build-20261212/ready_18001.json`).

## Decision

1. **Container Packaging:** Ship `Dockerfile` + `docker/build_worker_rootfs.sh` + `docker-compose.yml` running as `uid 10001` with `KAI_WORKER_BASE=/opt/kai-worker` and `--security-opt seccomp=unconfined` (no `--privileged`, no Docker socket).
2. **CI Architecture:** Standard GitHub-hosted runners act as authenticated HTTP callers (`ci/github-actions-kai-gate.yml` + `ci/kai_ci_gate.py`) against a self-hosted or containerized KAI endpoint configured via `KAI_API_URL` and `KAI_API_TOKEN`:
   - Missing `KAI_API_URL` fails fast (`exit 1`) with an explicit configuration error.
   - Unreachable or `503 NOT_READY` `/ready` probe fails fast (`exit 1`) before any verification gate can be bypassed.
   - Only an explicit `200` report satisfying the caller's policy (`strict_deductive` or `allow_concrete_instance`) exits `0`.
