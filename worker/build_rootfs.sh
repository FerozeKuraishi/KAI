#!/usr/bin/env bash
# Build and pin the immutable KAI M0 Ubuntu 24.04 worker rootfs from SHA-256-verified cached artifacts.
# Separates dependency acquisition (~/.cache/kai-build) from offline verification runs.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CACHE_DIR="${KAI_BUILD_CACHE:-${HOME}/.cache/kai-build}"
IMG_BASE="${KAI_WORKER_BASE:-${HOME}/.local/share/kai-worker}"
IMAGE_ID="rootfs-m0-v1"
ROOTFS="${IMG_BASE}/${IMAGE_ID}"
UV_BIN_DIR="${CACHE_DIR}/uv-bin"

OPENJML_VER="21.0.30"
OPENJML_ZIP="openjml-ubuntu-24.04-${OPENJML_VER}.zip"
OPENJML_SHA="e1abe989d7e14c0d2b50e67fa15199e880fc83b67249e78594541b8e4d271c9a"

NOBLE_TAR="ubuntu-noble-oci-amd64-root.tar.gz"
NOBLE_SHA="9e5212c621bea2295dc0d73a237e48ef578e337214dbaee1142cc132d2450841"

UV_TAR="uv-x86_64-unknown-linux-gnu.tar.gz"
UV_SHA="22034760075b92487b326da5aa1a2a3e1917e2e766c12c0fd466fccda77013c7"

cd "${CACHE_DIR}"
echo "${OPENJML_SHA}  ${OPENJML_ZIP}" | sha256sum -c -
echo "${NOBLE_SHA}  ${NOBLE_TAR}" | sha256sum -c -
echo "${UV_SHA}  ${UV_TAR}" | sha256sum -c -

mkdir -p "${UV_BIN_DIR}" "${IMG_BASE}"
tar -xzf "${CACHE_DIR}/${UV_TAR}" -C "${UV_BIN_DIR}" --strip-components=1

if [ ! -x "${ROOTFS}/opt/openjml/openjml" ]; then
    rm -rf "${ROOTFS}"
    mkdir -p "${ROOTFS}"
    tar --no-same-owner --no-same-permissions -xzf "${CACHE_DIR}/${NOBLE_TAR}" -C "${ROOTFS}" \
        --exclude='dev/*' --exclude='./dev/*'

    python3 - <<'PY'
import os, stat, zipfile
cache = os.path.expanduser("~/.cache/kai-build/openjml-ubuntu-24.04-21.0.30.zip")
dest = os.path.expanduser("~/.local/share/kai-worker/rootfs-m0-v1/opt/openjml")
os.makedirs(dest, exist_ok=True)
with zipfile.ZipFile(cache, "r") as zf:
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

export UV_PYTHON_INSTALL_DIR="${ROOTFS}/opt/uv-python"
"${UV_BIN_DIR}/uv" python install 3.12.8
PY312="$(find "${ROOTFS}/opt/uv-python" -maxdepth 3 -type f -name python3.12 | head -n 1)"

"${UV_BIN_DIR}/uv" pip install --python "${PY312}" --target "${ROOTFS}/opt/pylibs" --upgrade \
    "fastapi==0.115.6" \
    "httpx==0.28.1" \
    "hypothesis==6.122.3" \
    "jsonschema==4.23.0" \
    "pydantic==2.10.3" \
    "pytest==8.3.4" \
    "ruamel.yaml==0.18.6" \
    "sqlglot==25.34.0" \
    "uvicorn==0.34.0" \
    "z3-solver==4.13.4.0"

find "${ROOTFS}/opt/pylibs" -name "__pycache__" -type d -exec rm -rf {} +
chmod -R a+rX "${ROOTFS}/opt"

# Compute deterministic content manifest digest over /opt and /usr/lib inside the rootfs
ROOTFS_DIGEST="$(python3 - <<'PY'
import hashlib, os
rootfs = os.path.expanduser("~/.local/share/kai-worker/rootfs-m0-v1")
h = hashlib.sha256()
h.update(b"KAI-ROOTFS-V1\x00")
entries = []
for dirpath, dirnames, filenames in os.walk(rootfs):
    dirnames.sort()
    rel_dir = os.path.relpath(dirpath, rootfs).replace("\\", "/")
    if rel_dir in (".oldroot", "proc", "tmp", "dev", "work", "work/in", "work/scratch"):
        dirnames[:] = []
        continue
    for fn in sorted(filenames):
        full = os.path.join(dirpath, fn)
        rel = os.path.relpath(full, rootfs).replace("\\", "/")
        if os.path.islink(full):
            entries.append((rel, b"SYMLINK:" + os.readlink(full).encode("utf-8")))
        elif os.path.isfile(full):
            with open(full, "rb") as f:
                entries.append((rel, hashlib.sha256(f.read()).digest()))
entries.sort(key=lambda x: x[0].encode("utf-8"))
for rel, digest in entries:
    rb = rel.encode("utf-8")
    h.update(len(rb).to_bytes(4, "big") + rb + digest)
print("sha256:" + h.hexdigest())
PY
)"

cat > "${SCRIPT_DIR}/image-lock.json" <<EOF
{
  "image_id": "${IMAGE_ID}",
  "rootfs_digest": "${ROOTFS_DIGEST}",
  "base_rootfs": {
    "artifact": "${NOBLE_TAR}",
    "distro": "Ubuntu 24.04 LTS (Noble)",
    "sha256": "sha256:${NOBLE_SHA}"
  },
  "tools": {
    "python": "3.12.8",
    "z3_solver": "4.13.4.0",
    "openjml": {
      "version": "${OPENJML_VER}",
      "artifact": "${OPENJML_ZIP}",
      "sha256": "sha256:${OPENJML_SHA}"
    },
    "uv_installer": {
      "artifact": "${UV_TAR}",
      "sha256": "sha256:${UV_SHA}"
    }
  }
}
EOF

echo "ROOTFS_READY digest=${ROOTFS_DIGEST}"
