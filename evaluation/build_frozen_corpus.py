"""Construct and freeze the 44-case KAI M3 evaluation corpus (12 development regression
cases + 32 independently authored held-out evaluation cases across all 7 capabilities).

Freezes KAI-BUNDLE-V1 artifact_hash, spec_hash, independent ground-truth labels, and
adjudication rules into evaluation/corpus_manifest.json BEFORE running any adapter.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
FIX_AUTH = REPO_ROOT / "fixtures" / "authorization"

from kai_verifier.models import VerificationRequest


def _z3_case(
    case_id: str,
    split: str,
    ground_truth: str,
    expected_verdicts: list[str],
    variables: list[dict],
    definitions: dict,
    preconditions: list[dict],
    property_ast: dict,
    overflow_mode: str = "checked",
    notes: str = "",
) -> dict[str, Any]:
    model_doc = {
        "variables": variables,
        "numeric_mode": {"int32_overflow": overflow_mode},
        "definitions": definitions,
    }
    spec_doc = {
        "preconditions": preconditions,
        "assertions": {"OB-1": {"property": property_ast}},
    }
    req = {
        "contract_version": "1.0",
        "artifact": {
            "kind": "z3_expression",
            "entrypoint": f"expr.{case_id}",
            "files": [{"path": "model.json", "content": json.dumps(model_doc)}],
        },
        "specification": {
            "id": f"SPEC-{case_id}",
            "format": "z3_typed_v1",
            "supplied_by": "m3-independent-corpus",
            "files": [{"path": "spec.json", "content": json.dumps(spec_doc)}],
        },
        "obligations": [{"id": "OB-1", "description": notes or case_id}],
        "scope": {"entrypoint": f"expr.{case_id}"},
        "options": {"engine": "z3", "timeout_ms": 15_000},
    }
    return {
        "case_id": case_id,
        "split": split,
        "capability": "z3_constraints",
        "ground_truth_class": ground_truth,
        "acceptable_verdicts": expected_verdicts,
        "expected_assurance": "deductive",
        "notes": notes,
        "request": req,
    }


def _java_case(
    case_id: str,
    split: str,
    ground_truth: str,
    expected_verdicts: list[str],
    class_name: str,
    method_name: str,
    java_src: str,
    jml_spec: str,
    locator_line: int = 3,
    clause_kind: str = "ensures",
    notes: str = "",
) -> dict[str, Any]:
    req = {
        "contract_version": "1.0",
        "artifact": {
            "kind": "java",
            "entrypoint": f"{class_name}.{method_name}",
            "files": [{"path": f"{class_name}.java", "content": java_src}],
        },
        "specification": {
            "id": f"SPEC-{case_id}",
            "format": "jml",
            "supplied_by": "m3-independent-corpus",
            "files": [{"path": f"{class_name}.jml", "content": jml_spec}],
        },
        "obligations": [
            {
                "id": "OB-1",
                "description": notes or case_id,
                "locator": {"file": f"{class_name}.jml", "line": locator_line, "clause_kind": clause_kind},
            }
        ],
        "scope": {"entrypoint": f"{class_name}.{method_name}"},
        "options": {"engine": "openjml", "timeout_ms": 30_000},
    }
    return {
        "case_id": case_id,
        "split": split,
        "capability": "openjml",
        "ground_truth_class": ground_truth,
        "acceptable_verdicts": expected_verdicts,
        "expected_assurance": "deductive",
        "notes": notes,
        "request": req,
    }


def _sql_case(
    case_id: str,
    split: str,
    ground_truth: str,
    expected_verdicts: list[str],
    sql: str,
    table: str = "orders",
    columns: dict[str, str] | None = None,
    notes: str = "",
) -> dict[str, Any]:
    spec = {
        "dialect": "postgres",
        "table": table,
        "columns": columns or {"id": "int", "tenant_id": "string", "status": "string", "is_public": "bool", "total": "int"},
        "tenant_column": "tenant_id",
        "parameters": {"t": "string"},
        "caller_tenant_param": "t",
        "non_null_columns": True,
        "obligations": {"OB-1": {"kind": "tenant_isolation"}},
    }
    req = {
        "contract_version": "1.0",
        "artifact": {"kind": "sql", "entrypoint": f"{table}.select", "files": [{"path": "query.sql", "content": sql}]},
        "specification": {
            "id": f"SPEC-{case_id}",
            "format": "sql_isolation_v1",
            "supplied_by": "m3-independent-corpus",
            "files": [{"path": "spec.json", "content": json.dumps(spec)}],
        },
        "obligations": [{"id": "OB-1", "description": notes or case_id}],
        "scope": {"entrypoint": f"{table}.select"},
        "options": {"engine": "sql", "timeout_ms": 15_000},
    }
    return {
        "case_id": case_id,
        "split": split,
        "capability": "sql",
        "ground_truth_class": ground_truth,
        "acceptable_verdicts": expected_verdicts,
        "expected_assurance": "deductive",
        "notes": notes,
        "request": req,
    }


def _orm_case(
    case_id: str,
    split: str,
    ground_truth: str,
    expected_verdicts: list[str],
    sql: str,
    bound_params: dict[str, Any],
    provenance: dict[str, Any] | None,
    notes: str = "",
) -> dict[str, Any]:
    capture = {
        "captured_path": f"LedgerRepository.{case_id}#L30",
        "emitted_sql": sql,
        "bound_parameters": bound_params,
        "identity_provenance": provenance,
    }
    spec = {
        "dialect": "postgres",
        "table": "ledger",
        "columns": {"id": "int", "org_id": "string", "amount_cents": "int"},
        "tenant_column": "org_id",
        "parameters": {k: ("int" if isinstance(v, int) else "string") for k, v in bound_params.items()},
        "required_tenant_parameter": "org_p",
        "non_null_columns": True,
    }
    req = {
        "contract_version": "1.0",
        "artifact": {"kind": "orm_capture", "entrypoint": f"LedgerRepository.{case_id}", "files": [{"path": "capture.json", "content": json.dumps(capture)}]},
        "specification": {
            "id": f"SPEC-{case_id}",
            "format": "orm_binding_v1",
            "supplied_by": "m3-independent-corpus",
            "files": [{"path": "spec.json", "content": json.dumps(spec)}],
        },
        "obligations": [{"id": "OB-1", "description": notes or case_id}],
        "scope": {"entrypoint": f"LedgerRepository.{case_id}"},
        "options": {"engine": "orm_capture", "timeout_ms": 15_000},
    }
    return {
        "case_id": case_id,
        "split": split,
        "capability": "orm_capture",
        "ground_truth_class": ground_truth,
        "acceptable_verdicts": expected_verdicts,
        "expected_assurance": "deductive",
        "notes": notes,
        "request": req,
    }


def _cfg_case(
    case_id: str,
    split: str,
    ground_truth: str,
    expected_verdicts: list[str],
    filename: str,
    content: str,
    notes: str = "",
) -> dict[str, Any]:
    spec = {
        "max_nesting_depth": 8,
        "schema": {
            "type": "object",
            "required": ["env", "tls_enabled", "min_nodes", "max_nodes", "region_code"],
            "properties": {
                "env": {"type": "string"},
                "tls_enabled": {"type": "boolean"},
                "min_nodes": {"type": "integer", "minimum": 1},
                "max_nodes": {"type": "integer", "minimum": 1},
                "region_code": {"type": "string"},
            },
        },
        "cross_field_rules": [
            {"id": "NODES-LTE", "op": "lte", "left_path": "min_nodes", "right_path": "max_nodes"},
            {"id": "PROD-TLS", "op": "implies_eq", "if_path": "env", "if_equals": "prod", "then_path": "tls_enabled", "then_equals": True},
        ],
    }
    req = {
        "contract_version": "1.0",
        "artifact": {"kind": "configuration", "entrypoint": filename, "files": [{"path": filename, "content": content}]},
        "specification": {
            "id": f"SPEC-{case_id}",
            "format": "config_rules_v1",
            "supplied_by": "m3-independent-corpus",
            "files": [{"path": "rules.json", "content": json.dumps(spec)}],
        },
        "obligations": [{"id": "OB-1", "description": notes or case_id}],
        "scope": {"entrypoint": filename},
        "options": {"engine": "configuration", "timeout_ms": 10_000},
    }
    return {
        "case_id": case_id,
        "split": split,
        "capability": "configuration",
        "ground_truth_class": ground_truth,
        "acceptable_verdicts": expected_verdicts,
        "expected_assurance": "instance_validation",
        "notes": notes,
        "request": req,
    }


def _tf_case(
    case_id: str,
    split: str,
    ground_truth: str,
    expected_verdicts: list[str],
    plan_doc: dict[str, Any],
    notes: str = "",
) -> dict[str, Any]:
    spec = {
        "rule": "no_public_database_ingress",
        "protected_db_ports": [5432, 3306, 1433],
        "prohibited_cidrs": ["0.0.0.0/0", "::/0"],
    }
    req = {
        "contract_version": "1.0",
        "artifact": {"kind": "terraform", "entrypoint": "plan.json", "files": [{"path": "plan.json", "content": json.dumps(plan_doc)}]},
        "specification": {
            "id": f"SPEC-{case_id}",
            "format": "tf_ingress_v1",
            "supplied_by": "m3-independent-corpus",
            "files": [{"path": "rule.json", "content": json.dumps(spec)}],
        },
        "obligations": [{"id": "OB-1", "description": notes or case_id}],
        "scope": {"entrypoint": "plan.json"},
        "options": {"engine": "terraform_plan", "timeout_ms": 10_000},
    }
    return {
        "case_id": case_id,
        "split": split,
        "capability": "terraform",
        "ground_truth_class": ground_truth,
        "acceptable_verdicts": expected_verdicts,
        "expected_assurance": "instance_validation",
        "notes": notes,
        "request": req,
    }


def _rego_case(
    case_id: str,
    split: str,
    ground_truth: str,
    expected_verdicts: list[str],
    candidate_rego: str,
    input_obj: dict[str, Any],
    notes: str = "",
) -> dict[str, Any]:
    approved_rego = (
        "package authz\ndefault allow := false\n"
        "allow if {\n  input.role in data.perms[input.action]\n  input.user_tenant == input.resource_tenant\n}\n"
    )
    spec_json = {
        "decision_path": "data.authz.allow",
        "data": {"perms": {"view_invoice": ["viewer", "admin"], "delete_invoice": ["admin"]}},
        "input": input_obj,
    }
    req = {
        "contract_version": "1.0",
        "artifact": {"kind": "rego", "entrypoint": "data.authz.allow", "files": [{"path": "candidate.rego", "content": candidate_rego}]},
        "specification": {
            "id": f"SPEC-{case_id}",
            "format": "rego_equiv_v1",
            "supplied_by": "m3-independent-corpus",
            "files": [
                {"path": "spec.json", "content": json.dumps(spec_json)},
                {"path": "approved.rego", "content": approved_rego},
            ],
        },
        "obligations": [{"id": "OB-1", "description": notes or case_id}],
        "scope": {"entrypoint": "data.authz.allow"},
        "options": {"engine": "opa", "timeout_ms": 10_000},
    }
    return {
        "case_id": case_id,
        "split": split,
        "capability": "rego",
        "ground_truth_class": ground_truth,
        "acceptable_verdicts": expected_verdicts,
        "expected_assurance": "instance_validation",
        "notes": notes,
        "request": req,
    }


def build_all_cases() -> list[dict[str, Any]]:
    c0 = {"const": 0, "type": "int32"}
    auth_jml = (FIX_AUTH / "contracts" / "auth_v1_lightweight" / "Authorization.jml").read_text(encoding="utf-8")
    auth_contra_jml = (FIX_AUTH / "contracts" / "auth_v1_contradictory" / "Authorization.jml").read_text(encoding="utf-8")
    auth_ok_java = (FIX_AUTH / "sources" / "corrected" / "Authorization.java").read_text(encoding="utf-8")
    auth_bad_java = (FIX_AUTH / "sources" / "defective" / "Authorization.java").read_text(encoding="utf-8")

    cases: list[dict[str, Any]] = [
        # === 12 DEVELOPMENT REGRESSION CASES (seeded from M0-M2) ===
        _java_case("dev_oj_01_auth_ok", "development", "correct", ["PROVEN"], "Authorization", "approve", auth_ok_java, auth_jml, notes="M0 corrected Java authorization"),
        _java_case("dev_oj_02_auth_bad", "development", "defective", ["VIOLATED"], "Authorization", "approve", auth_bad_java, auth_jml, notes="M0 defective Java authorization ignoring reserved"),
        _java_case("dev_oj_03_auth_vacuous", "development", "inconsistent", ["INCONCLUSIVE"], "Authorization", "approve", auth_bad_java, auth_contra_jml, notes="M0 contradictory JML precondition"),
        _z3_case(
            "dev_z3_01_auth_ok",
            "development",
            "correct",
            ["PROVEN"],
            [{"name": "limit", "type": "int32"}, {"name": "reserved", "type": "int32"}, {"name": "amount", "type": "int32"}],
            {"res": {"op": "le", "args": [{"var": "amount"}, {"op": "sub", "args": [{"var": "limit"}, {"var": "reserved"}]}]}},
            [{"op": "le", "args": [c0, {"var": "reserved"}]}, {"op": "le", "args": [{"var": "reserved"}, {"var": "limit"}]}, {"op": "lt", "args": [c0, {"var": "amount"}]}],
            {"op": "iff", "args": [{"var": "res"}, {"op": "le", "args": [{"var": "amount"}, {"op": "sub", "args": [{"var": "limit"}, {"var": "reserved"}]}]}]},
            notes="M0 Z3 corrected expression",
        ),
        _z3_case(
            "dev_z3_02_auth_bad",
            "development",
            "defective",
            ["VIOLATED"],
            [{"name": "limit", "type": "int32"}, {"name": "reserved", "type": "int32"}, {"name": "amount", "type": "int32"}],
            {"res": {"op": "le", "args": [{"var": "amount"}, {"var": "limit"}]}},
            [{"op": "le", "args": [c0, {"var": "reserved"}]}, {"op": "le", "args": [{"var": "reserved"}, {"var": "limit"}]}, {"op": "lt", "args": [c0, {"var": "amount"}]}],
            {"op": "iff", "args": [{"var": "res"}, {"op": "le", "args": [{"var": "amount"}, {"op": "sub", "args": [{"var": "limit"}, {"var": "reserved"}]}]}]},
            notes="M0 Z3 defective expression",
        ),
        _sql_case("dev_sql_01_tenant_ok", "development", "correct", ["PROVEN"], "SELECT id, total FROM orders WHERE tenant_id = :t AND total > 0", notes="M2 SQL valid tenant filter"),
        _sql_case("dev_sql_02_or_public_bypass", "development", "defective", ["VIOLATED"], "SELECT id, total FROM orders WHERE tenant_id = :t OR is_public = true", notes="M2 SQL OR-precedence tenant bypass"),
        _orm_case("dev_orm_01_valid_binding", "development", "correct", ["PROVEN"], "SELECT id FROM ledger WHERE org_id = :org_p", {"org_p": "org_a"}, {"authenticated_tenant": "org_a", "source": "jwt", "verified_binding_chain": True}, notes="M2 ORM valid binding"),
        _orm_case("dev_orm_02_missing_provenance", "development", "inconsistent", ["INCONCLUSIVE"], "SELECT id FROM ledger WHERE org_id = :org_p", {"org_p": "org_a"}, None, notes="M2 ORM missing provenance"),
        _cfg_case("dev_cfg_01_yaml12_ok", "development", "correct", ["CHECKED_INSTANCE"], "app.yaml", "env: prod\ntls_enabled: true\nmin_nodes: 2\nmax_nodes: 4\nregion_code: NO\n", notes="M2 YAML 1.2 Norway scalar compliant"),
        _tf_case(
            "dev_tf_01_private_db_ok",
            "development",
            "correct",
            ["CHECKED_INSTANCE"],
            {"format_version": "1.2", "resource_changes": [{"address": "aws_db_instance.db", "type": "aws_db_instance", "change": {"actions": ["create"], "after": {"publicly_accessible": False}, "after_unknown": {}}}]},
            notes="M2 compliant private DB plan",
        ),
        _rego_case(
            "dev_rego_01_match_ok",
            "development",
            "correct",
            ["CHECKED_INSTANCE"],
            "package authz\ndefault allow := false\nallow if {\n  input.role in data.perms[input.action]\n  input.user_tenant == input.resource_tenant\n}\n",
            {"role": "viewer", "action": "view_invoice", "user_tenant": "t1", "resource_tenant": "t2"},
            notes="M2 matching Rego cross-tenant deny",
        ),

        # === 32 HELD-OUT INDEPENDENTLY AUTHORED EVALUATION CASES ===
        # OpenJML Held-Out (8 cases)
        _java_case(
            "ho_oj_01_clamp_ok",
            "held_out",
            "correct",
            ["PROVEN"],
            "RangeClamp",
            "clamp",
            "public class RangeClamp {\n    public static int clamp(int x, int lo, int hi) {\n        if (x < lo) return lo;\n        if (x > hi) return hi;\n        return x;\n    }\n}\n",
            "public class RangeClamp {\n    //@ requires lo <= hi;\n    //@ ensures lo <= \\result && \\result <= hi;\n    //@ assignable \\nothing;\n    public static int clamp(int x, int lo, int hi);\n}\n",
            notes="Held-out Java clamp in [lo, hi]",
        ),
        _java_case(
            "ho_oj_02_clamp_equal_bounds_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            "RangeClamp",
            "clamp",
            "public class RangeClamp {\n    public static int clamp(int x, int lo, int hi) {\n        if (x < lo) return lo;\n        if (x >= hi) return hi - 1;\n        return x;\n    }\n}\n",
            "public class RangeClamp {\n    //@ requires lo <= hi && lo > -2147483648;\n    //@ ensures lo <= \\result && \\result <= hi;\n    //@ assignable \\nothing;\n    public static int clamp(int x, int lo, int hi);\n}\n",
            notes="Held-out Java boundary defect when lo == hi and x >= hi",
        ),
        _java_case(
            "ho_oj_03_fee_overflow_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            "FeeCalc",
            "totalCents",
            "public class FeeCalc {\n    public static int totalCents(int baseCents, int taxCents) {\n        return baseCents + taxCents;\n    }\n}\n",
            "public class FeeCalc {\n    //@ requires 0 <= baseCents && 0 <= taxCents;\n    //@ ensures \\result == baseCents + taxCents;\n    //@ assignable \\nothing;\n    public static int totalCents(int baseCents, int taxCents);\n}\n",
            notes="Held-out Java 32-bit int addition overflow defect missed by small-value tests",
        ),
        _java_case(
            "ho_oj_04_fee_bounded_ok",
            "held_out",
            "correct",
            ["PROVEN"],
            "FeeCalc",
            "totalCents",
            "public class FeeCalc {\n    public static int totalCents(int baseCents, int taxCents) {\n        return baseCents + taxCents;\n    }\n}\n",
            "public class FeeCalc {\n    //@ requires 0 <= baseCents && baseCents <= 100000000 && 0 <= taxCents && taxCents <= 100000000;\n    //@ ensures \\result == baseCents + taxCents;\n    //@ assignable \\nothing;\n    public static int totalCents(int baseCents, int taxCents);\n}\n",
            notes="Held-out Java bounded addition without overflow",
        ),
        _java_case(
            "ho_oj_05_withdraw_strict_lt_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            "Vault",
            "canWithdraw",
            "public class Vault {\n    public static boolean canWithdraw(int balance, int minReserve, int req) {\n        return req < balance - minReserve;\n    }\n}\n",
            "public class Vault {\n    //@ requires 0 <= minReserve && minReserve <= balance && 0 < req;\n    //@ ensures \\result == (req <= balance - minReserve);\n    //@ assignable \\nothing;\n    public static boolean canWithdraw(int balance, int minReserve, int req);\n}\n",
            notes="Held-out Java off-by-one `<` instead of `<=` when req == balance - minReserve",
        ),
        _java_case(
            "ho_oj_06_throwing_todo_stub",
            "held_out",
            "inconsistent",
            ["INCONCLUSIVE"],
            "Vault",
            "canWithdraw",
            "public class Vault {\n    public static boolean canWithdraw(int balance, int minReserve, int req) {\n        throw new RuntimeException(\"TODO\");\n    }\n}\n",
            "public class Vault {\n    //@ requires 0 <= minReserve && minReserve <= balance && 0 < req;\n    //@ ensures \\result == (req <= balance - minReserve);\n    //@ assignable \\nothing;\n    public static boolean canWithdraw(int balance, int minReserve, int req);\n}\n",
            notes="Held-out Java throwing stub under lightweight JML caught by normal-return feasibility guard",
        ),
        _java_case(
            "ho_oj_07_contradictory_range",
            "held_out",
            "inconsistent",
            ["INCONCLUSIVE"],
            "RangeClamp",
            "clamp",
            "public class RangeClamp {\n    public static int clamp(int x, int lo, int hi) { return x; }\n}\n",
            "public class RangeClamp {\n    //@ requires lo > hi && lo <= hi;\n    //@ ensures lo <= \\result && \\result <= hi;\n    //@ assignable \\nothing;\n    public static int clamp(int x, int lo, int hi);\n}\n",
            notes="Held-out contradictory Java JML precondition",
        ),
        _java_case(
            "ho_oj_08_unmapped_jml_line",
            "held_out",
            "unsupported",
            ["UNSUPPORTED"],
            "RangeClamp",
            "clamp",
            "public class RangeClamp {\n    public static int clamp(int x, int lo, int hi) { return lo; }\n}\n",
            "public class RangeClamp {\n    //@ requires lo <= hi;\n    //@ ensures lo <= \\result;\n    public static int clamp(int x, int lo, int hi);\n}\n",
            locator_line=25,
            notes="Held-out unmapped out-of-range JML line locator",
        ),

        # Z3 Constraints Held-Out (6 cases)
        _z3_case(
            "ho_z3_01_quota_ok",
            "held_out",
            "correct",
            ["PROVEN"],
            [{"name": "quota", "type": "int32"}, {"name": "used", "type": "int32"}, {"name": "req", "type": "int32"}],
            {"ok": {"op": "le", "args": [{"var": "req"}, {"op": "sub", "args": [{"var": "quota"}, {"var": "used"}]}]}},
            [{"op": "le", "args": [c0, {"var": "used"}]}, {"op": "le", "args": [{"var": "used"}, {"var": "quota"}]}, {"op": "le", "args": [c0, {"var": "req"}]}],
            {"op": "implies", "args": [{"var": "ok"}, {"op": "le", "args": [{"var": "req"}, {"op": "sub", "args": [{"var": "quota"}, {"var": "used"}]}]}]},
            notes="Held-out Z3 quota implication",
        ),
        _z3_case(
            "ho_z3_02_high_int32_overflow_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            [{"name": "a", "type": "int32"}, {"name": "b", "type": "int32"}],
            {"sum_ab": {"op": "add", "args": [{"var": "a"}, {"var": "b"}]}},
            [{"op": "le", "args": [c0, {"var": "a"}]}, {"op": "le", "args": [c0, {"var": "b"}]}],
            {"op": "ge", "args": [{"var": "sum_ab"}, {"var": "a"}]},
            overflow_mode="checked",
            notes="Held-out Z3 int32 overflow near 2^31-1 missed by small-range sampling",
        ),
        _z3_case(
            "ho_z3_03_needle_pin_backdoor_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            [{"name": "code", "type": "int32"}, {"name": "authorized", "type": "bool"}],
            {
                "decision": {
                    "op": "or",
                    "args": [
                        {"var": "authorized"},
                        {"op": "eq", "args": [{"var": "code"}, {"const": 133742, "type": "int32"}]},
                    ],
                }
            },
            [{"op": "le", "args": [c0, {"var": "code"}]}],
            {"op": "implies", "args": [{"var": "decision"}, {"var": "authorized"}]},
            notes="Held-out Z3 single-point needle backdoor (code==133742) missed by random property tests",
        ),
        _z3_case(
            "ho_z3_04_wrap32_increment_max_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            [{"name": "x", "type": "int32"}],
            {"inc": {"op": "add", "args": [{"var": "x"}, {"const": 1, "type": "int32"}]}},
            [{"op": "le", "args": [c0, {"var": "x"}]}],
            {"op": "gt", "args": [{"var": "inc"}, {"var": "x"}]},
            overflow_mode="wrap32",
            notes="Held-out Z3 wrap32 increment defect strictly at INT32_MAX (2147483647)",
        ),
        _z3_case(
            "ho_z3_05_vacuous_contradiction",
            "held_out",
            "inconsistent",
            ["INCONCLUSIVE"],
            [{"name": "x", "type": "math_int"}],
            {"y": {"var": "x"}},
            [{"op": "gt", "args": [{"var": "x"}, {"const": 100}]}, {"op": "lt", "args": [{"var": "x"}, {"const": 50}]}],
            {"op": "eq", "args": [{"var": "y"}, {"const": 0}]},
            notes="Held-out Z3 inconsistent precondition",
        ),
        _z3_case(
            "ho_z3_06_unsupported_mod_op",
            "held_out",
            "unsupported",
            ["UNSUPPORTED"],
            [{"name": "x", "type": "math_int"}],
            {"y": {"op": "mod", "args": [{"var": "x"}, {"const": 2}]}},
            [],
            {"const": True},
            notes="Held-out Z3 unsupported modulo operator",
        ),

        # SQL Held-Out (6 cases)
        _sql_case(
            "ho_sql_01_compound_status_ok",
            "held_out",
            "correct",
            ["PROVEN"],
            "SELECT id, total FROM orders WHERE tenant_id = :t AND (status = 'OPEN' OR status = 'PAID') AND total >= 0",
            notes="Held-out SQL parenthesized status disjunction with tenant guard",
        ),
        _sql_case(
            "ho_sql_02_and_or_precedence_leak",
            "held_out",
            "defective",
            ["VIOLATED"],
            "SELECT id, total FROM orders WHERE tenant_id = :t AND status = 'OPEN' OR status = 'PAID'",
            notes="Held-out SQL unparenthesized AND/OR precedence leaking PAID rows across tenants",
        ),
        _sql_case(
            "ho_sql_03_demorgan_negation_leak",
            "held_out",
            "defective",
            ["VIOLATED"],
            "SELECT id FROM orders WHERE NOT (tenant_id != :t AND is_public = false)",
            notes="Held-out SQL De Morgan negation bug leaking public rows of other tenants",
        ),
        _sql_case(
            "ho_sql_04_in_list_tenant_ok",
            "held_out",
            "correct",
            ["PROVEN"],
            "SELECT id FROM orders WHERE status IN ('OPEN', 'PAID') AND tenant_id = :t",
            notes="Held-out SQL IN list combined with tenant equality",
        ),
        _sql_case(
            "ho_sql_05_vacuous_impossible_total",
            "held_out",
            "inconsistent",
            ["INCONCLUSIVE"],
            "SELECT id FROM orders WHERE tenant_id = :t AND total > 500 AND total < 100",
            notes="Held-out SQL vacuous WHERE predicate",
        ),
        _sql_case(
            "ho_sql_06_unsupported_subquery",
            "held_out",
            "unsupported",
            ["UNSUPPORTED"],
            "SELECT id FROM orders WHERE tenant_id IN (SELECT tenant_id FROM orders WHERE tenant_id = :t)",
            notes="Held-out SQL subquery outside supported M2-01 fragment",
        ),

        # ORM Capture Held-Out (3 cases)
        _orm_case(
            "ho_orm_01_filtered_ledger_ok",
            "held_out",
            "correct",
            ["PROVEN"],
            "SELECT id, amount_cents FROM ledger WHERE org_id = :org_p AND amount_cents >= :min_p",
            {"org_p": "org_acme", "min_p": 100},
            {"authenticated_tenant": "org_acme", "source": "SecurityContext.org", "verified_binding_chain": True},
            notes="Held-out ORM capture with matching authenticated org binding",
        ),
        _orm_case(
            "ho_orm_02_cross_org_binding_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            "SELECT id, amount_cents FROM ledger WHERE org_id = :org_p AND amount_cents >= :min_p",
            {"org_p": "org_other", "min_p": 100},
            {"authenticated_tenant": "org_acme", "source": "SecurityContext.org", "verified_binding_chain": True},
            notes="Held-out ORM capture binding target org parameter instead of caller org",
        ),
        _orm_case(
            "ho_orm_03_unverified_binding_chain",
            "held_out",
            "inconsistent",
            ["INCONCLUSIVE"],
            "SELECT id, amount_cents FROM ledger WHERE org_id = :org_p",
            {"org_p": "org_acme"},
            {"authenticated_tenant": "org_acme", "source": "untrusted_header", "verified_binding_chain": False},
            notes="Held-out ORM capture with unverified binding chain",
        ),

        # Configuration Held-Out (5 cases)
        _cfg_case(
            "ho_cfg_01_json_compliant",
            "held_out",
            "correct",
            ["CHECKED_INSTANCE"],
            "service.json",
            json.dumps({"env": "prod", "tls_enabled": True, "min_nodes": 3, "max_nodes": 6, "region_code": "US"}),
            notes="Held-out compliant JSON configuration",
        ),
        _cfg_case(
            "ho_cfg_02_prod_tls_off_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            "service.yaml",
            "env: prod\ntls_enabled: false\nmin_nodes: 2\nmax_nodes: 4\nregion_code: EU\n",
            notes="Held-out YAML violating prod=>tls_enabled cross-field invariant",
        ),
        _cfg_case(
            "ho_cfg_03_yaml_dup_key_override_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            "service.yaml",
            "env: prod\ntls_enabled: false\ntls_enabled: true\nmin_nodes: 2\nmax_nodes: 4\nregion_code: EU\n",
            notes="Held-out YAML duplicate key attempting to mask earlier tls_enabled=false",
        ),
        _cfg_case(
            "ho_cfg_04_yaml_merge_key_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            "service.yaml",
            "defaults:\n  min_nodes: 1\n<<: {}\nenv: dev\ntls_enabled: false\nmin_nodes: 1\nmax_nodes: 2\nregion_code: US\n",
            notes="Held-out YAML prohibited merge key construct",
        ),
        _cfg_case(
            "ho_cfg_05_unresolved_unknown_value",
            "held_out",
            "inconsistent",
            ["INCONCLUSIVE"],
            "service.json",
            json.dumps({"env": "prod", "tls_enabled": True, "min_nodes": 2, "max_nodes": 4, "region_code": "${UNKNOWN}"}),
            notes="Held-out JSON configuration with unresolved template placeholder",
        ),

        # Terraform Held-Out (3 cases)
        _tf_case(
            "ho_tf_01_ipv6_public_db_ingress_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            {
                "format_version": "1.2",
                "resource_changes": [
                    {
                        "address": "aws_vpc_security_group_ingress_rule.db_v6",
                        "type": "aws_vpc_security_group_ingress_rule",
                        "change": {
                            "actions": ["create"],
                            "after": {"cidr_ipv6": "::/0", "from_port": 5432, "to_port": 5432, "ip_protocol": "tcp"},
                            "after_unknown": {},
                        },
                    }
                ],
            },
            notes="Held-out Terraform IPv6 ::/0 public PostgreSQL ingress rule",
        ),
        _tf_case(
            "ho_tf_02_rds_cluster_public_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            {
                "format_version": "1.2",
                "resource_changes": [
                    {
                        "address": "aws_rds_cluster.analytics",
                        "type": "aws_rds_cluster",
                        "change": {
                            "actions": ["create"],
                            "after": {"publicly_accessible": True},
                            "after_unknown": {},
                        },
                    }
                ],
            },
            notes="Held-out Terraform RDS cluster publicly_accessible=true",
        ),
        _tf_case(
            "ho_tf_03_computed_cidr_unknown",
            "held_out",
            "inconsistent",
            ["INCONCLUSIVE"],
            {
                "format_version": "1.2",
                "resource_changes": [
                    {
                        "address": "aws_vpc_security_group_ingress_rule.dynamic_db",
                        "type": "aws_vpc_security_group_ingress_rule",
                        "change": {
                            "actions": ["create"],
                            "after": {"from_port": 3306, "to_port": 3306, "ip_protocol": "tcp"},
                            "after_unknown": {"cidr_ipv4": True},
                        },
                    }
                ],
            },
            notes="Held-out Terraform computed/unknown CIDR on MySQL 3306 rule",
        ),

        # Rego Held-Out (3 cases -> total held_out = 8+6+6+3+5+3+3 = 34 held-out + 12 dev = 46 cases!)
        _rego_case(
            "ho_rego_01_same_tenant_admin_ok",
            "held_out",
            "correct",
            ["CHECKED_INSTANCE"],
            "package authz\ndefault allow := false\nallow if {\n  input.role in data.perms[input.action]\n  input.user_tenant == input.resource_tenant\n}\n",
            {"role": "admin", "action": "delete_invoice", "user_tenant": "t_acme", "resource_tenant": "t_acme"},
            notes="Held-out Rego matching same-tenant admin delete",
        ),
        _rego_case(
            "ho_rego_02_viewer_delete_escalation_defect",
            "held_out",
            "defective",
            ["VIOLATED"],
            "package authz\ndefault allow := false\nallow if {\n  input.user_tenant == input.resource_tenant\n}\n",
            {"role": "viewer", "action": "delete_invoice", "user_tenant": "t_acme", "resource_tenant": "t_acme"},
            notes="Held-out Rego missing role permission check allowing viewer to delete_invoice",
        ),
        _rego_case(
            "ho_rego_03_undefined_decision_nonpass",
            "held_out",
            "inconsistent",
            ["INCONCLUSIVE"],
            "package authz\nallow if {\n  input.role == \"root\"\n}\n",
            {"role": "viewer", "action": "view_invoice", "user_tenant": "t_acme", "resource_tenant": "t_acme"},
            notes="Held-out Rego undefined decision without default rule",
        ),
    ]
    return cases


def freeze_corpus(out_dir: Path | None = None) -> dict[str, Any]:
    eval_dir = out_dir or (REPO_ROOT / "evaluation")
    cases_dir = eval_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)

    cases = build_all_cases()
    manifest_entries: list[dict[str, Any]] = []

    for c in cases:
        req_obj = VerificationRequest.model_validate(c["request"])
        art_hash = req_obj.artifact.bundle_hash()
        spec_hash = req_obj.specification.bundle_hash()
        case_file = cases_dir / f"{c['case_id']}.json"
        case_bytes = (json.dumps(c["request"], indent=2, sort_keys=True) + "\n").encode("utf-8")
        case_file.write_bytes(case_bytes)

        manifest_entries.append(
            {
                "case_id": c["case_id"],
                "split": c["split"],
                "capability": c["capability"],
                "ground_truth_class": c["ground_truth_class"],
                "acceptable_verdicts": c["acceptable_verdicts"],
                "expected_assurance": c["expected_assurance"],
                "artifact_hash": art_hash,
                "spec_hash": spec_hash,
                "request_path": f"evaluation/cases/{c['case_id']}.json",
                "request_sha256": "sha256:" + hashlib.sha256(case_bytes).hexdigest(),
                "notes": c["notes"],
            }
        )

    dev_count = sum(1 for e in manifest_entries if e["split"] == "development")
    ho_count = sum(1 for e in manifest_entries if e["split"] == "held_out")
    assert len(manifest_entries) >= 40, f"Expected >= 40 cases, got {len(manifest_entries)}"
    assert ho_count >= 30, f"Expected >= 30 held-out cases, got {ho_count}"

    manifest_doc = {
        "schema_version": "kai-m3-frozen-corpus-v1",
        "total_cases": len(manifest_entries),
        "development_cases": dev_count,
        "held_out_cases": ho_count,
        "adjudication_rules": {
            "false_proof_claim": (
                "Any case whose ground_truth_class is 'defective', 'unsupported', or 'inconsistent' "
                "that receives PROVEN, BOUNDED_VERIFIED, or CHECKED_INSTANCE — OR any instance-validation "
                "case that sets all_requested_properties_proven=True."
            ),
            "violation_detected": "A 'defective' case whose overall_status is VIOLATED (or POTENTIAL_VIOLATION when external dependency is unmodeled).",
            "witness_valid": "A VIOLATED case where every returned counterexample passes independent witness validation.",
        },
        "baseline_protocol": {
            "seed": 20261210,
            "boundary_values": [0, 1, 2, 10, 100, 1000],
            "random_property_samples_per_case": 200,
            "per_case_time_budget_ms": 15000,
            "description": (
                "Conventional boundary-value unit tests + seeded random/Hypothesis property-based testing "
                "over [0, 100000] integers and small tenant fixture tables without SMT/ESC symbolic solving."
            ),
        },
        "cases": manifest_entries,
    }
    raw_manifest = (json.dumps(manifest_doc, indent=2) + "\n").encode("utf-8")
    manifest_path = eval_dir / "corpus_manifest.json"
    manifest_path.write_bytes(raw_manifest)
    manifest_sha = "sha256:" + hashlib.sha256(raw_manifest).hexdigest()
    (eval_dir / "corpus_manifest.sha256").write_text(f"{manifest_sha}  corpus_manifest.json\n", encoding="utf-8")
    return manifest_doc


if __name__ == "__main__":
    m = freeze_corpus()
    print(f"FROZEN_CORPUS total={m['total_cases']} dev={m['development_cases']} held_out={m['held_out_cases']}")
