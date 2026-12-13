"""KAI-CACHE-V2 (M5-04): every request field echoed in a report is part of the cache key."""
import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai_verifier.api import create_app
from kai_verifier.cache import (
    CACHE_SCHEMA,
    VerificationResultCache,
    compute_provenance_cache_key,
    request_cache_dimensions,
)
from kai_verifier.models import VerificationRequest
from kai_verifier.registry import build_default_registry

ROOT = Path(__file__).resolve().parents[1]
BASE = json.loads((ROOT / "evaluation/cases/dev_z3_01_auth_ok.json").read_text(encoding="utf-8"))


def _capability():
    req = VerificationRequest.model_validate(BASE)
    return build_default_registry().resolve(req.artifact.kind, req.options.engine).capabilities()


def _key(payload, cap=None):
    return compute_provenance_cache_key(VerificationRequest.model_validate(payload), cap or _capability())


def _set(path, value):
    def mutate(p):
        node = p
        for part in path[:-1]:
            node = node[part]
        node[path[-1]] = value
    return mutate


# One mutation per documented request dimension (cache.py module docstring, M5-04).
REQUEST_DIMENSIONS = {
    "contract_version": _set(["contract_version"], "1.1"),
    "artifact.kind": _set(["artifact", "kind"], "z3_expression_v2"),
    "artifact.entrypoint": _set(["artifact", "entrypoint"], "expr.other"),
    "artifact.bundle_hash": lambda p: p["artifact"]["files"][0].update(content=p["artifact"]["files"][0]["content"] + " "),
    "specification.id": _set(["specification", "id"], "SPEC-other"),
    "specification.format": _set(["specification", "format"], "z3_typed_v2"),
    "specification.supplied_by": _set(["specification", "supplied_by"], "another-team"),
    "specification.bundle_hash": lambda p: p["specification"]["files"][0].update(
        content=p["specification"]["files"][0]["content"] + " "),
    "obligations.id": lambda p: p["obligations"][0].update(id="OB-2"),
    "obligations.description": lambda p: p["obligations"][0].update(description="reworded"),
    "obligations.locator": lambda p: p["obligations"][0].update(locator={"file": "spec.json", "line": 1}),
    "scope.entrypoint": _set(["scope", "entrypoint"], "expr.other"),
    "scope.formal_assumptions": _set(["scope", "formal_assumptions"], [{"op": "true"}]),
    "scope.descriptive_assumptions": _set(["scope", "descriptive_assumptions"], ["caller is authenticated"]),
    "scope.requires_unformalized_assumptions": _set(["scope", "requires_unformalized_assumptions"], True),
    "scope.unverified_dependencies": _set(["scope", "unverified_dependencies"], ["lib-a"]),
    "scope.test_manifest": _set(["scope", "test_manifest"], {"manifest_id": "M", "obligation_ids": ["OB-1"]}),
    "options.engine": _set(["options", "engine"], "z3-alt"),
    "options.timeout_ms": _set(["options", "timeout_ms"], 20000),
    "options.max_counterexamples_per_obligation": _set(["options", "max_counterexamples_per_obligation"], 2),
}


@pytest.mark.parametrize("dimension", sorted(REQUEST_DIMENSIONS))
def test_each_request_dimension_changes_the_key(dimension):
    mutated = copy.deepcopy(BASE)
    REQUEST_DIMENSIONS[dimension](mutated)
    assert _key(mutated) != _key(BASE)


def test_dependency_order_is_keyed_because_reports_echo_it():
    a = copy.deepcopy(BASE)
    a["scope"]["unverified_dependencies"] = ["lib-a", "lib-b"]
    b = copy.deepcopy(BASE)
    b["scope"]["unverified_dependencies"] = ["lib-b", "lib-a"]
    assert _key(a) != _key(b)


def test_documented_dimensions_cover_every_request_field():
    """A new request field must get a documented dimension and a test above."""
    def leaves(obj, prefix=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                yield from leaves(v, f"{prefix}{k}.")
        elif isinstance(obj, list) and obj and isinstance(obj[0], dict):
            for item in obj:
                yield from leaves(item, prefix)
        else:
            yield prefix.rstrip(".")

    full = copy.deepcopy(BASE)
    full["obligations"][0]["locator"] = {"file": "spec.json", "line": 1, "clause_kind": "ensures"}
    full["scope"]["test_manifest"] = {"manifest_id": "M", "obligation_ids": ["OB-1"]}
    keyed = set(leaves(request_cache_dimensions(VerificationRequest.model_validate(full))))
    documented = set(REQUEST_DIMENSIONS)
    undocumented = {
        f for f in keyed
        if f not in documented and not any(f.startswith(d + ".") for d in documented)
    }
    assert undocumented == set()


@pytest.mark.parametrize("field", ["engine_version", "adapter_version", "worker_image_id",
                                   "worker_rootfs_digest", "capability_id", "engine"])
def test_each_toolchain_dimension_changes_the_key(field):
    cap = _capability()
    changed = cap.model_copy(update={field: getattr(cap, field) + "-x"})
    assert _key(BASE, changed) != _key(BASE, cap)


def test_semantics_and_bounds_change_the_key():
    cap = _capability()
    assert _key(BASE, cap.model_copy(update={"semantics": {**cap.semantics, "x": 1}})) != _key(BASE, cap)
    assert _key(BASE, cap.model_copy(update={"bounds": {"max": 1}})) != _key(BASE, cap)


def test_schema_is_v2():
    assert CACHE_SCHEMA == "KAI-CACHE-V2"


@pytest.mark.parametrize("field, path, value, report_path", [
    ("supplier", ["specification", "supplied_by"], "another-team", ["evidence", "spec_supplied_by"]),
    ("descriptive", ["scope", "descriptive_assumptions"], ["caller is authenticated"],
     ["evidence", "descriptive_assumptions"]),
])
def test_http_cache_attribution_miss_hit_miss_and_disk_restart(tmp_path, field, path, value, report_path):
    def get(body, keys):
        for k in keys:
            body = body[k]
        return body

    cache_dir = tmp_path / "cache"
    client = TestClient(create_app(cache=VerificationResultCache(cache_dir=cache_dir)))
    changed = copy.deepcopy(BASE)
    _set(path, value)(changed)

    r1 = client.post("/v1/verifications", json=BASE)
    r2 = client.post("/v1/verifications", json=BASE)
    r3 = client.post("/v1/verifications", json=changed)
    assert [r.headers["x-kai-cache"] for r in (r1, r2, r3)] == ["MISS", "HIT", "MISS"]
    assert get(r3.json(), report_path) == value
    assert get(r2.json(), report_path) == get(r1.json(), report_path)

    # A fresh process reading the same disk cache keeps the entries apart.
    restarted = TestClient(create_app(cache=VerificationResultCache(cache_dir=cache_dir)))
    h1 = restarted.post("/v1/verifications", json=BASE)
    h2 = restarted.post("/v1/verifications", json=changed)
    assert [h1.headers["x-kai-cache"], h2.headers["x-kai-cache"]] == ["HIT", "HIT"]
    assert get(h2.json(), report_path) == value
    assert get(h1.json(), report_path) == get(r1.json(), report_path)
