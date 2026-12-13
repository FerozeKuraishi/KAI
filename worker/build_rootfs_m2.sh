#!/usr/bin/env bash
# Build the rootfs-m2-v1 capability image (rootfs-m0-v1 plus OPA 1.0.0) in a staging directory
# and compare its KAI-ROOTFS-V1 digest with worker/image-lock.json (M5-01).
#
# Never modifies worker/image-lock.json or the installed image. Exit codes: 0 digest matches
# the lock, 3 digest differs (record and explain the difference before any re-pin), other
# nonzero values are build failures.
#
# Environment:
#   KAI_BUILD_CACHE   artifact cache (default ~/.cache/kai-build); must hold opa_linux_amd64_static
#   KAI_WORKER_BASE   installed images (default ~/.local/share/kai-worker); rootfs-m0-v1 is the base
#   KAI_STAGING_DIR   empty or absent staging directory (default: a new mktemp directory)
#   KAI_INSTALL_TO    optional: after a digest match, copy the staged image to this new path
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CACHE_DIR="${KAI_BUILD_CACHE:-${HOME}/.cache/kai-build}"
IMG_BASE="${KAI_WORKER_BASE:-${HOME}/.local/share/kai-worker}"
IMAGE_ID="rootfs-m2-v1"
BASE_ROOTFS="${IMG_BASE}/rootfs-m0-v1"

OPA_VER="1.0.0"
OPA_ARTIFACT="opa_linux_amd64_static"
# From https://github.com/open-policy-agent/opa/releases/download/v1.0.0/opa_linux_amd64_static.sha256
OPA_SHA="3985fb4814b3860511beac516f59c5509eee9fdc83dbe910b67f3999f743b901"

if [ ! -x "${BASE_ROOTFS}/opt/openjml/openjml" ]; then
    echo "Base image not found: ${BASE_ROOTFS} (build rootfs-m0-v1 first)" >&2
    exit 1
fi

( cd "${CACHE_DIR}" && echo "${OPA_SHA}  ${OPA_ARTIFACT}" | sha256sum -c - )

if [ -n "${KAI_STAGING_DIR:-}" ]; then
    STAGING_DIR="${KAI_STAGING_DIR}"
    mkdir -p "${STAGING_DIR}"
    if [ -n "$(ls -A "${STAGING_DIR}")" ]; then
        echo "KAI_STAGING_DIR must be empty: ${STAGING_DIR}" >&2
        exit 1
    fi
else
    mkdir -p "${HOME}/.cache"
    STAGING_DIR="$(mktemp -d "${HOME}/.cache/kai-staging-${IMAGE_ID}.XXXXXX")"
fi
ROOTFS="${STAGING_DIR}/${IMAGE_ID}"
mkdir "${ROOTFS}"

cp -a "${BASE_ROOTFS}/." "${ROOTFS}/"
# Bytecode caches are not part of a reproducible image (they record source mtimes).
find "${ROOTFS}" -name "__pycache__" -type d -prune -exec rm -rf {} +

install -D -m 0755 "${CACHE_DIR}/${OPA_ARTIFACT}" "${ROOTFS}/opt/opa/opa"
OPA_REPORTED="$("${ROOTFS}/opt/opa/opa" version)"
echo "${OPA_REPORTED%%$'\n'*}"
if [ "${OPA_REPORTED%%$'\n'*}" != "Version: ${OPA_VER}" ]; then
    echo "Unexpected OPA version output" >&2
    exit 1
fi

BUILT_DIGEST="$(python3 "${SCRIPT_DIR}/rootfs_digest.py" "${ROOTFS}")"
LOCKED_DIGEST="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["capability_images"]["rootfs-m2-v1"]["rootfs_digest"])' "${SCRIPT_DIR}/image-lock.json")"

echo "STAGED_ROOTFS=${ROOTFS}"
echo "OPA_VERSION=${OPA_VER} OPA_SHA256=sha256:${OPA_SHA}"
echo "BUILT_DIGEST=${BUILT_DIGEST}"
echo "LOCKED_DIGEST=${LOCKED_DIGEST}"

if [ "${BUILT_DIGEST}" != "${LOCKED_DIGEST}" ]; then
    echo "DIGEST_MISMATCH: record and explain before any re-pin; staged image left at ${ROOTFS}" >&2
    exit 3
fi

if [ -n "${KAI_INSTALL_TO:-}" ]; then
    if [ -e "${KAI_INSTALL_TO}" ]; then
        echo "KAI_INSTALL_TO already exists: ${KAI_INSTALL_TO}" >&2
        exit 1
    fi
    cp -a "${ROOTFS}" "${KAI_INSTALL_TO}"
    echo "INSTALLED=${KAI_INSTALL_TO}"
fi
echo "DIGEST_MATCH"
