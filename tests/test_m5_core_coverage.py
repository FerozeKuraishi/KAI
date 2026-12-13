"""Complete core & worker edge-case test suite for M5-03 and M5-01 runtime digest check."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai_verifier.adapters.base import execute_verification
from kai_verifier.admission import BoundedAdmissionController
from kai_verifier.api import create_app
from kai_verifier.models import VerdictStatus
from kai_verifier.registry import AdapterRegistry
from tests.test_core import _ProbeAdapter, _sample_request
from worker.bundle_hash import BundleValidationError
from worker.rootfs_digest import rootfs_digest
from worker.runner import WORKER_PYTHON, WorkerLimits, build_input_tar_bytes, run_in_worker


def test_archive_input_file_count_and_byte_limits():
    tiny_limits = WorkerLimits(max_input_files=2, max_input_bytes=16)
    with pytest.raises(BundleValidationError, match="Input file count 3 exceeds limit 2"):
        build_input_tar_bytes({"a.txt": b"1", "b.txt": b"2", "c.txt": b"3"}, tiny_limits)

    with pytest.raises(BundleValidationError, match="Input bundle size 20 exceeds limit 16"):
        build_input_tar_bytes({"a.txt": b"x" * 20}, tiny_limits)


def test_streaming_output_limit_caps_stdout_and_stderr_on_the_fly():
    limits = WorkerLimits(max_output_bytes=2048, wall_timeout_sec=10.0)
    res = run_in_worker(
        [
            WORKER_PYTHON,
            "-c",
            "import sys; sys.stdout.write('O' * 200000); sys.stderr.write('E' * 200000)",
        ],
        limits=limits,
    )
    assert res.exit_code == 0
    assert res.stdout_truncated is True
    assert res.stderr_truncated is True
    assert len(res.stdout) == 2048
    assert len(res.stderr) == 2048


def test_killed_worker_sigkill_normalizes_to_error_and_releases_slot():
    ctrl = BoundedAdmissionController(max_active=1, max_waiting=1, wait_timeout_ms=1000)
    req = _sample_request(options={"engine": "z3", "timeout_ms": 4000})

    killed_adapter = _ProbeAdapter("import os, signal; os.kill(os.getpid(), signal.SIGKILL)\n")
    rep_killed = execute_verification(killed_adapter, req, ctrl)
    assert rep_killed.overall_status == VerdictStatus.ERROR
    assert rep_killed.all_requested_properties_proven is False
    assert ctrl.active_count == 0

    # Immediate subsequent call on max_active=1 proves the slot was cleanly released
    ok_adapter = _ProbeAdapter("print('recovered')\n")
    rep_ok = execute_verification(ok_adapter, req, ctrl)
    assert rep_ok.overall_status == VerdictStatus.PROVEN
    assert ctrl.active_count == 0


def test_cancelled_caller_releases_admission_slot():
    ctrl = BoundedAdmissionController(max_active=1, max_waiting=1, wait_timeout_ms=1000)

    class _CallerCancelled(BaseException):
        pass

    with pytest.raises(_CallerCancelled):
        with ctrl.acquire_slot():
            assert ctrl.active_count == 1
            raise _CallerCancelled("client disconnected")

    assert ctrl.active_count == 0


def test_http_health_remains_responsive_during_active_solver_work():
    reg = AdapterRegistry()
    reg.register(_ProbeAdapter("import time; time.sleep(0.8); print('done')\n"))
    ctrl = BoundedAdmissionController(max_active=1, max_waiting=2, wait_timeout_ms=2000)
    app = create_app(registry=reg, admission=ctrl, readiness_probe=lambda: (True, {"status": "READY"}))
    client = TestClient(app)

    req = _sample_request(options={"engine": "z3", "timeout_ms": 5000}).model_dump(mode="json")
    verif_resp = []

    def run_post():
        verif_resp.append(client.post("/v1/verifications", json=req))

    t = threading.Thread(target=run_post)
    t.start()
    time.sleep(0.15)

    t0 = time.monotonic()
    h = client.get("/health")
    health_ms = (time.monotonic() - t0) * 1000.0
    assert h.status_code == 200
    assert health_ms < 250.0

    t.join(timeout=5.0)
    assert verif_resp and verif_resp[0].status_code == 200


def test_runtime_rootfs_digest_enforcement_fails_closed_on_mismatch(tmp_path: Path, monkeypatch):
    fake_rootfs = tmp_path / "rootfs-m0-v1"
    (fake_rootfs / "opt").mkdir(parents=True)
    (fake_rootfs / "opt" / "marker.txt").write_text("tampered", encoding="utf-8")
    observed = rootfs_digest(str(fake_rootfs))

    monkeypatch.setattr("worker.runner.verify_installed_rootfs_digest", lambda img, exp: (observed == exp, observed))
    res = run_in_worker([WORKER_PYTHON, "-c", "print('should-not-run')"], enforce_rootfs_digest=True)
    assert res.exit_code == 125
    assert "digest mismatch" in res.stderr.lower()
