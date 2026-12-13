"""Declarative capability and adapter registry for KAI (M1-05, M2, M5-07).

Each adapter subpackage under `kai_verifier.adapters.<name>` self-registers by exporting
`ADAPTER_CLASS` (or a `build_adapter()` callable) and optional `REGISTRATION_ORDER` (default 100).
External plugin packages may also register factories via Python package entry points in the
`kai_verifier.adapters` group. Adding a new adapter requires zero edits to `registry.py`.
"""
from __future__ import annotations

import importlib
import importlib.metadata
import pkgutil
from types import ModuleType
from typing import Callable

import kai_verifier.adapters as adapters_pkg
from kai_verifier.adapters.base import VerifierAdapter
from kai_verifier.models import CapabilityDeclaration

DEFAULT_REGISTRATION_ORDER = 100
ENTRY_POINT_GROUP = "kai_verifier.adapters"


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
        for adapter in self._adapters:
            cap = adapter.capabilities()
            if cap.artifact_kind == artifact_kind and engine in (cap.engine, cap.capability_id):
                return adapter
        for adapter in self._adapters:
            cap = adapter.capabilities()
            if engine == cap.capability_id:
                return adapter
        engine_matches = [a for a in self._adapters if a.capabilities().engine == engine]
        if len(engine_matches) == 1:
            return engine_matches[0]
        return None


def _instantiate_from_object(obj: object, source_name: str) -> tuple[int, str, VerifierAdapter] | None:
    if isinstance(obj, ModuleType):
        factory: Callable[[], VerifierAdapter] | type[VerifierAdapter] | None = getattr(
            obj, "build_adapter", None
        ) or getattr(obj, "ADAPTER_CLASS", None)
        if factory is None:
            return None
        order = int(getattr(obj, "REGISTRATION_ORDER", DEFAULT_REGISTRATION_ORDER))
        adapter = factory()
        return (order, source_name, adapter)

    if isinstance(obj, VerifierAdapter):
        order = int(getattr(obj, "REGISTRATION_ORDER", DEFAULT_REGISTRATION_ORDER))
        return (order, source_name, obj)

    if callable(obj):
        order = int(getattr(obj, "REGISTRATION_ORDER", DEFAULT_REGISTRATION_ORDER))
        produced = obj()
        if isinstance(produced, VerifierAdapter):
            return (order, source_name, produced)
        raise TypeError(f"Adapter factory {source_name!r} returned non-VerifierAdapter: {type(produced)!r}")

    raise TypeError(f"Unsupported adapter entry {source_name!r}: {type(obj)!r}")


def discover_adapters(
    package: ModuleType = adapters_pkg,
    *,
    include_entry_points: bool = True,
) -> list[VerifierAdapter]:
    """Discover self-registered adapter subpackages and optional package entry points."""
    discovered: list[tuple[int, str, str, VerifierAdapter]] = []

    pkg_paths = list(getattr(package, "__path__", []))
    prefix = f"{package.__name__}."
    module_infos = sorted(pkgutil.iter_modules(pkg_paths, prefix), key=lambda m: m.name)
    for mod_info in module_infos:
        if not mod_info.ispkg:
            continue
        mod = importlib.import_module(mod_info.name)
        item = _instantiate_from_object(mod, mod_info.name)
        if item is not None:
            order, src, adapter = item
            discovered.append((order, src, adapter.capabilities().capability_id, adapter))

    if include_entry_points:
        eps = sorted(importlib.metadata.entry_points(group=ENTRY_POINT_GROUP), key=lambda ep: ep.name)
        for ep in eps:
            loaded = ep.load()
            item = _instantiate_from_object(loaded, f"ep:{ep.name}")
            if item is not None:
                order, src, adapter = item
                discovered.append((order, src, adapter.capabilities().capability_id, adapter))

    discovered.sort(key=lambda t: (t[0], t[1], t[2]))
    return [t[3] for t in discovered]


def build_default_registry(
    package: ModuleType = adapters_pkg,
    *,
    include_entry_points: bool = True,
) -> AdapterRegistry:
    reg = AdapterRegistry()
    for adapter in discover_adapters(package=package, include_entry_points=include_entry_points):
        reg.register(adapter)
    return reg
