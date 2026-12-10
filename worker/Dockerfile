# syntax=docker/dockerfile:1
# OCI parity recipe matching worker/build_rootfs.sh (Ubuntu 24.04 + CPython 3.12.8 + Z3 4.13.4 + OpenJML 21.0.30)
FROM ubuntu:24.04@sha256:80dd3c3b9c6cecb9f1667e9290b3bc61b78c2678c02cbdae5f0fea92cc6734ab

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

RUN useradd -r -u 10001 -g nogroup -d /work/scratch -s /usr/sbin/nologin kaiworker \
    && mkdir -p /work/in /work/scratch \
    && chown -R 10001:65534 /work

USER 10001:65534
WORKDIR /work/scratch
