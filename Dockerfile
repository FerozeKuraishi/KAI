# syntax=docker/dockerfile:1
# KAI verifier service plus its two worker rootfs images (rootfs-m0-v1, rootfs-m2-v1).
# Each verification still runs in the per-run unshare/pivot_root sandbox from worker/runner.py,
# nested inside this container; see docker/README.md for the run options that requires.
#
# Build (from WSL, with the pinned artifacts in ~/.cache/kai-build):
#   docker build --build-context kai-build="$HOME/.cache/kai-build" -t kai-verifier:dev .

ARG BASE_IMAGE=ubuntu:24.04@sha256:80dd3c3b9c6cecb9f1667e9290b3bc61b78c2678c02cbdae5f0fea92cc6734ab

FROM ${BASE_IMAGE} AS worker-images
ENV PYTHONDONTWRITEBYTECODE=1
COPY worker/ /build/repo/worker/
COPY docker/ /build/repo/docker/
ARG KAI_REQUIRE_LOCKED_DIGEST=0
# The pinned inputs are bind-mounted read-only, never copied into a layer; the script checks
# their SHA-256 before using them. uv downloads CPython 3.12.8 and the wheels (network needed).
RUN --mount=type=bind,from=kai-build,target=/in-cache,readonly \
    KAI_REQUIRE_LOCKED_DIGEST="${KAI_REQUIRE_LOCKED_DIGEST}" \
    bash /build/repo/docker/build_worker_rootfs.sh /in-cache /opt/kai-worker /build/repo

FROM ${BASE_IMAGE}
LABEL org.opencontainers.image.title="kai-verifier" \
      org.opencontainers.image.description="KAI headless formal verification service with pinned worker images"

RUN groupadd -g 10001 kai \
    && useradd -u 10001 -g 10001 -m -d /home/kai -s /usr/sbin/nologin kai

COPY --from=worker-images /opt/kai-worker /opt/kai-worker
COPY src/ /app/src/
COPY worker/ /app/worker/
# Replace the repository lock with one naming the digests built above (see BUILD-DIGESTS.json).
COPY --from=worker-images /opt/kai-worker/image-lock.json /app/worker/image-lock.json
COPY tools/ /app/tools/
COPY pyproject.toml /app/

ENV KAI_WORKER_BASE=/opt/kai-worker \
    HOME=/home/kai \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/kai-worker/rootfs-m0-v1/opt/pylibs:/app/src:/app

USER 10001:10001
WORKDIR /app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["/opt/kai-worker/rootfs-m0-v1/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).read()"]

CMD ["/opt/kai-worker/rootfs-m0-v1/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12", "-m", "uvicorn", "kai_verifier.api:app", "--host", "0.0.0.0", "--port", "8000"]
