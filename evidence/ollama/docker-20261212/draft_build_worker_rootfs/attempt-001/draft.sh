#!/usr/bin/env bash
# Build worker rootfs images for KAI container
set -euo pipefail

export PYTHONDONTWRITEBYTECODE=1

inputs_dir="$1"
out_dir="$2"
repo_dir="$3"

# Verify all four input hashes with `sha256sum -c` before using any of them.
echo "9e5212c621bea2295dc0d73a237e48ef578e337214dbaee1142cc132d2450841  ${inputs_dir}/ubuntu-noble-oci-amd64-root.tar.gz" | sha256sum -c -
echo "e1abe989d7e14c0d2b50e67fa15199e880fc83b67249e78594541b8e4d271c9a  ${inputs_dir}/openjml-ubuntu-24.04-21.0.30.zip" | sha256sum -c -
echo "22034760075b92487b326da5aa1a2a3e1917e2e766c12c0fd466fccda77013c7  ${inputs_dir}/uv-x86_64-unknown-linux-gnu.tar.gz" | sha256sum -c -
echo "3985fb4814b3860511beac516f59c5509eee9fdc83dbe910b67f3999f743b901  ${inputs_dir}/opa_linux_amd64_static" | sha256sum -c -

# Extract uv to a temp dir (strip 1 component).
uv_bin_dir=$(mktemp -d)
tar -xzf "${inputs_dir}/uv-x86_64-unknown-linux-gnu.tar.gz" -C "${uv_bin_dir}" --strip-components=1

# m0 = <out-dir>/rootfs-m0-v1: extract the noble tar with
# --no-same-owner --no-same-permissions --exclude='dev/*' --exclude='./dev/*'.
m0="${out_dir}/rootfs-m0-v1"
mkdir -p "${m0}"
tar --no-same-owner --no-same-permissions -xzf "${inputs_dir}/ubuntu-noble-oci-amd64-root.tar.gz" -C "${m0}" \
    --exclude='dev/*' --exclude='./dev/*'

# Install Python 3.12.8
UV_PYTHON_INSTALL_DIR="${m0}/opt/uv-python"
"${uv_bin_dir}/uv" python install 3.12.8
py312=$(find "${m0}/opt/uv-python" -maxdepth 3 -type f -name python3.12 | head -n 1)

# Extract the OpenJML zip into <m0>/opt/openjml with that python, preserving symlinks
# and file permission bits, exactly as build_rootfs.sh does.
"${py312}" - <<'PY'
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

# mkdir dev proc tmp opt work/in work/scratch .oldroot inside m0.
mkdir -p "${m0}/dev" "${m0}/proc" "${m0}/tmp" "${m0}/opt" \
         "${m0}/work/in" "${m0}/work/scratch" "${m0}/.oldroot"

# Install Python packages
"${uv_bin_dir}/uv" pip install --python "${py312}" --target "${m0}/opt/pylibs" --constraint "${repo_dir}/docker/constraints.txt" \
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

# Remove every __pycache__ under m0; chmod -R a+rX <m0>/opt.
find "${m0}/opt/pylibs" -name "__pycache__" -type d -exec rm -rf {} +
chmod -R a+rX "${m0}/opt"

# m2 = <out-dir>/rootfs-m2-v1: cp -a of m0, then install -D -m 0755 OPA to <m2>/opt/opa; check the first line of `opa version` is `Version: 1.0.0`
m2="${out_dir}/rootfs-m2-v1"
cp -a "${m0}/." "${m2}/"
install -D -m 0755 "${inputs_dir}/opa_linux_amd64_static" "${m2}/opt/opa/opa"
opa_reported="$("${m2}/opt/opa/opa" version)"
if [ "${opa_reported%%$'\n'*}" != "Version: 1.0.0" ]; then
    echo "Unexpected OPA version output" >&2
    exit 1
fi

# Compute both digests with <py> <repo-dir>/worker/rootfs_digest.py, read locked digests
# from <repo-dir>/worker/image-lock.json (capability_images.<id>.rootfs_digest), and write
# <out-dir>/BUILD-DIGESTS.json with, per image: built, locked, match (bool).
declare -A digests
for image_id in rootfs-m0-v1 rootfs-m2-v1; do
    rootfs="${out_dir}/${image_id}"
    built_digest="$("${py312}" "${repo_dir}/worker/rootfs_digest.py" "${rootfs}")"
    locked_digest=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["capability_images"]["'"${image_id}"'"]["rootfs_digest"])' "${repo_dir}/worker/image-lock.json")
    match="true"
    if [ "${built_digest}" != "${locked_digest}" ]; then
        match="false"
    fi
    digests["${image_id}"]="built=${built_digest}, locked=${locked_digest}, match=${match}"
done

# Write BUILD-DIGESTS.json
cat > "${out_dir}/BUILD-DIGESTS.json" <<EOF
{
  "rootfs-m0-v1": ${digests[rootfs-m0-v1]},
  "rootfs-m2-v1": ${digests[rootfs-m2-v1]}
}
EOF

# If env KAI_REQUIRE_LOCKED_DIGEST=1 and any image does not match, exit 3. Default 0:
# report only (the locked digests have known drift, see evidence/m5/M5-01/README.md).
if [ "${KAI_REQUIRE_LOCKED_DIGEST:-0}" -eq 1 ]; then
    for image_id in rootfs-m0-v1 rootfs-m2-v1; do
        if [ "${digests[${image_id}]#*, match=}" != "true" ]; then
            echo "Digest mismatch for ${image_id}" >&2
            exit 3
        fi
    done
fi

# Never modify image-lock.json.
