"""M2-02 tests for ConfigurationAdapter: valid JSON/YAML instances (CHECKED_INSTANCE),
concrete field & cross-field violations, duplicate keys (top-level & nested in both JSON & YAML),
YAML 1.2 NO/on/off scalar resolution rules, aliases/merge-keys/custom-tags rejection,
excessive nesting, missing fields, and unknown values.
"""
from __future__ import annotations

import json

from kai_verifier.adapters.base import execute_verification
from kai_verifier.adapters.configuration import ConfigurationAdapter
from kai_verifier.admission import BoundedAdmissionController
from kai_verifier.conformance import assert_adapter_conformance
from kai_verifier.models import AssuranceClass, VerdictStatus, VerificationRequest


def _cfg_req(filename: str, content: str, spec: dict | None = None) -> VerificationRequest:
    default_spec = {
        "max_nesting_depth": 8,
        "schema": {
            "type": "object",
            "required": ["country_code", "feature_mode", "min_replicas", "max_replicas", "tls_enabled"],
            "properties": {
                "country_code": {"type": "string"},
                "feature_mode": {"type": "string"},
                "min_replicas": {"type": "integer", "minimum": 1},
                "max_replicas": {"type": "integer", "minimum": 1},
                "tls_enabled": {"type": "boolean"},
                "env": {"type": "string"},
            },
            "additionalProperties": True,
        },
        "cross_field_rules": [
            {"id": "REPLICA-BOUND", "op": "lte", "left_path": "min_replicas", "right_path": "max_replicas"},
            {
                "id": "PROD-TLS",
                "op": "implies_eq",
                "if_path": "env",
                "if_equals": "prod",
                "then_path": "tls_enabled",
                "then_equals": True,
            },
        ],
    }
    return VerificationRequest.model_validate(
        {
            "contract_version": "1.0",
            "artifact": {
                "kind": "configuration",
                "entrypoint": filename,
                "files": [{"path": filename, "content": content}],
            },
            "specification": {
                "id": "CFG-SPEC-V1",
                "format": "config_rules_v1",
                "supplied_by": "platform-policy",
                "files": [{"path": "rules.json", "content": json.dumps(spec or default_spec)}],
            },
            "obligations": [{"id": "CFG-001", "description": "Configuration compliance"}],
            "scope": {"entrypoint": filename},
            "options": {"engine": "configuration", "timeout_ms": 10_000},
        }
    )


def test_config_conformance_yaml12_scalars_and_checked_instance():
    adapter = ConfigurationAdapter()
    ctrl = BoundedAdmissionController()

    # In YAML 1.2, unquoted `NO`, `on`, and `off` resolve to strings (whereas YAML 1.1 turned them into booleans!).
    valid_yaml = (
        "country_code: NO\n"
        "feature_mode: off\n"
        "min_replicas: 2\n"
        "max_replicas: 5\n"
        "tls_enabled: true\n"
        "env: prod\n"
    )
    req_ok = _cfg_req("app.yaml", valid_yaml)
    assert_adapter_conformance(adapter, req_ok)

    rep_ok = execute_verification(adapter, req_ok, ctrl)
    assert rep_ok.overall_status == VerdictStatus.CHECKED_INSTANCE
    assert rep_ok.results[0].assurance == AssuranceClass.INSTANCE_VALIDATION
    # Concrete instance check must NEVER claim universal deductive proof!
    assert rep_ok.all_requested_properties_proven is False
    assert rep_ok.evidence.extra["validator_payload"]["versions"]["yaml_version"] == "1.2"

    # Conversely, if `tls_enabled: on` (unquoted YAML 1.1 boolean!) is used where schema requires boolean, YAML 1.2 rejects it!
    bad_bool_yaml = (
        "country_code: NO\n"
        "feature_mode: on\n"
        "min_replicas: 2\n"
        "max_replicas: 5\n"
        "tls_enabled: on\n"
    )
    rep_on = execute_verification(adapter, _cfg_req("app.yaml", bad_bool_yaml), ctrl)
    assert rep_on.overall_status == VerdictStatus.VIOLATED
    assert "tls_enabled" in rep_on.results[0].counterexamples[0].input["field"]


