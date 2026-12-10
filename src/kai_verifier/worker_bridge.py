"""Validated isolated worker bridge for KAI adapters (M1-02)."""
from __future__ import annotations

import os
from typing import Mapping, Sequence

from worker.runner import (
    WORKER_OPENJML,
    WORKER_PYTHON,
    WorkerLimits,
    WorkerResult,
    load_image_lock,
    run_in_worker,
)

WORKER_OPA = "/opt/opa/opa"

ALLOWED_PINNED_EXECUTABLES: frozenset[str] = frozenset(
    {
        WORKER_PYTHON,
        WORKER_OPENJML,
        WORKER_OPA,
    }
)

FORBIDDEN_TOOL_BASENAMES: frozenset[str] = frozenset(
    {
        "mvn",
        "mvnw",
        "gradle",
        "gradlew",
        "npm",
        "npx",
        "pnpm",
        "yarn",
        "pip",
        "pip3",
        "curl",
        "wget",
        "ssh",
        "scp",
        "terraform",
        "bash",
        "sh",
        "zsh",
    }
)


class UntrustedToolInvocationError(ValueError):
    """Raised when an adapter attempts to invoke an unpinned or forbidden executable."""


def validate_pinned_argv(argv: Sequence[str], allow_unpinned_for_test: bool = False) -> list[str]:
    if not argv or not isinstance(argv, (list, tuple)):
        raise UntrustedToolInvocationError("Worker command must be a non-empty argument array")
    cleaned: list[str] = []
    for item in argv:
        if not isinstance(item, str) or "\x00" in item:
            raise UntrustedToolInvocationError(f"Invalid argument element: {item!r}")
        cleaned.append(item)

    exe = cleaned[0]
    base = os.path.basename(exe).lower()
    if base in FORBIDDEN_TOOL_BASENAMES:
        raise UntrustedToolInvocationError(
            f"Forbidden build/shell/network tool prohibited in worker boundary: {exe!r}"
        )
    if not exe.startswith("/"):
        raise UntrustedToolInvocationError(f"Pinned worker executable must use absolute path: {exe!r}")
    if not allow_unpinned_for_test and exe not in ALLOWED_PINNED_EXECUTABLES:
        raise UntrustedToolInvocationError(f"Executable {exe!r} is not in ALLOWED_PINNED_EXECUTABLES")
    return cleaned


def execute_in_isolated_worker(
    argv: Sequence[str],
    files: Mapping[str, bytes],
    timeout_ms: int = 30_000,
    max_output_bytes: int = 262_144,
    image_id_override: str | None = None,
    allow_unpinned_for_test: bool = False,
) -> WorkerResult:
    checked_argv = validate_pinned_argv(argv, allow_unpinned_for_test=allow_unpinned_for_test)
    wall_sec = max(1.0, timeout_ms / 1000.0)
    cpu_sec = max(1, int(wall_sec) + 2)
    limits = WorkerLimits(
        wall_timeout_sec=wall_sec,
        cpu_time_sec=cpu_sec,
        max_output_bytes=max_output_bytes,
    )
    return run_in_worker(
        argv=checked_argv,
        files=files,
        limits=limits,
        image_id_override=image_id_override,
    )


def get_worker_image_lock() -> dict:
    return load_image_lock()
