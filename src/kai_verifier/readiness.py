"""Per-capability readiness: check each registered capability's tools in its own worker image.

A capability is ready only when its assigned worker image starts and contains every tool the
capability needs. A capability without declared requirements is reported not ready (fail
closed), so adding an adapter requires declaring what readiness must check.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from kai_verifier.registry import AdapterRegistry
from kai_verifier.worker_bridge import WORKER_OPA, WORKER_OPENJML, WORKER_PYTHON, execute_in_isolated_worker

# Executables (absolute paths in the worker image) and Python modules each capability needs.
CAPABILITY_REQUIREMENTS: dict[str, dict[str, list[str]]] = {
    "z3_constraints": {"executables": [WORKER_PYTHON], "modules": ["z3"]},
    "openjml": {"executables": [WORKER_OPENJML], "modules": []},
    "sql": {"executables": [WORKER_PYTHON], "modules": ["sqlglot", "z3"]},
    "orm_capture": {"executables": [WORKER_PYTHON], "modules": ["sqlglot", "z3"]},
    "configuration": {"executables": [WORKER_PYTHON], "modules": ["ruamel.yaml", "jsonschema"]},
    "terraform": {"executables": [WORKER_PYTHON], "modules": []},
    "rego": {"executables": [WORKER_PYTHON, WORKER_OPA], "modules": []},
}

# Runs inside the worker. argv[1] is {capability: {"executables": [...], "modules": [...]}}.
_PROBE_SCRIPT = r"""
import importlib.util, json, os, sys
out = {}
for cap, req in json.loads(sys.argv[1]).items():
    missing = [p for p in req["executables"] if not (os.path.isfile(p) and os.access(p, os.X_OK))]
    for mod in req["modules"]:
        try:
            found = importlib.util.find_spec(mod) is not None
        except ImportError:
            found = False
        if not found:
            missing.append("python:" + mod)
    out[cap] = missing
print(json.dumps(out))
"""

WorkerRunner = Callable[..., Any]


def probe_capabilities(
    registry: AdapterRegistry,
    run_worker: WorkerRunner = execute_in_isolated_worker,
    timeout_ms: int = 8000,
) -> tuple[bool, dict[str, Any]]:
    """Probe every registered capability in its worker image; one worker start per image."""
    adapter_by_cap = {a.capabilities().capability_id: a for a in registry.adapters}
    caps = registry.list_capabilities()
    report: dict[str, dict[str, Any]] = {}
    by_image: dict[str, dict[str, dict[str, list[str]]]] = {}
    for cap in caps:
        entry: dict[str, Any] = {"worker_image_id": cap.worker_image_id, "ready": False, "missing": []}
        report[cap.capability_id] = entry
        req = CAPABILITY_REQUIREMENTS.get(cap.capability_id) or getattr(
            adapter_by_cap.get(cap.capability_id), "READINESS_REQUIREMENTS", None
        )
        if req is None:
            entry["error"] = "no readiness requirements declared for this capability"
            continue
        by_image.setdefault(cap.worker_image_id, {})[cap.capability_id] = req

    images: dict[str, dict[str, Any]] = {}
    for image_id, reqs in sorted(by_image.items()):
        try:
            result = run_worker(
                argv=[WORKER_PYTHON, "-c", _PROBE_SCRIPT, json.dumps(reqs, sort_keys=True)],
                files={},
                timeout_ms=timeout_ms,
                image_id_override=image_id,
            )
            images[image_id] = {"exit_code": result.exit_code, "timed_out": result.timed_out}
            if result.exit_code != 0 or result.timed_out:
                detail = (result.stderr or result.stdout).strip()[:300]
                images[image_id]["error"] = detail or "worker probe failed"
                for cap_id in reqs:
                    report[cap_id]["error"] = f"worker image {image_id} probe failed: {images[image_id]['error']}"
                continue
            missing_by_cap = json.loads(result.stdout.strip().splitlines()[-1])
        except Exception as exc:  # noqa: BLE001 - readiness must report, never raise
            images[image_id] = {"error": f"{type(exc).__name__}: {exc}"}
            for cap_id in reqs:
                report[cap_id]["error"] = f"worker image {image_id} probe failed: {type(exc).__name__}: {exc}"
            continue
        for cap_id in reqs:
            missing = list(missing_by_cap.get(cap_id, ["probe returned no result"]))
            report[cap_id]["missing"] = missing
            report[cap_id]["ready"] = not missing

    not_ready = sorted(cap_id for cap_id, entry in report.items() if not entry["ready"])
    ok = bool(report) and not not_ready
    return ok, {
        "status": "READY" if ok else "NOT_READY",
        "registered_capabilities": [c.capability_id for c in caps],
        "not_ready_capabilities": not_ready,
        "capabilities": report,
        "worker_images": images,
    }
