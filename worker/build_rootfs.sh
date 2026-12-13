#!/usr/bin/env bash
# Build the KAI M0 Ubuntu 24.04 worker rootfs (rootfs-m0-v1) from SHA-256-verified cached artifacts.
#
# Supports two modes (M0-01 / M5-01):
#   1. Default install mode: builds under ${KAI_WORKER_BASE:-~/.local/share/kai-worker}/rootfs-m0-v1
#      and updates worker/image-lock.json ONLY when --update-lock is explicitly passed.
#   2. Clean staging mode (--staging or KAI_STAGING_DIR set): builds inside an empty staging
#      directory using pinned wheel constraints (docker/constraints.txt), computes KAI-ROOTFS-V1
#      digest via worker/rootfs_digest.py, and compares it against worker/image-lock.json without
#      modifying either the live installed image or worker/image-lock.json (exit 0 match, exit 3 mismatch).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
CACHE_DIR="${KAI_BUILD_CACHE:-${HOME}/.cache/kai-build}"
IMG_BASE="${KAI_WORKER_BASE:-${HOME}/.local/share/kai-worker}"
IMAGE_ID="rootfs-m0-v1"
UV_BIN_DIR="${CACHE_DIR}/uv-bin"
CONSTRAINTS_FILE="${REPO_ROOT}/docker/constraints.txt"

STAGING_MODE=0
UPDATE_LOCK=0
for arg in "$@"; do
  case "${arg}" in
    --staging) STAGING_MODE=1 ;;
    --update-lock) UPDATE_LOCK=1 ;;
    *) echo "Unknown argument: ${arg} (expected --staging or --update-lock)" >&2; exit 2 ;;
  esac
done

if [ -n "${KAI_STAGING_DIR:-}" ]; then
  STAGING_MODE=1
fi

OPENJML_VER="21.0.30"
OPENJML_ZIP="openjml-ubuntu-24.04-${OPENJML_VER}.zip"
OPENJML_SHA="e1abe989d7e14c0d2b50e67fa15199e880fc83b67249e78594541b8e4d271c9a"

NOBLE_TAR="ubuntu-noble-oci-amd64-root.tar.gz"
NOBLE_SHA="9e5212c621bea2295dc0d73a237e48ef578e337214dbaee1142cc132d2450841"

UV_TAR="uv-x86_64-unknown-linux-gnu.tar.gz"
UV_SHA="22034760075b92487b326da5aa1a2a3e1917e2e766c12c0fd466fccda77013c7"

(
  cd "${CACHE_DIR}"
  echo "${OPENJML_SHA}  ${OPENJML_ZIP}" | sha256sum -c -
  echo "${NOBLE_SHA}  ${NOBLE_TAR}" | sha256sum -c -
  echo "${UV_SHA}  ${UV_TAR}" | sha256sum -c -
)

if [ "${STAGING_MODE}" -eq 1 ]; then
  if [ -n "${KAI_STAGING_DIR:-}" ]; then
    STAGE_PARENT="${KAI_STAGING_DIR}"
    mkdir -p "${STAGE_PARENT}"
    if [ -n "$(ls -A "${STAGE_PARENT}")" ]; then
      echo "KAI_STAGING_DIR must be empty: ${STAGE_PARENT}" >&2
      exit 1
    fi
  else
    mkdir -p "${HOME}/.cache"
    STAGE_PARENT="$(mktemp -d "${HOME}/.cache/kai-staging-${IMAGE_ID}.XXXXXX")"
  fi
  ROOTFS="${STAGE_PARENT}/${IMAGE_ID}"
else
  mkdir -p "${IMG_BASE}"
  ROOTFS="${IMG_BASE}/${IMAGE_ID}"
fi

mkdir -p "${UV_BIN_DIR}"
tar -xzf "${CACHE_DIR}/${UV_TAR}" -C "${UV_BIN_DIR}" --strip-components=1

if [ "${STAGING_MODE}" -eq 1 ] || [ ! -x "${ROOTFS}/opt/openjml/openjml" ]; then
  rm -rf "${ROOTFS}"
  mkdir -p "${ROOTFS}"
  tar --no-same-owner --no-same-permissions -xzf "${CACHE_DIR}/${NOBLE_TAR}" -C "${ROOTFS}" \
      --exclude='dev/*' --exclude='./dev/*'

  python3 - "${CACHE_DIR}/${OPENJML_ZIP}" "${ROOTFS}/opt/openjml" <<'PY'
