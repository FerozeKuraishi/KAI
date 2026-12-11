"""Self-contained strict JSON & YAML 1.2 parser, JSON Schema validator, and cross-field
rule checker executed INSIDE the isolated Linux worker (M2-02).
"""
from __future__ import annotations

import io
import json
import sys
from typing import Any

import jsonschema
from jsonschema.validators import Draft202012Validator
import ruamel.yaml
from ruamel.yaml.constructor import DuplicateKeyError
from ruamel.yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode
from ruamel.yaml.tokens import AliasToken, AnchorToken, TagToken

STANDARD_YAML12_TAGS: frozenset[str] = frozenset(
    {
        "tag:yaml.org,2002:map",
        "tag:yaml.org,2002:seq",
        "tag:yaml.org,2002:str",
        "tag:yaml.org,2002:int",
        "tag:yaml.org,2002:float",
        "tag:yaml.org,2002:bool",
        "tag:yaml.org,2002:null",
    }
)


class StrictParseViolation(Exception):
    def __init__(self, rule: str, field_path: str, message: str) -> None:
        super().__init__(message)
        self.rule = rule
        self.field_path = field_path
        self.message = message


def parse_strict_json(raw_text: str) -> Any:
    def no_dup_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                raise StrictParseViolation(
                    rule="strict_json_no_duplicate_keys",
                    field_path=k,
                    message=f"Duplicate JSON object key: {k!r}",
                )
            out[k] = v
        return out

    try:
        return json.loads(raw_text, object_pairs_hook=no_dup_pairs)
    except StrictParseViolation:
        raise
    except json.JSONDecodeError as exc:
        raise StrictParseViolation(
            rule="strict_json_syntax",
            field_path="$",
            message=f"Malformed JSON syntax: {exc}",
        ) from exc


def _inspect_yaml_node(node: Node | None, path: str, depth: int, max_depth: int) -> None:
    if node is None:
        return
    if depth > max_depth:
        raise StrictParseViolation(
            rule="max_nesting_depth",
            field_path=path,
            message=f"Configuration nesting depth {depth} exceeds limit {max_depth}",
        )
    if node.tag not in STANDARD_YAML12_TAGS:
        raise StrictParseViolation(
            rule="strict_yaml12_no_custom_tags",
            field_path=path,
            message=f"Unsupported or custom YAML tag {node.tag!r} at {path}",
        )
    if isinstance(node, MappingNode):
        seen: set[str] = set()
        for k_node, v_node in node.value:
            if isinstance(k_node, ScalarNode) and k_node.value == "<<":
                raise StrictParseViolation(
                    rule="strict_yaml12_no_merge_keys",
                    field_path=f"{path}.<<",
                    message=f"YAML merge key '<<' is prohibited at {path}",
                )
            k_repr = k_node.value if isinstance(k_node, ScalarNode) else str(k_node)
            if k_repr in seen:
                raise StrictParseViolation(
                    rule="strict_yaml12_no_duplicate_keys",
                    field_path=f"{path}.{k_repr}",
                    message=f"Duplicate YAML mapping key {k_repr!r} at {path}",
                )
            seen.add(k_repr)
            _inspect_yaml_node(v_node, f"{path}.{k_repr}", depth + 1, max_depth)
    elif isinstance(node, SequenceNode):
        for idx, item in enumerate(node.value):
            _inspect_yaml_node(item, f"{path}[{idx}]", depth + 1, max_depth)


