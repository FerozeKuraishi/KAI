"""Consistency tests for the interactive KAI Architecture Explorer."""
from __future__ import annotations

import copy
import importlib.util
import json
import re
from pathlib import Path
from typing import Any, Callable, get_args

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from kai_verifier.api import create_app
from kai_verifier.ci_gate import CallerAssurancePolicy, CIGateExitCode, evaluate_report_against_policy
from kai_verifier.models import AssuranceClass, VerdictStatus, VerificationReport
from kai_verifier.registry import build_default_registry
from tools.workbench import server as wb_server

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCH_DATA_PATH = REPO_ROOT / "tools" / "workbench" / "static" / "architecture_data.json"
STANDALONE_HTML = REPO_ROOT / "docs" / "KAI_INTERACTIVE_ARCHITECTURE.html"


def test_architecture_assets_served_by_workbench() -> None:
    client = TestClient(wb_server.app)
    home = client.get("/")
    assert home.status_code == 200
    for marker in ('id="nav-arch"', 'id="mode-arch"', "/static/architecture.css", "/static/architecture.js"):
        assert marker in home.text, marker

    data_resp = client.get("/static/architecture_data.json")
    assert data_resp.status_code == 200
    data = data_resp.json()
    assert data["schema_version"] == "kai-architecture-v1"
    assert len(data["overview"]["stages"]) == 4
    assert len(data["overview"]["verdicts"]) == 8
    assert len(data["verifiers"]) == 7


def test_architecture_data_matches_live_registry_and_corpus() -> None:
    data = json.loads(ARCH_DATA_PATH.read_text(encoding="utf-8"))
    live_caps = {c.capability_id: c.model_dump(mode="json") for c in build_default_registry().list_capabilities()}
    manifest = json.loads((REPO_ROOT / "evaluation" / "corpus_manifest.json").read_text(encoding="utf-8"))
    manifest_ids = {c["case_id"] for c in manifest["cases"]}

    doc_verifiers = {v["capability_id"]: v for v in data["verifiers"]}
    assert set(doc_verifiers.keys()) == set(live_caps.keys())

    for cid, cap in live_caps.items():
        v = doc_verifiers[cid]
        for field in (
            "capability_id",
            "engine",
            "artifact_kind",
            "accepted_spec_format",
            "worker_image_id",
            "assurance_class",
        ):
            assert v[field] == cap[field], f"{cid}.{field}: {v[field]!r} != {cap[field]!r}"

        trio = v["example_trio"]
        for slot in ("safe", "buggy", "fail_closed"):
            assert trio[slot]["case_id"] in manifest_ids, f"{cid}.example_trio.{slot} unknown case_id"


def test_standalone_architecture_html_is_offline_and_complete() -> None:
    assert STANDALONE_HTML.is_file()
    html = STANDALONE_HTML.read_text(encoding="utf-8")
    assert not re.search(r'<(?:script|link)[^>]+(?:src|href)="https?://', html, re.IGNORECASE)
    assert "window.KAI_ARCH_DATA" in html
    for cid in ("openjml", "z3_constraints", "sql", "orm_capture", "configuration", "terraform", "rego"):
        assert f'"{cid}"' in html, cid


# ---- The guide must describe what KAI really does -------------------------
DATA = json.loads(ARCH_DATA_PATH.read_text(encoding="utf-8"))
GUIDES = {v["capability_id"]: v for v in DATA["verifiers"]}
RECORDED_REPORT = REPO_ROOT / "evidence" / "demo" / "verifier-14e4b838" / "dev_oj_01_auth_ok.report.json"


def _template(capability_id: str) -> dict[str, Any]:
    return copy.deepcopy(GUIDES[capability_id]["input_guide"]["minimal_template"])


def _verify(request: dict[str, Any]) -> tuple[str, str]:
    """Run a request live and return the outcome in the guide's vocabulary, plus the reason."""
    response = TestClient(create_app(), raise_server_exceptions=False).post("/v1/verifications", json=request)
    if response.status_code != 200:
        return f"HTTP {response.status_code}", response.text
    report = response.json()
    return report["overall_status"], report["results"][0]["reason"]


