# KAI — Formal Verification Engine

> **KAI — Formal Verification Engine**
>
> AI generates. KAI verifies.
>
> KAI is an independent, API-first verification service that uses formal reasoning to establish specified properties of software and configuration artifacts or expose counterexamples. It reports the scope, assumptions and limitations of every result, separating proven, violated and inconclusive obligations.

*Break the illusion of correctness.*

---

## Status (M0 Toolchain & Isolation Setup)

KAI is currently in **Milestone M0** (toolchain establishment and isolated evidence baseline):

- **Package:** `kai_verifier`
- **Service:** `kai-verifier` (headless API implemented in M1 after M0 review gate)
- **Isolated Worker:** Ephemeral Linux user/mount/network/PID/IPC/UTS namespace worker (`worker/runner.py`) pivoting into a read-only, digest-pinned Ubuntu `24.04` rootfs containing CPython `3.12.8`, `z3-solver 4.13.4.0`, and `OpenJML 21.0.30` (with OCI parity recipe in `worker/Dockerfile`).
- **Canonical Bundle Hashing:** `KAI-BUNDLE-V1` specification in `docs/contracts/bundle-hashing.md` and reference implementation in `worker/bundle_hash.py`.
- **Architecture Decision Records:** `docs/adr/`.
- **M0 Fixtures:** `fixtures/authorization/`.