def parse_strict_yaml12(raw_text: str, max_depth: int) -> Any:
    # 1. Token scan to reject anchors, aliases, and explicit custom tag tokens upfront
    scanner_yaml = ruamel.yaml.YAML(typ="safe", pure=True)
    scanner_yaml.version = (1, 2)
    try:
        for tok in scanner_yaml.scan(io.StringIO(raw_text)):
            if isinstance(tok, (AnchorToken, AliasToken)):
                raise StrictParseViolation(
                    rule="strict_yaml12_no_anchors_or_aliases",
                    field_path="$",
                    message=f"YAML anchor/alias construct ({type(tok).__name__}) is prohibited",
                )
            if isinstance(tok, TagToken):
                raise StrictParseViolation(
                    rule="strict_yaml12_no_custom_tags",
                    field_path="$",
                    message=f"Explicit YAML tag token ({tok.value}) is prohibited",
                )
    except StrictParseViolation:
        raise
    except Exception as exc:
        raise StrictParseViolation(
            rule="strict_yaml12_syntax",
            field_path="$",
            message=f"YAML scan error: {exc}",
        ) from exc

    # 2. Compose node tree to inspect tags, merge keys, nested duplicate keys, and nesting depth
    comp_yaml = ruamel.yaml.YAML(typ="safe", pure=True)
    comp_yaml.version = (1, 2)
    comp_yaml.allow_duplicate_keys = False
    try:
        root_node = comp_yaml.compose(io.StringIO(raw_text))
    except DuplicateKeyError as exc:
        raise StrictParseViolation(
            rule="strict_yaml12_no_duplicate_keys",
            field_path="$",
            message=f"Duplicate YAML key: {exc}",
        ) from exc
    except Exception as exc:
        raise StrictParseViolation(
            rule="strict_yaml12_syntax",
            field_path="$",
            message=f"YAML compose error: {exc}",
        ) from exc

    _inspect_yaml_node(root_node, "$", depth=1, max_depth=max_depth)

    # 3. Construct pure YAML 1.2 Python values (in YAML 1.2, NO/on/off/yes are strings, not booleans!)
    loader = ruamel.yaml.YAML(typ="safe", pure=True)
    loader.version = (1, 2)
    loader.allow_duplicate_keys = False
    try:
        return loader.load(io.StringIO(raw_text))
    except DuplicateKeyError as exc:
        raise StrictParseViolation(
            rule="strict_yaml12_no_duplicate_keys",
            field_path="$",
            message=f"Duplicate YAML key: {exc}",
        ) from exc


def check_depth_and_unknowns(obj: Any, path: str, depth: int, max_depth: int, unknown_sentinels: set[str]) -> str | None:
    if depth > max_depth:
        raise StrictParseViolation(
            rule="max_nesting_depth",
            field_path=path,
            message=f"Configuration nesting depth {depth} exceeds limit {max_depth}",
        )
    if isinstance(obj, str) and obj in unknown_sentinels:
        return path
    if isinstance(obj, dict):
        if obj.get("$unknown") is True:
            return path
        for k, v in obj.items():
            found = check_depth_and_unknowns(v, f"{path}.{k}", depth + 1, max_depth, unknown_sentinels)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            found = check_depth_and_unknowns(item, f"{path}[{idx}]", depth + 1, max_depth, unknown_sentinels)
            if found is not None:
                return found
    return None


def resolve_dot_path(doc: Any, dot_path: str) -> tuple[bool, Any]:
    curr = doc
    for seg in dot_path.split("."):
        if isinstance(curr, dict) and seg in curr:
            curr = curr[seg]
        else:
            return False, None
    return True, curr


def evaluate_cross_field_rule(doc: Any, rule: dict[str, Any]) -> tuple[bool, str, str]:
    rid = str(rule["id"])
    op = str(rule["op"])

    if op in ("lt", "lte", "gt", "gte", "eq", "neq"):
        lp, rp = str(rule["left_path"]), str(rule["right_path"])
        ok_l, lv = resolve_dot_path(doc, lp)
        ok_r, rv = resolve_dot_path(doc, rp)
        if not ok_l:
            return False, lp, f"Rule {rid}: missing left field {lp!r}"
        if not ok_r:
            return False, rp, f"Rule {rid}: missing right field {rp!r}"
        passed = (
            (lv < rv) if op == "lt"
            else (lv <= rv) if op == "lte"
            else (lv > rv) if op == "gt"
            else (lv >= rv) if op == "gte"
            else (lv == rv) if op == "eq"
            else (lv != rv)
        )
        return passed, lp, f"Rule {rid} ({lp} {op} {rp}) failed: {lv!r} vs {rv!r}"

    if op == "implies_eq":
        if_p, if_val = str(rule["if_path"]), rule["if_equals"]
        then_p, then_val = str(rule["then_path"]), rule["then_equals"]
        ok_if, actual_if = resolve_dot_path(doc, if_p)
        if not ok_if or actual_if != if_val:
            return True, then_p, ""
        ok_then, actual_then = resolve_dot_path(doc, then_p)
        if not ok_then or actual_then != then_val:
            return (
                False,
                then_p,
                f"Rule {rid}: when {if_p}=={if_val!r}, {then_p} must equal {then_val!r} (got {actual_then!r})",
            )
        return True, then_p, ""

    raise ValueError(f"Unsupported cross_field_rule op: {op!r}")


