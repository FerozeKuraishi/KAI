#!/usr/bin/env bash
# Portable Python runner for KAI tests, M0 experiments, M1/M4 release gates, and M3 replays (M5-06).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export KAI_ROOT="${KAI_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
export KAI_WORKER_BASE="${KAI_WORKER_BASE:-${HOME}/.local/share/kai-worker}"
export PYTHONDONTWRITEBYTECODE=1

PY="${KAI_PYTHON:-${KAI_WORKER_BASE}/rootfs-m0-v1/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12}"
if [[ ! -x "${PY}" ]]; then
  PY="$(command -v python3.12 || command -v python3)"
fi

PYLIBS="${KAI_WORKER_BASE}/rootfs-m0-v1/opt/pylibs"
if [[ -d "${PYLIBS}" ]]; then
  export PYTHONPATH="${PYLIBS}:${KAI_ROOT}/src:${KAI_ROOT}${PYTHONPATH:+:${PYTHONPATH}}"
else
  export PYTHONPATH="${KAI_ROOT}/src:${KAI_ROOT}${PYTHONPATH:+:${PYTHONPATH}}"
fi

cd "${KAI_ROOT}"
exec "${PY}" "$@"
