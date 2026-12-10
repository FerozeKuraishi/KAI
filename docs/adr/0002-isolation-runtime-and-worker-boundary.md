# ADR 0002: Isolation Runtime and Ephemeral Worker Boundary

- **Status:** Accepted
- **Date:** 2026-12-09
- **Milestone:** M0-01

## Context

KAI accepts untrusted software, configuration, query, and specification artifacts and invokes native verification toolchains (Z3, OpenJML ESC, and later SQL/YAML/JSON/Terraform/OPA adapters). Running parsers or solvers in-process inside the API server exposes the service to resource exhaustion, native solver crashes, and arbitrary file/network access. On the current Windows + WSL2 host, Docker Desktop's daemon is stopped/unavailable without elevated service control, while WSL2 Linux kernel namespaces (`unshare`, `pivot_root`, `setpriv`, `prlimit`) are fully available and verified.

## Decision

1. **Trusted Launcher Outside Sandbox:** Keep the API server and `worker/runner.py` launcher outside each job's sandbox. Never expose container/runtime sockets inside any worker.
2. **Uniform Worker Dispatch:** Dispatch every verification engine and untrusted artifact parser (including Z3, OpenJML, SQL, configuration, Terraform, and OPA) into a fresh ephemeral Linux worker per job.
3. **Ephemeral Linux Namespace Sandbox (with OCI Parity):**
   - Construct an immutable Ubuntu `24.04` (Noble) rootfs image (`rootfs-m0-v1`) from SHA-256-verified upstream archives (`ubuntu-noble-oci-amd64-root.tar.gz`, `openjml-ubuntu-24.04-21.0.30.zip`, standalone CPython `3.12.8`, and pinned Python wheels in `/opt/pylibs`), recording a deterministic capability-scoped rootfs manifest SHA-256 digest in `worker/image-lock.json` (paired with `worker/Dockerfile` for OCI engines).
   - For each job, `unshare --user --map-root-user --mount --net --pid --ipc --uts --fork --mount-proc` creates isolated namespaces with loopback down (zero network access) and an isolated PID tree (`PID 1`).
   - Stream immutable inputs via `stdin` tar archive into a `tmpfs`-backed `/work/in` and immediately remount `/work/in` read-only (`ro,noexec,nosuid,nodev`) — zero host directory bind mounts and zero host secrets.
   - Mount bounded disposable `tmpfs` (`64 MiB`, `rw,noexec,nosuid,nodev`) at `/tmp` and `/work/scratch`, plus minimal character devices (`/dev/null`, `/dev/zero`, `/dev/random`, `/dev/urandom`) on a `mode=0755` `tmpfs` `/dev`.
   - Bind-mount the rootfs read-only, `pivot_root` into it, and `umount -l /.oldroot` so host filesystems (`/mnt/c`, `/mnt/e`, `~/.ssh`, `~/.aws`, `~/.azure`) do not exist in the worker mount table.
   - Drop all Linux capabilities and enforce `PR_SET_NO_NEW_PRIVS` via `setpriv --no-new-privs --inh-caps=-all --bounding-set=-all`.
   - Enforce CPU time, address-space/JVM heap, process count (`RLIMIT_NPROC`), file size (`RLIMIT_FSIZE`), wall-clock deadline (`timeout --kill-after=2s`), and bounded stdout/stderr capture, cleaning up all namespace resources on success, failure, or timeout.
4. **Capability-Scoped Image Digests:** Record the worker rootfs digest per capability so adding future tools (such as OPA in M2) creates a new versioned image digest without invalidating M0/M1 replay environments.