def main() -> int:
    with open("/work/in/job.json", "r", encoding="utf-8") as f:
        job = json.load(f)

    fmt: str = job["format"]
    raw_content: str = job["content"]
    spec: dict[str, Any] = job["spec"]
    max_depth: int = int(spec.get("max_nesting_depth", 16))
    unknown_sentinels: set[str] = set(spec.get("unknown_sentinels", ["<UNKNOWN>", "${UNKNOWN}"]))

    versions = {
        "ruamel_yaml": ruamel.yaml.__version__,
        "jsonschema": jsonschema.__version__,
        "yaml_version": "1.2",
    }

    try:
        if fmt == "json":
            doc = parse_strict_json(raw_content)
        elif fmt == "yaml":
            doc = parse_strict_yaml12(raw_content, max_depth=max_depth)
        else:
            print(json.dumps({"status": "UNSUPPORTED", "reason": f"Unsupported config format {fmt!r}", "versions": versions}))
            return 0

        unknown_path = check_depth_and_unknowns(doc, "$", 1, max_depth, unknown_sentinels)
    except StrictParseViolation as exc:
        print(
            json.dumps(
                {
                    "status": "VIOLATED",
                    "offending_field": exc.field_path,
                    "offending_rule": exc.rule,
                    "reason": exc.message,
                    "versions": versions,
                }
            )
        )
        return 0

    if unknown_path is not None:
        print(
            json.dumps(
                {
                    "status": "INCONCLUSIVE",
                    "offending_field": unknown_path,
                    "offending_rule": "unresolved_unknown_value",
                    "reason": f"Unresolved/unknown value at {unknown_path} prevents concrete validation",
                    "versions": versions,
                }
            )
        )
        return 0

    schema = spec.get("schema")
    if isinstance(schema, dict):
        validator = Draft202012Validator(schema)
        errors = sorted(validator.iter_errors(doc), key=lambda e: list(e.absolute_path))
        if errors:
            first = errors[0]
            fpath = "$." + ".".join(str(p) for p in first.absolute_path) if first.absolute_path else "$"
            if first.validator == "required":
                # Identify missing field name directly in path
                fpath = f"{fpath} ({first.message})"
            print(
                json.dumps(
                    {
                        "status": "VIOLATED",
                        "offending_field": fpath,
                        "offending_rule": f"jsonschema:{first.validator}",
                        "reason": first.message,
                        "versions": versions,
                    }
                )
            )
            return 0

    for rule in spec.get("cross_field_rules") or []:
        try:
            ok, fpath, msg = evaluate_cross_field_rule(doc, rule)
        except ValueError as exc:
            print(json.dumps({"status": "UNSUPPORTED", "reason": str(exc), "versions": versions}))
            return 0
        if not ok:
            print(
                json.dumps(
                    {
                        "status": "VIOLATED",
                        "offending_field": fpath,
                        "offending_rule": str(rule["id"]),
                        "reason": msg,
                        "versions": versions,
                    }
                )
            )
            return 0

    print(
        json.dumps(
            {
                "status": "CHECKED_INSTANCE",
                "reason": f"Concrete {fmt.upper()} document passed strict parsing, JSON Schema, and cross-field rules",
                "versions": versions,
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
