"""Tests for declarative per-adapter registration without editing `registry.py` (M5-07)."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import kai_verifier.adapters as adapters_pkg
from kai_verifier.api import create_app
from kai_verifier.registry import build_default_registry


EXPECTED_DEFAULT_ORDER = [
    "z3_constraints",
    "openjml",
    "sql",
    "configuration",
    "terraform",
    "rego",
    "orm_capture",
]


def test_default_seven_capabilities_register_in_deterministic_order():
    reg = build_default_registry()
    ids = [c.capability_id for c in reg.list_capabilities()]
    assert ids == EXPECTED_DEFAULT_ORDER

    resp = TestClient(create_app(registry=reg)).get("/v1/capabilities")
    assert resp.status_code == 200
    assert [c["capability_id"] for c in resp.json()["capabilities"]] == EXPECTED_DEFAULT_ORDER


def test_dummy_adapter_subpackage_registers_without_editing_registry(tmp_path: Path, monkeypatch):
    pkg_dir = tmp_path / "dummy_prover"
    pkg_dir.mkdir()
    (pkg_dir / "__init__.py").write_text(
        """
from kai_verifier.adapters.base import PreparedJob, VerifierAdapter
from kai_verifier.models import AssuranceClass, CapabilityDeclaration, EvidenceRecord, ObligationResult, VerdictStatus
from kai_verifier.worker_bridge import WORKER_PYTHON

class DummyProverAdapter(VerifierAdapter):
    READINESS_REQUIREMENTS = {"executables": [WORKER_PYTHON], "modules": []}

    def capabilities(self) -> CapabilityDeclaration:
        return CapabilityDeclaration(
            capability_id="dummy_prover",
            engine="dummy",
            engine_version="dummy 1.0",
            adapter_version="0.1.0",
            worker_image_id="rootfs-m0-v1",
            worker_rootfs_digest="sha256:" + "0" * 64,
            artifact_kind="dummy_kind",
            language_and_version="Dummy 1.0",
            supported_fragment="Dummy test fragment",
            accepted_spec_format="dummy_v1",
            semantics={},
            assurance_class=AssuranceClass.DEDUCTIVE,
            limitations=["Dummy test capability only."],
        )

    def validate_request(self, request) -> None:
        return None

    def prepare(self, request) -> PreparedJob:
        return PreparedJob(argv=[WORKER_PYTHON, "-c", "pass"], files={}, metadata={})

    def verify(self, prepared, timeout_ms: int):
        raise NotImplementedError

    def normalize(self, request, prepared, execution) -> list[ObligationResult]:
        return [ObligationResult(id=o.id, status=VerdictStatus.INCONCLUSIVE, assurance=AssuranceClass.DEDUCTIVE, verified_artifact="dummy_kind", reason="dummy") for o in request.obligations]

    def collect_evidence(self, request, prepared, execution, normalized) -> EvidenceRecord:
        raise NotImplementedError

ADAPTER_CLASS = DummyProverAdapter
REGISTRATION_ORDER = 95
""",
        encoding="utf-8",
    )

    monkeypatch.setattr(adapters_pkg, "__path__", [*adapters_pkg.__path__, str(tmp_path)])
    try:
        reg = build_default_registry()
        ids = [c.capability_id for c in reg.list_capabilities()]
        assert ids == [*EXPECTED_DEFAULT_ORDER, "dummy_prover"]

        resp = TestClient(create_app(registry=reg)).get("/v1/capabilities")
        assert resp.status_code == 200
        assert [c["capability_id"] for c in resp.json()["capabilities"]] == [*EXPECTED_DEFAULT_ORDER, "dummy_prover"]
    finally:
        sys.modules.pop("kai_verifier.adapters.dummy_prover", None)
        importlib.invalidate_caches()


def test_duplicate_capability_id_via_entry_point_is_rejected(monkeypatch):
    from kai_verifier.adapters.sql import SQLAdapter

    fake_ep = SimpleNamespace(name="dup_sql", load=lambda: SQLAdapter)
    monkeypatch.setattr("importlib.metadata.entry_points", lambda group=None: [fake_ep] if group == "kai_verifier.adapters" else [])

    with pytest.raises(ValueError, match="Duplicate capability_id registered: 'sql'"):
        build_default_registry()
