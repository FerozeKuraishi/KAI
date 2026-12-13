# syntax=docker/dockerfile:1

# stage `worker-images` FROM the pinned base; `RUN --mount=type=bind,from=kai-build,target=/in-cache`
# (no COPY of the 490 MB zip into a layer) plus COPY of worker/ and docker/ to /build/repo; run
# `bash /build/repo/docker/build_worker_rootfs.sh /in-cache /opt/kai-worker /build/repo`. Build arg KAI_REQUIRE_LOCKED_DIGEST
# (default 0) passed through.
FROM ubuntu:24.04@sha256:80dd3c3b9c6cecb9f1667e9290b3bc61b78c2678c02cbdae5f0fea92cc6734ab AS worker-images

ENV DEBIAN_FRONTEND=noninteractive \
    PATH="/opt/openjml:/opt/venv/bin:/usr/bin:/bin" \
    HOME="/work/scratch" \
    TMPDIR="/tmp" \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl python3 python3-venv unzip \
    && rm -rf /var/lib/apt/lists/*

ARG OPENJML_VERSION=21.0.30
ARG OPENJML_SHA256=e1abe989d7e14c0d2b50e67fa15199e880fc83b67249e78594541b8e4d271c9a

RUN mkdir -p /opt/openjml \
    && curl -fL -o /tmp/openjml.zip \
        "https://github.com/OpenJML/OpenJML/releases/download/${OPENJML_VERSION}/openjml-ubuntu-24.04-${OPENJML_VERSION}.zip" \
    && echo "${OPENJML_SHA256}  /tmp/openjml.zip" | sha256sum -c - \
    && unzip -q /tmp/openjml.zip -d /opt/openjml \
    && rm -f /tmp/openjml.zip

RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir \
        "z3-solver==4.13.4.0" \
        "pydantic==2.10.3" \
        "sqlglot==25.34.0" \
        "ruamel.yaml==0.18.6" \
        "jsonschema==4.23.0" \
        "pytest==8.3.4"

COPY --from=kai-build / /in-cache
COPY worker/ /build/repo/worker/
COPY docker/ /build/repo/docker/

ARG KAI_REQUIRE_LOCKED_DIGEST=0
RUN --mount=type=bind,from=kai-build,target=/in-cache \
    bash /build/repo/docker/build_worker_rootfs.sh /in-cache /opt/kai-worker /build/repo

# final stage FROM the same pinned base: non-root user `kai` uid/gid 10001; COPY
# /opt/kai-worker from the builder; COPY src/, worker/, tools/ and pyproject.toml to /app;
# ENV KAI_WORKER_BASE=/opt/kai-worker, PYTHONDONTWRITEBYTECODE=1, PYTHONUNBUFFERED=1,
# PYTHONPATH=/opt/kai-worker/rootfs-m0-v1/opt/pylibs:/app/src:/app; USER 10001; WORKDIR /app;
# EXPOSE 8000; HEALTHCHECK on /health using the worker python and urllib (no curl in image);
# CMD exec-form uvicorn on 0.0.0.0:8000.
FROM ubuntu:24.04@sha256:80dd3c3b9c6cecb9f1667e9290b3bc61b78c2678c02cbdae5f0fea92cc6734ab

ENV DEBIAN_FRONTEND=noninteractive \
    PATH="/opt/openjml:/opt/venv/bin:/usr/bin:/bin" \
    HOME="/work/scratch" \
    TMPDIR="/tmp" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    KAI_WORKER_BASE=/opt/kai-worker \
    PYTHONPATH=/opt/kai-worker/rootfs-m0-v1/opt/pylibs:/app/src:/app

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl python3 python3-venv unzip \
    && rm -rf /var/lib/apt/lists/*

COPY --from=worker-images /opt/kai-worker /opt/kai-worker
COPY src/ /app/src/
COPY worker/ /app/worker/
COPY tools/ /app/tools/
COPY pyproject.toml /app/

RUN useradd -r -u 10001 -g nogroup -d /work/scratch -s /usr/sbin/nologin kai \
    && mkdir -p /work/in /work/scratch \
    && chown -R 10001:65534 /work

USER 10001:65534
WORKDIR /app

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD /opt/kai-worker/rootfs-m0-v1/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12 -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health').read()"

EXPOSE 8000

CMD ["/opt/kai-worker/rootfs-m0-v1/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12", "-m", "uvicorn", "kai_verifier.api:app", "--host", "0.0.0.0", "--port", "8000"]
