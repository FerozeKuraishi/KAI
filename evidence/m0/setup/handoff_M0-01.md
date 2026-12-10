# M0-01 Handoff Record

```text
Ticket and state: M0-01 DONE
Inputs and prerequisite handoff IDs: KAI_PROJECT_IDENTITY.md, FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md, KAI_IMPLEMENTATION_PLAN.md (initial ticket)
Changed files or proposed patch: .gitattributes, .gitignore, README.md, pyproject.toml, docs/adr/0001-project-identity-and-naming.md, docs/adr/0002-isolation-runtime-and-worker-boundary.md, docs/adr/0003-verification-semantics-and-trust-boundary.md, docs/contracts/bundle-hashing.md, worker/__init__.py, worker/bundle_hash.py, worker/build_rootfs.sh, worker/Dockerfile, worker/image-lock.json, worker/runner.py, worker/verify_m0_setup.py, fixtures/authorization/ (contracts, sources, manifest.json), evidence/m0/setup/setup_report.json
Commands run, tool versions, working directory or image digest:
  - wsl -d Ubuntu -- bash worker/build_rootfs.sh
  - py -3.11 worker/verify_m0_setup.py (cwd: E:\KAI)
  - Worker image: rootfs-m0-v1 (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f)
  - Worker tools: Python 3.12.8, z3-solver 4.13.4, openjml 21.0.30
Picked up JAVA_TOOL_OPTIONS: -Xmx768m -XX:MaxMetaspaceSize=192m -XX:CompressedClassSpaceSize=64m -XX:ReservedCodeCacheSize=48m, Bundled JDK (Picked up JAVA_TOOL_OPTIONS: -Xmx768m -XX:MaxMetaspaceSize=192m -XX:CompressedClassSpaceSize=64m -XX:ReservedCodeCacheSize=48m), Bundled solver (Z3 version 5.1.0 - 64 bit)
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - Host vs worker KAI-BUNDLE-V1 parity (LF/CRLF/Unicode/reordered/rejections) / identical digests & 6 unsafe bundles rejected / matched (sha256:784b2559aa4116979a0bbc42ce146f6e04e5f8f33f9dd8d8e42ab0d3eb77fba9 != sha256:4a7242ae36c10eeeb5ae7d26df7d20a099e7160180b862a36010a4c0a4d0e752) / evidence/m0/setup/setup_report.json
  - Worker isolation (NoNewPrivs=1, CapEff=0, network blocked, host mounts absent, /work/in EROFS, /tmp noexec EACCES) / all enforced / all enforced (exit 0) / evidence/m0/setup/setup_report.json
  - Resource limits (2s timeout kills 15s sleep; 4096B output cap truncates 40KB spam) / killed & truncated / exit 124 timed_out=True & truncated=True / evidence/m0/setup/setup_report.json
  - Approved §8 primary contract digest (auth_v1_lightweight) / frozen / sha256:cd2bb2a12803eadd0264a1a562682a65ba4c5796e34b2e28faf1318bfdfd838b / fixtures/authorization/manifest.json
Limitations, unresolved decisions or blocker:
  - Host Docker Desktop daemon is stopped; WSL2 Linux namespace + pivot_root isolation into digest-pinned Ubuntu 24.04 rootfs is active and verified for all M0-M4 workers.
  - Stronger normal_behavior JML contract (auth_v1_normal_behavior) is marked experimental_pending_spec_owner_approval per M0-01 instructions.
Next eligible ticket and what its owner needs:
  - M0-02 (Z3 expression experiment) and M0-03 (OpenJML Java source experiment) are BOTH eligible in parallel.
  - Both owners receive worker/runner.py, worker/image-lock.json (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f), fixtures/authorization/manifest.json, and approved contract digest sha256:cd2bb2a12803eadd0264a1a562682a65ba4c5796e34b2e28faf1318bfdfd838b.
```
