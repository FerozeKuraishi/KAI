```yaml
# Example GitHub Actions workflow consuming the KAI headless formal verification API (M4-01)
# This workflow calls an existing KAI service because GitHub-hosted runners do not provide
# the pinned worker rootfs images and unprivileged user namespaces required to start the service.
name: KAI Formal Verification Gate

on:
  pull_request:
  push:
    branches: [main, master]

jobs:
  kai-verify:
    runs-on: ubuntu-24.04
    env:
      KAI_API_URL: ${{ vars.KAI_API_URL }}
      KAI_API_TOKEN: ${{ secrets.KAI_API_TOKEN }}
    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Fail if KAI_API_URL is empty
        run: |
          if [ -z "$KAI_API_URL" ]; then
            echo "::error::KAI_API_URL is not set. Please configure the repository variable."
            exit 1
          fi

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.12'

      - name: Install dependencies
        run: |
          set -euo pipefail
          pip install -e .

      - name: Wait for KAI service readiness
        run: |
          set -euo pipefail
          ready=0
          for i in $(seq 1 30); do
            if curl -fsS "$KAI_API_URL/ready" >/dev/null; then
              ready=1
              break
            fi
            sleep 1
          done
          if [ "$ready" -ne 1 ]; then
            echo "::error::KAI service did not become ready within 30 seconds."
            exit 1
          fi

      - name: Gate critical Java & SQL obligations on strict deductive proof policy
        run: |
          set -euo pipefail
          python3 ci/kai_ci_gate.py \
            --url "$KAI_API_URL" \
            --policy strict_deductive \
            --request evaluation/cases/dev_oj_01_auth_ok.json
          python3 ci/kai_ci_gate.py \
            --url "$KAI_API_URL" \
            --policy strict_deductive \
            --request evaluation/cases/dev_sql_01_tenant_ok.json

      - name: Gate infrastructure & config bundles on explicit concrete-instance policy
        run: |
          set -euo pipefail
          python3 ci/kai_ci_gate.py \
            --url "$KAI_API_URL" \
            --policy allow_concrete_instance \
            --request evaluation/cases/dev_tf_01_private_db_ok.json
```