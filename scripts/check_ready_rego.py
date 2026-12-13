#!/usr/bin/env python3
"""M5-01 readiness acceptance: /ready must name rego when OPA is absent from its worker image.

Run inside WSL with the pinned worker Python. KAI_WORKER_BASE must point at a disposable
worker installation (never the real one): this script deletes and restores /opt/opa/opa in
its rootfs-m2-v1. Prints one JSON line per step and exits nonzero if any expectation fails.

Usage: KAI_WORKER_BASE=/path/to/disposable python3 scripts/check_ready_rego.py <opa-artifact>
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from kai_verifier.api import create_app


def ready(client: TestClient) -> tuple[int, dict]:
    response = client.get("/ready")
    return response.status_code, response.json()


def main() -> int:
    base = os.environ.get("KAI_WORKER_BASE", "")
    real = str(Path.home() / ".local/share/kai-worker")
    if not base or os.path.realpath(base) == os.path.realpath(real):
        print("KAI_WORKER_BASE must name a disposable installation, not the real one", file=sys.stderr)
        return 2
    opa_artifact = Path(sys.argv[1])
    opa = Path(base) / "rootfs-m2-v1/opt/opa/opa"
    client = TestClient(create_app())
    failures = []

    def step(name, expect_code, expect_not_ready):
        code, body = ready(client)
        ok = code == expect_code and body.get("not_ready_capabilities") == expect_not_ready
        print(json.dumps({"step": name, "status_code": code, "status": body.get("status"),
                          "not_ready_capabilities": body.get("not_ready_capabilities"),
                          "rego": body.get("capabilities", {}).get("rego"), "pass": ok}))
        if not ok:
            failures.append(name)

    step("baseline_all_tools_present", 200, [])
    opa.unlink()
    step("opa_absent", 503, ["rego"])
    shutil.copyfile(opa_artifact, opa)
    opa.chmod(0o755)
    step("opa_restored", 200, [])
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
