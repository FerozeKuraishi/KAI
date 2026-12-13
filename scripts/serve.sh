#!/usr/bin/env bash
# Portable service launcher for headless kai-verifier (M5-06).
# Derives KAI_ROOT from environment or script location — no hardcoded checkout path.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export KAI_ROOT="${KAI_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
export KAI_WORKER_BASE="${KAI_WORKER_BASE:-${HOME}/.local/share/kai-worker}"
export PYTHONDONTWRITEBYTECODE=1

PY="${KAI_PYTHON:-${KAI_WORKER_BASE}/rootfs-m0-v1/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12}"
if [[ ! -x "${PY}" ]]; then
  if command -v python3.12 >/dev/null 2>&1; then
    PY="$(command -v python3.12)"
  else
    echo "ERROR: Python 3.12 not found at ${PY}. Install rootfs-m0-v1 or set KAI_PYTHON." >&2
    exit 1
  fi
fi

PYLIBS="${KAI_WORKER_BASE}/rootfs-m0-v1/opt/pylibs"
if [[ -d "${PYLIBS}" ]]; then
  export PYTHONPATH="${PYLIBS}:${KAI_ROOT}/src:${KAI_ROOT}${PYTHONPATH:+:${PYTHONPATH}}"
else
  export PYTHONPATH="${KAI_ROOT}/src:${KAI_ROOT}${PYTHONPATH:+:${PYTHONPATH}}"
fi

HOST="${KAI_HOST:-127.0.0.1}"
PORT="${KAI_PORT:-8000}"

cd "${KAI_ROOT}"
exec "${PY}" -m uvicorn kai_verifier.api:app --host "${HOST}" --port "${PORT}" "$@"