def test_standalone_page_is_rebuilt_from_current_sources() -> None:
    spec = importlib.util.spec_from_file_location("build_arch_doc", REPO_ROOT / "scripts" / "build_arch_doc.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    assert STANDALONE_HTML.read_text(encoding="utf-8") == builder.build_html(), "run python scripts/build_arch_doc.py"


def test_documented_exit_codes_match_the_ci_gate() -> None:
    base = VerificationReport.model_validate_json(RECORDED_REPORT.read_text(encoding="utf-8"))
    assurance = {
        VerdictStatus.CHECKED_INSTANCE: AssuranceClass.INSTANCE_VALIDATION,
        VerdictStatus.BOUNDED_VERIFIED: AssuranceClass.BOUNDED,
    }
    documented = {v["status"]: v for v in DATA["overview"]["verdicts"]}
    assert set(documented) == {s.value for s in VerdictStatus}
    for status in VerdictStatus:
        result = base.results[0].model_copy(
            update={"status": status, "assurance": assurance.get(status, AssuranceClass.DEDUCTIVE)}
        )
        report = base.model_copy(
            update={
                "results": [result],
                "overall_status": status,
                "all_requested_properties_proven": status is VerdictStatus.PROVEN,
            }
        )
        for field, policy in (
            ("ci_strict", CallerAssurancePolicy.strict_deductive()),
            ("ci_instance", CallerAssurancePolicy.allow_concrete_instance_checks()),
        ):
            actual = int(evaluate_report_against_policy(report, policy).exit_code)
            assert documented[status.value][field] == f"exit {actual}", f"{status.value}.{field}"
    assert {g["exit_code"] for g in DATA["overview"]["ci_gates"]} == {int(c) for c in CIGateExitCode}


def test_output_checklists_name_real_report_fields() -> None:
    def resolve(path: str) -> None:
        model: Any = VerificationReport
        for part in path.replace("[]", "").split("."):
            assert isinstance(model, type) and issubclass(model, BaseModel), path
            assert part in model.model_fields, f"{path}: the report has no field {part!r}"
            annotation = model.model_fields[part].annotation
            model = next((a for a in get_args(annotation) if isinstance(a, type) and issubclass(a, BaseModel)), annotation)

    for guide in GUIDES.values():
        assert guide["output_checklist"]
        for row in guide["output_checklist"]:
            resolve(row["field"])


@pytest.mark.parametrize("capability_id", list(GUIDES))
def test_copyable_template_passes_verification(capability_id: str) -> None:
    expected = GUIDES[capability_id]["example_trio"]["safe"]["expected_verdict"]
    outcome, reason = _verify(_template(capability_id))
    assert outcome == expected, reason


def _file(request: dict[str, Any], part: str, suffix: str = ".json") -> dict[str, str]:
    return next(f for f in request[part]["files"] if f["path"].endswith(suffix))


def _edit_json(request: dict[str, Any], part: str, change: Callable[[dict[str, Any]], Any]) -> None:
    target = _file(request, part)
    document = json.loads(target["content"])
    change(document)
    target["content"] = json.dumps(document)


def _replace(request: dict[str, Any], suffix: str, old: str, new: str) -> None:
    target = _file(request, "artifact", suffix)
    assert old in target["content"], f"the template no longer contains {old!r}"
    target["content"] = target["content"].replace(old, new)


def _truncate(request: dict[str, Any], part: str) -> None:
    target = _file(request, part)
    target["content"] = target["content"][:-1]


def _drop_approved(request: dict[str, Any]) -> None:
    request["specification"]["files"] = [_file(request, "specification")]


def _rename_entrypoint(request: dict[str, Any], name: str) -> None:
    request["artifact"]["entrypoint"] = request["scope"]["entrypoint"] = name


def _set_cidr(request: dict[str, Any]) -> None:
    def open_to_ipv6(plan: dict[str, Any]) -> None:
        after = plan["resource_changes"][0]["change"]["after"]
        del after["cidr_ipv4"]
        after["cidr_ipv6"] = "::/0"

    _edit_json(request, "artifact", open_to_ipv6)
    _edit_json(request, "specification", lambda rule: rule.update(prohibited_cidrs=["0.0.0.0/0"]))


# One way to make each mistake listed in the guide, applied to that verifier's own template.
MISTAKES: dict[str, Callable[[dict[str, Any]], Any]] = {
    "java_locator_line": lambda r: r["obligations"][0]["locator"].update(line=2),
    "java_no_locator": lambda r: r["obligations"][0].pop("locator"),
    "java_no_compile": lambda r: _replace(r, ".java", "return x;", "return x"),
    "java_missing_method": lambda r: _rename_entrypoint(r, "ClassName.missing"),
    "java_extension": lambda r: r["artifact"]["files"][0].update(path="ClassName.txt"),
    "z3_unknown_id": lambda r: r["obligations"][0].update(id="OB-9"),
    "z3_undeclared_variable": lambda r: _edit_json(r, "artifact", lambda m: m["variables"][0].update(name="other")),
    "z3_mixed_types": lambda r: _edit_json(r, "artifact", lambda m: m["variables"][0].update(type="math_int")),
    "z3_bad_json": lambda r: _truncate(r, "specification"),
    "sql_missing_key": lambda r: _edit_json(r, "specification", lambda s: s.pop("tenant_column")),
    "sql_bad_json": lambda r: _truncate(r, "specification"),
    "sql_unknown_id": lambda r: r["obligations"][0].update(id="OB-9"),
    "sql_no_caller_param": lambda r: _edit_json(r, "specification", lambda s: s.pop("caller_tenant_param")),
    "sql_undeclared_column": lambda r: _replace(r, ".sql", "= :t", "= :t AND ghost = 1"),
    "sql_join": lambda r: _replace(r, ".sql", "FROM orders", "FROM orders JOIN users ON orders.id = users.id"),
    "orm_bad_json": lambda r: _truncate(r, "artifact"),
    "orm_missing_key": lambda r: _edit_json(r, "specification", lambda s: s.pop("columns")),
    "orm_no_provenance": lambda r: _edit_json(r, "artifact", lambda c: c.pop("identity_provenance")),
    "orm_unbound_param": lambda r: _edit_json(
        r, "specification", lambda s: s.update(required_tenant_parameter="not_bound")
    ),
    "cfg_bad_json": lambda r: _truncate(r, "specification"),
    "cfg_extension": lambda r: r["artifact"]["files"][0].update(path="service.txt"),
    "cfg_yes_string": lambda r: _replace(r, ".yaml", "tls_enabled: true", "tls_enabled: yes"),
    "cfg_missing_field": lambda r: _replace(r, ".yaml", "region_code: EU\n", ""),
    "cfg_alias": lambda r: _replace(r, ".yaml", "env: prod", "env: &e prod\ncopy: *e"),
    "tf_no_plan": lambda r: r["artifact"].update(files=[{"path": "main.tf", "content": "# no plan"}]),
    "tf_bad_rule_json": lambda r: _truncate(r, "specification"),
    "tf_bad_plan_json": lambda r: _truncate(r, "artifact"),
    "tf_ipv4_only": _set_cidr,
    "tf_nothing_to_check": lambda r: _edit_json(r, "artifact", lambda p: p.update(resource_changes=[])),
    "rego_bad_json": lambda r: _truncate(r, "specification"),
    "rego_missing_key": lambda r: _edit_json(r, "specification", lambda s: s.pop("decision_path")),
    "rego_no_approved": _drop_approved,
    "rego_old_syntax": lambda r: _replace(r, ".rego", "allow if {", "allow {"),
    "rego_undefined": lambda r: _replace(r, ".rego", "default allow := false\n", ""),
}
DOCUMENTED = [(cid, m) for cid, g in GUIDES.items() for m in g["input_guide"]["common_mistakes"]]


def test_every_documented_mistake_has_a_live_check() -> None:
    assert sorted(m["id"] for _, m in DOCUMENTED) == sorted(MISTAKES)


@pytest.mark.parametrize(("capability_id", "entry"), DOCUMENTED, ids=[m["id"] for _, m in DOCUMENTED])
def test_documented_mistake_returns_what_the_guide_says(capability_id: str, entry: dict[str, str]) -> None:
    request = _template(capability_id)
    MISTAKES[entry["id"]](request)
    outcome, reason = _verify(request)
    assert outcome == entry["result"], reason
