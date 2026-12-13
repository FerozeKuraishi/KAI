# KAI Self-Hosted & Containerized CI Recipe (`M5-02`)

`ci/github-actions-kai-gate.yml` gates pull requests against a running `kai-verifier` service over HTTP (`KAI_API_URL` and `KAI_API_TOKEN`).

---

## Option A — Containerized KAI Host (Recommended for Linux / WSL2 CI Hosts)

Requires Docker on a Linux host (or WSL2) where unprivileged user namespaces are enabled (`sysctl kernel.unprivileged_userns_clone=1`, and on Ubuntu 24.04+ `sysctl kernel.apparmor_restrict_unprivileged_userns=0` or `--security-opt apparmor=unconfined`).

```bash
# 1. Build from verified cached artifacts (~/.cache/kai-build)
docker build --build-context kai-build="$HOME/.cache/kai-build" -t kai-verifier:dev .

# 2. Start headless kai-verifier (and optional kai-workbench on :8080)
KAI_API_TOKEN="replace-with-strong-random-token" docker compose up -d kai-verifier

# 3. Verify readiness (must return HTTP 200 READY across all 7 capabilities)
curl -fsS http://127.0.0.1:8000/ready
```

---

## Option B — Native Linux / WSL2 Self-Hosted Runner (No Docker)

1. Populate `$HOME/.cache/kai-build` with the four SHA-256-pinned archives listed in `README.md` (`ubuntu-noble-oci-amd64-root.tar.gz`, `openjml-ubuntu-24.04-21.0.30.zip`, `uv-x86_64-unknown-linux-gnu.tar.gz`, `opa_linux_amd64_static`).
2. Build `rootfs-m0-v1` and `rootfs-m2-v1`, then start the service via the portable wrapper:
   ```bash
   KAI_API_TOKEN="replace-with-strong-random-token" KAI_HOST=127.0.0.1 KAI_PORT=8000 bash scripts/serve.sh
   ```

---

## GitHub Actions Configuration & Local Workflow Verification

1. Set repository variable `KAI_API_URL` (for example `https://kai-internal.example.com` or `http://127.0.0.1:8000` on a self-hosted runner).
2. Set repository secret `KAI_API_TOKEN` matching the server's `KAI_API_TOKEN`.
3. To test all three workflow outcomes locally (`ready`, `unset URL`, `not-ready 503`):
   ```bash
   bash scripts/run_python.sh scripts/verify_m5_02_ci_workflow.py
   ```
   Logs are recorded in `evidence/m5/M5-02/`.
