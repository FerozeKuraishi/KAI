#!/usr/bin/env bash
# Build the KAI worker rootfs images (rootfs-m0-v1, rootfs-m2-v1) inside a container build.
# Same steps as worker/build_rootfs.sh and worker/build_rootfs_m2.sh, with every path taken
# from the arguments. Never modifies worker/image-lock.json.
#
# Usage: build_worker_rootfs.sh <inputs-dir> <out-dir> <repo-dir>
#   <inputs-dir>  the four pinned artifacts (checked against the hashes below before use)
#   <out-dir>     new or empty directory; receives rootfs-m0-v1/, rootfs-m2-v1/, BUILD-DIGESTS.json
#   <repo-dir>    holds worker/ (rootfs_digest.py, image-lock.json) and docker/constraints.txt
# Environment:
#   KAI_REQUIRE_LOCKED_DIGEST=1  exit 3 if a built digest differs from image-lock.json
#                                (default 0: report only; see evidence/m5/M5-01/README.md)
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1

if [ "$#" -ne 3 ]; then
    echo "usage: $0 <inputs-dir> <out-dir> <repo-dir>" >&2
    exit 2
fi
INPUTS="$(cd "$1" && pwd)"
OUT="$2"
REPO="$(cd "$3" && pwd)"

NOBLE_TAR="ubuntu-noble-oci-amd64-root.tar.gz"
OPENJML_ZIP="openjml-ubuntu-24.04-21.0.30.zip"
UV_TAR="uv-x86_64-unknown-linux-gnu.tar.gz"
OPA_BIN="opa_linux_amd64_static"

( cd "${INPUTS}" && sha256sum -c - <<EOF
9e5212c621bea2295dc0d73a237e48ef578e337214dbaee1142cc132d2450841  ${NOBLE_TAR}
e1abe989d7e14c0d2b50e67fa15199e880fc83b67249e78594541b8e4d271c9a  ${OPENJML_ZIP}
22034760075b92487b326da5aa1a2a3e1917e2e766c12c0fd466fccda77013c7  ${UV_TAR}
3985fb4814b3860511beac516f59c5509eee9fdc83dbe910b67f3999f743b901  ${OPA_BIN}
EOF
)

mkdir -p "${OUT}"
if [ -n "$(ls -A "${OUT}")" ]; then
    echo "out-dir must be empty: ${OUT}" >&2
    exit 1
fi
OUT="$(cd "${OUT}" && pwd)"
M0="${OUT}/rootfs-m0-v1"
M2="${OUT}/rootfs-m2-v1"

UV_DIR="$(mktemp -d)"
trap 'rm -rf "${UV_DIR}"' EXIT
tar -xzf "${INPUTS}/${UV_TAR}" -C "${UV_DIR}" --strip-components=1

# --- rootfs-m0-v1 -------------------------------------------------------------------------
mkdir "${M0}"
tar --no-same-owner --no-same-permissions -xzf "${INPUTS}/${NOBLE_TAR}" -C "${M0}" \
    --exclude='dev/*' --exclude='./dev/*'

UV_PYTHON_INSTALL_DIR="${M0}/opt/uv-python" "${UV_DIR}/uv" python install 3.12.8
PY312="${M0}/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12"
if [ ! -x "${PY312}" ]; then
    echo "CPython 3.12.8 not found at ${PY312}" >&2
    exit 1
fi

# OpenJML: keep symlinks and permission bits from the zip, as worker/build_rootfs.sh does.
"${PY312}" - "${INPUTS}/${OPENJML_ZIP}" "${M0}/opt/openjml" <<'PY'
import os, stat, sys, zipfile
archive, dest = sys.argv[1], sys.argv[2]
os.makedirs(dest, exist_ok=True)
with zipfile.ZipFile(archive, "r") as zf:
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

mkdir -p "${M0}/dev" "${M0}/proc" "${M0}/tmp" "${M0}/opt" \
         "${M0}/work/in" "${M0}/work/scratch" "${M0}/.oldroot"

"${UV_DIR}/uv" pip install --python "${PY312}" --target "${M0}/opt/pylibs" \
    --constraint "${REPO}/docker/constraints.txt" \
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

find "${M0}" -name "__pycache__" -type d -prune -exec rm -rf {} +
# Make the whole image readable (not writable) by the non-root service user, so the runtime
# digest check (KAI_ENFORCE_ROOTFS_DIGEST=1) can hash every file. The Ubuntu base ships a few
# root-only files (etc/shadow, etc/gshadow, etc/.pwd.lock); they hold no passwords. The
# KAI-ROOTFS-V1 digest covers paths and contents, not modes, so the digests do not change.
chmod -R a+rX "${M0}"

# --- rootfs-m2-v1 = rootfs-m0-v1 + OPA 1.0.0 ------------------------------------------------
mkdir "${M2}"
cp -a "${M0}/." "${M2}/"
install -D -m 0755 "${INPUTS}/${OPA_BIN}" "${M2}/opt/opa/opa"
OPA_REPORTED="$("${M2}/opt/opa/opa" version)"
if [ "${OPA_REPORTED%%$'\n'*}" != "Version: 1.0.0" ]; then
    echo "Unexpected OPA version output: ${OPA_REPORTED%%$'\n'*}" >&2
    exit 1
fi

# --- digests --------------------------------------------------------------------------------
M0_DIGEST="$("${PY312}" "${REPO}/worker/rootfs_digest.py" "${M0}")"
M2_DIGEST="$("${PY312}" "${REPO}/worker/rootfs_digest.py" "${M2}")"
"${PY312}" - "${REPO}/worker/image-lock.json" "${OUT}/BUILD-DIGESTS.json" \
    "rootfs-m0-v1=${M0_DIGEST}" "rootfs-m2-v1=${M2_DIGEST}" <<'PY'
import json, os, sys
lock_path, out_path, *pairs = sys.argv[1:]
lock = json.load(open(lock_path, encoding="utf-8"))
report = {"algorithm": "KAI-ROOTFS-V1", "images": {}}
for pair in pairs:
    image_id, built = pair.split("=", 1)
    locked = lock["capability_images"][image_id]["rootfs_digest"]
    report["images"][image_id] = {"built": built, "locked": locked, "match": built == locked}
report["all_match"] = all(v["match"] for v in report["images"].values())
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(report, f, indent=2)
    f.write("\n")
print(json.dumps(report, indent=2))

# The container's own lock: reports and cache keys must name the images actually in this
# container, so its copy of image-lock.json carries the built digests. The repository's pins
# are kept under container_build for comparison; the repository file itself is not changed.
container_lock = json.loads(json.dumps(lock))
built = {k: v["built"] for k, v in report["images"].items()}
container_lock["rootfs_digest"] = built[container_lock["image_id"]]
for image_id, digest in built.items():
    container_lock["capability_images"][image_id]["rootfs_digest"] = digest
container_lock["container_build"] = {
    "recipe": "docker/build_worker_rootfs.sh",
    "repository_lock_digests": {k: v["locked"] for k, v in report["images"].items()},
    "matches_repository_lock": report["all_match"],
}
with open(os.path.join(os.path.dirname(out_path), "image-lock.json"), "w", encoding="utf-8") as f:
    json.dump(container_lock, f, indent=2)
    f.write("\n")
PY

if [ "${KAI_REQUIRE_LOCKED_DIGEST:-0}" = "1" ] && ! grep -q '"all_match": true' "${OUT}/BUILD-DIGESTS.json"; then
    echo "DIGEST_MISMATCH: built worker images differ from worker/image-lock.json" >&2
    exit 3
fi
echo "WORKER_IMAGES_READY out=${OUT}"
