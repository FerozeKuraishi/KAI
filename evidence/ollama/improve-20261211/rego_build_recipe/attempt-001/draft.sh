#!/usr/bin/env bash
# Build and pin the immutable KAI M2 Ubuntu 24.04 worker rootfs from rootfs-m0-v1 plus OPA 1.0.0.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CACHE_DIR="${KAI_BUILD_CACHE:-${HOME}/.cache/kai-build}"
STAGING_DIR="${KAI_STAGING_DIR:-$(mktemp -d "${CACHE_DIR}/staging.XXXXXX")}"
IMG_BASE="${KAI_WORKER_BASE:-${HOME}/.local/share/kai-worker}"
IMAGE_ID="rootfs-m2-v1"
ROOTFS_M0="${IMG_BASE}/rootfs-m0-v1"
ROOTFS="${STAGING_DIR}/${IMAGE_ID}"
OPA_BIN="opa_linux_amd64_static"
OPA_SHA="3985fb4814b3860511beac516f59c5509eee9fdc83dbe910b67f3999f743b901"

cd "${CACHE_DIR}"
echo "${OPA_SHA}  ${OPA_BIN}" | sha256sum -c -

mkdir -p "${ROOTFS}"
cp -a "${ROOTFS_M0}/." "${ROOTFS}"
find "${ROOTFS}" -name "__pycache__" -type d -exec rm -rf {} +

cp "${CACHE_DIR}/${OPA_BIN}" "${ROOTFS}/opt/opa/opa"
chmod 0755 "${ROOTFS}/opt/opa/opa"

ROOTFS_DIGEST="$(python3 worker/rootfs_digest.py "${ROOTFS}")"

EXPECTED_DIGEST="$(python3 -c 'import json; print(json.load(open("worker/image-lock.json"))["capability_images"]["rootfs-m2-v1"]["rootfs_digest"])')"

echo "Computed digest: ${ROOTFS_DIGEST}"
echo "Expected digest: ${EXPECTED_DIGEST}"

if [ "${ROOTFS_DIGEST}" == "${EXPECTED_DIGEST}" ]; then
    exit 0
else
    exit 3
fi
