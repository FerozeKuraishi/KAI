"""Per-capability readiness (M5-01) with a fake worker: no isolated worker is started."""
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from kai_verifier.api import create_app
from kai_verifier.readiness import CAPABILITY_REQUIREMENTS, probe_capabilities
from kai_verifier.registry import build_default_registry


def fake_worker(missing_by_image=None, failing_images=()):
    calls = []

    def run(argv, files, timeout_ms, image_id_override):
        calls.append(image_id_override)
        if image_id_override in failing_images:
            return SimpleNamespace(exit_code=126, timed_out=False, stdout="", stderr="Worker rootfs not found")
        reqs = json.loads(argv[-1])
        missing = (missing_by_image or {}).get(image_id_override, {})
        return SimpleNamespace(exit_code=0, timed_out=False, stderr="",
                               stdout=json.dumps({cap: missing.get(cap, []) for cap in reqs}))
    run.calls = calls
    return run


def test_every_registered_capability_declares_requirements():
    registered = {c.capability_id for c in build_default_registry().list_capabilities()}
    assert registered <= set(CAPABILITY_REQUIREMENTS)


def test_all_present_is_ready_with_one_probe_per_image():
    registry = build_default_registry()
    worker = fake_worker()
    ok, body = probe_capabilities(registry, run_worker=worker)
    assert ok and body["status"] == "READY" and body["not_ready_capabilities"] == []
    images = {c.worker_image_id for c in registry.list_capabilities()}
    assert sorted(worker.calls) == sorted(images)
    assert body["capabilities"]["rego"]["worker_image_id"] == "rootfs-m2-v1"


def test_missing_opa_names_rego_only():
    ok, body = probe_capabilities(
        build_default_registry(), run_worker=fake_worker({"rootfs-m2-v1": {"rego": ["/opt/opa/opa"]}}))
    assert not ok
    assert body["not_ready_capabilities"] == ["rego"]
    assert body["capabilities"]["rego"]["missing"] == ["/opt/opa/opa"]


def test_failed_image_marks_only_its_capabilities():
    ok, body = probe_capabilities(build_default_registry(), run_worker=fake_worker(failing_images={"rootfs-m2-v1"}))
    assert not ok and body["not_ready_capabilities"] == ["rego"]
    assert "Worker rootfs not found" in body["capabilities"]["rego"]["error"]


def test_capability_without_requirements_fails_closed(monkeypatch):
    registry = build_default_registry()
    monkeypatch.delitem(CAPABILITY_REQUIREMENTS, "terraform")
    ok, body = probe_capabilities(registry, run_worker=fake_worker())
    assert not ok and body["not_ready_capabilities"] == ["terraform"]


def test_ready_endpoint_returns_503_with_probe_payload():
    def probe():
        return probe_capabilities(build_default_registry(),
                                  run_worker=fake_worker({"rootfs-m2-v1": {"rego": ["/opt/opa/opa"]}}))
    response = TestClient(create_app(readiness_probe=probe)).get("/ready")
    assert response.status_code == 503
    assert response.json()["not_ready_capabilities"] == ["rego"]