import os, stat, sys, zipfile
zip_path, dest = sys.argv[1], sys.argv[2]
os.makedirs(dest, exist_ok=True)
with zipfile.ZipFile(zip_path, "r") as zf:
    for info in zf.infolist():
        target = os.path.join(dest, info.filename)
        if info.is_dir():
            os.makedirs(target, exist_ok=True)
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        perm = (info.external_attr >> 16) & 0o7777
        if stat.S_ISLNK(info.external_attr >> 16):
            link_target = zf.read(info).decode("utf-8")
            if os.path.lexists(target):
                os.unlink(target)
            os.symlink(link_target, target)
        else:
            with zf.open(info) as src, open(target, "wb") as dst:
                dst.write(src.read())
            if perm:
                os.chmod(target, perm & 0o777)
PY
fi

mkdir -p "${ROOTFS}/dev" "${ROOTFS}/proc" "${ROOTFS}/tmp" "${ROOTFS}/opt" \
         "${ROOTFS}/work/in" "${ROOTFS}/work/scratch" "${ROOTFS}/.oldroot"

export PYTHONDONTWRITEBYTECODE=1
export UV_PYTHON_INSTALL_DIR="${ROOTFS}/opt/uv-python"
"${UV_BIN_DIR}/uv" python install 3.12.8
PY312="$(find "${ROOTFS}/opt/uv-python" -maxdepth 3 -type f -name python3.12 | head -n 1)"

if [ -f "${CONSTRAINTS_FILE}" ]; then
  "${UV_BIN_DIR}/uv" pip install --python "${PY312}" --target "${ROOTFS}/opt/pylibs" \
      --no-compile -r "${CONSTRAINTS_FILE}"
else
  "${UV_BIN_DIR}/uv" pip install --python "${PY312}" --target "${ROOTFS}/opt/pylibs" --no-compile \
      "fastapi==0.115.6" "httpx==0.28.1" "hypothesis==6.122.3" "jsonschema==4.23.0" \
      "pydantic==2.10.3" "pytest==8.3.4" "ruamel.yaml==0.18.6" "sqlglot==25.34.0" \
      "uvicorn==0.34.0" "z3-solver==4.13.4.0"
fi

find "${ROOTFS}" -name "__pycache__" -type d -prune -exec rm -rf {} +
chmod -R a+rX "${ROOTFS}/opt"

ROOTFS_DIGEST="$(python3 "${SCRIPT_DIR}/rootfs_digest.py" "${ROOTFS}")"
LOCKED_DIGEST="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["rootfs_digest"])' "${SCRIPT_DIR}/image-lock.json")"

echo "ROOTFS_PATH=${ROOTFS}"
echo "BUILT_DIGEST=${ROOTFS_DIGEST}"
echo "LOCKED_DIGEST=${LOCKED_DIGEST}"

if [ "${STAGING_MODE}" -eq 1 ]; then
  if [ "${ROOTFS_DIGEST}" != "${LOCKED_DIGEST}" ]; then
    echo "DIGEST_MISMATCH: record and explain before any re-pin; staged image left at ${ROOTFS}" >&2
    exit 3
  fi
  echo "DIGEST_MATCH"
  exit 0
fi

if [ "${UPDATE_LOCK}" -eq 1 ]; then
  python3 - "${SCRIPT_DIR}/image-lock.json" "${ROOTFS_DIGEST}" <<'PY'
import json, sys
lock_path, new_digest = sys.argv[1], sys.argv[2]
with open(lock_path, "r", encoding="utf-8") as f:
    lock = json.load(f)
lock["rootfs_digest"] = new_digest
if "capability_images" in lock and "rootfs-m0-v1" in lock["capability_images"]:
    lock["capability_images"]["rootfs-m0-v1"]["rootfs_digest"] = new_digest
with open(lock_path, "w", encoding="utf-8", newline="\n") as f:
    json.dump(lock, f, indent=2)
    f.write("\n")
PY
fi

echo "ROOTFS_READY digest=${ROOTFS_DIGEST}"
