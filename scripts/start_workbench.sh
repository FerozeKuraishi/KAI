#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KAI_ROOT="${KAI_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
export KAI_ROOT
export PYTHONDONTWRITEBYTECODE=1
WORKER_BASE="${KAI_WORKER_BASE:-${HOME}/.local/share/kai-worker}"
PY="${WORKER_BASE}/rootfs-m0-v1/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12"

if [[ ! -x "${PY}" ]]; then
  echo "ERROR: Worker Python not found at ${PY}. Build rootfs-m0-v1 first." >&2
  exit 1
fi

export PYTHONPATH="${WORKER_BASE}/rootfs-m0-v1/opt/pylibs:${KAI_ROOT}/src:${KAI_ROOT}"
export KAI_VERIFIER_URL="${KAI_VERIFIER_URL:-http://127.0.0.1:8000}"
VERIFIER_PORT="${KAI_VERIFIER_PORT:-8000}"
WORKBENCH_PORT="${KAI_WORKBENCH_PORT:-8080}"

STARTED_VERIFIER_PID=""
cleanup() {
  if [[ -n "${STARTED_VERIFIER_PID}" ]] && kill -0 "${STARTED_VERIFIER_PID}" 2>/dev/null; then
    kill "${STARTED_VERIFIER_PID}" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

cd "${KAI_ROOT}"

if ! "${PY}" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${VERIFIER_PORT}/health', timeout=1.5)" >/dev/null 2>&1; then
  echo "[KAI] Starting headless kai-verifier on http://127.0.0.1:${VERIFIER_PORT} ..."
  "${PY}" -m uvicorn kai_verifier.api:app --host 127.0.0.1 --port "${VERIFIER_PORT}" --log-level warning &
  STARTED_VERIFIER_PID="$!"
  for _ in $(seq 1 30); do
    if "${PY}" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${VERIFIER_PORT}/health', timeout=1.5)" >/dev/null 2>&1; then
      break
    fi
    sleep 0.25
  done
else
  echo "[KAI] Reusing running kai-verifier at http://127.0.0.1:${VERIFIER_PORT}"
fi

echo "[KAI] Live Workbench ready at: http://127.0.0.1:${WORKBENCH_PORT}"
exec "${PY}" -m uvicorn tools.workbench.server:app --host 127.0.0.1 --port "${WORKBENCH_PORT}" --log-level info