def test_config_cross_field_missing_field_duplicates_aliases_nesting_and_unknowns():
    adapter = ConfigurationAdapter()
    ctrl = BoundedAdmissionController()

    # 1. Cross-field violation (`min_replicas > max_replicas`)
    cross_bad = json.dumps(
        {
            "country_code": "NO",
            "feature_mode": "off",
            "min_replicas": 10,
            "max_replicas": 3,
            "tls_enabled": True,
        }
    )
    rep_cross = execute_verification(adapter, _cfg_req("app.json", cross_bad), ctrl)
    assert rep_cross.overall_status == VerdictStatus.VIOLATED
    assert rep_cross.results[0].counterexamples[0].input["rule"] == "REPLICA-BOUND"

    # 2. Missing required field
    missing_json = json.dumps({"country_code": "US", "min_replicas": 1, "max_replicas": 2})
    rep_miss = execute_verification(adapter, _cfg_req("app.json", missing_json), ctrl)
    assert rep_miss.overall_status == VerdictStatus.VIOLATED
    assert rep_miss.results[0].counterexamples[0].input["rule"] == "jsonschema:required"

    # 3. Duplicate keys in JSON (nested) and YAML (nested)
    dup_json = '{"country_code":"US","feature_mode":"off","min_replicas":1,"max_replicas":2,"tls_enabled":true,"nested":{"k":1,"k":2}}'
    rep_dup_j = execute_verification(adapter, _cfg_req("app.json", dup_json), ctrl)
    assert rep_dup_j.overall_status == VerdictStatus.VIOLATED
    assert rep_dup_j.results[0].counterexamples[0].input["rule"] == "strict_json_no_duplicate_keys"

    dup_yaml = (
        "country_code: US\nfeature_mode: off\nmin_replicas: 1\nmax_replicas: 2\ntls_enabled: true\n"
        "nested:\n  role: guest\n  role: admin\n"
    )
    rep_dup_y = execute_verification(adapter, _cfg_req("app.yaml", dup_yaml), ctrl)
    assert rep_dup_y.overall_status == VerdictStatus.VIOLATED
    assert "duplicate_keys" in rep_dup_y.results[0].counterexamples[0].input["rule"]

    # 4. Ambiguous YAML: anchors/aliases, merge keys, custom tags
    for bad_yaml in [
        "base: &b\n  x: 1\ncountry_code: US\nref: *b\n",
        "country_code: !custom US\n",
    ]:
        rep_y = execute_verification(adapter, _cfg_req("app.yaml", bad_yaml), ctrl)
        assert rep_y.overall_status == VerdictStatus.VIOLATED

    # 5. Excessive nesting depth (> 8)
    deep_obj: dict = {"leaf": "ok"}
    for _ in range(10):
        deep_obj = {"sub": deep_obj}
    deep_obj.update({"country_code": "US", "feature_mode": "off", "min_replicas": 1, "max_replicas": 2, "tls_enabled": True})
    rep_deep = execute_verification(adapter, _cfg_req("app.json", json.dumps(deep_obj)), ctrl)
    assert rep_deep.overall_status == VerdictStatus.VIOLATED
    assert rep_deep.results[0].counterexamples[0].input["rule"] == "max_nesting_depth"

    # 6. Unknown / unresolved sentinel value -> INCONCLUSIVE
    unk_json = json.dumps(
        {
            "country_code": "<UNKNOWN>",
            "feature_mode": "off",
            "min_replicas": 1,
            "max_replicas": 2,
            "tls_enabled": True,
        }
    )
    rep_unk = execute_verification(adapter, _cfg_req("app.json", unk_json), ctrl)
    assert rep_unk.overall_status == VerdictStatus.INCONCLUSIVE
