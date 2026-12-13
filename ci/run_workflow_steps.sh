#!/usr/bin/env bash
# Executes the exact gate steps from ci/github-actions-kai-gate.yml (M5-02 verification).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KAI_ROOT="${KAI_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
READY_ATTEMPTS="${KAI_READY_ATTEMPTS:-30}"
READY_SLEEP_SEC="${KAI_READY_SLEEP_SEC:-1}"
PY="${KAI_PYTHON:-python3}"

cd "${KAI_ROOT}"

# Step 1: Fail if KAI_API_URL is empty
if [ -z "${KAI_API_URL:-}" ]; then
  echo "::error::KAI_API_URL is not set. Please configure the repository variable."
  exit 1
fi

# Step 2: Wait for KAI service readiness
ready=0
for _ in $(seq 1 "${READY_ATTEMPTS}"); do
  if curl -fsS "${KAI_API_URL}/ready" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep "${READY_SLEEP_SEC}"
done
if [ "${ready}" -ne 1 ]; then
  echo "::error::KAI service did not become ready within 30 seconds."
  exit 1
fi

# Step 3: Gate critical Java & SQL obligations on strict deductive proof policy
"${PY}" ci/kai_ci_gate.py \
  --url "${KAI_API_URL}" \
  --policy strict_deductive \
  --request evaluation/cases/dev_oj_01_auth_ok.json

"${PY}" ci/kai_ci_gate.py \
  --url "${KAI_API_URL}" \
  --policy strict_deductive \
  --request evaluation/cases/dev_sql_01_tenant_ok.json

# Step 4: Gate infrastructure & config bundles on explicit concrete-instance policy
"${PY}" ci/kai_ci_gate.py \
  --url "${KAI_API_URL}" \
  --policy allow_concrete_instance \
  --request evaluation/cases/dev_tf_01_private_db_ok.json

echo "CI_WORKFLOW_ALL_GATES_PASSED"
