"""Capability and adapter registry for KAI (M1-05, extended in M2)."""
from __future__ import annotations

from kai_verifier.adapters.base import VerifierAdapter
from kai_verifier.adapters.configuration import ConfigurationAdapter
from kai_verifier.adapters.openjml import OpenJMLAdapter
from kai_verifier.adapters.orm_capture import ORMCaptureAdapter
from kai_verifier.adapters.rego import RegoAdapter
from kai_verifier.adapters.sql import SQLAdapter
from kai_verifier.adapters.terraform import TerraformAdapter
from kai_verifier.adapters.z3_constraints import Z3ConstraintAdapter
from kai_verifier.models import CapabilityDeclaration


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: list[VerifierAdapter] = []

    def register(self, adapter: VerifierAdapter) -> None:
        cap = adapter.capabilities()
        for existing in self._adapters:
            if existing.capabilities().capability_id == cap.capability_id:
                raise ValueError(f"Duplicate capability_id registered: {cap.capability_id!r}")
        self._adapters.append(adapter)

    @property
    def adapters(self) -> list[VerifierAdapter]:
        return list(self._adapters)

    def list_capabilities(self) -> list[CapabilityDeclaration]:
        return [a.capabilities() for a in self._adapters]

    def resolve(self, artifact_kind: str, engine: str) -> VerifierAdapter | None:
        # 1. Exact match on (artifact_kind, engine) or (artifact_kind, capability_id)
        for adapter in self._adapters:
            cap = adapter.capabilities()
            if cap.artifact_kind == artifact_kind and engine in (cap.engine, cap.capability_id):
                return adapter
        # 2. Match by capability_id or engine alone so adapter.validate_request can diagnose kind mismatches
        for adapter in self._adapters:
            cap = adapter.capabilities()
            if engine in (cap.capability_id, cap.engine) and cap.artifact_kind == artifact_kind:
                return adapter
        for adapter in self._adapters:
            cap = adapter.capabilities()
            if engine == cap.capability_id:
                return adapter
        # If engine matches an adapter whose artifact_kind differs, only return it if unique for that engine
        engine_matches = [a for a in self._adapters if a.capabilities().engine == engine]
        if len(engine_matches) == 1:
            return engine_matches[0]
        return None


def build_default_registry() -> AdapterRegistry:
    reg = AdapterRegistry()
    reg.register(Z3ConstraintAdapter())
    reg.register(OpenJMLAdapter())
    reg.register(SQLAdapter())
    reg.register(ConfigurationAdapter())
    reg.register(TerraformAdapter())
    reg.register(RegoAdapter())
    reg.register(ORMCaptureAdapter())
    return reg
