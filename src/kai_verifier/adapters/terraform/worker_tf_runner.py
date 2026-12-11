"""Self-contained resolved Terraform plan JSON evaluator executed INSIDE the isolated
Linux worker (M2-03). Uses zero cloud credentials and never runs terraform CLI/apply.
"""
from __future__ import annotations

import json
import sys
from typing import Any

PUBLIC_CIDRS: frozenset[str] = frozenset({"0.0.0.0/0", "::/0", "0.0.0.0"})
DB_PORTS: frozenset[int] = frozenset({5432, 3306, 1433, 1521, 27017, 6379})

DB_INSTANCE_TYPES: frozenset[str] = frozenset(
    {
        "aws_db_instance",
        "aws_rds_cluster",
        "aws_rds_cluster_instance",
        "azurerm_postgresql_flexible_server",
        "azurerm_mssql_server",
        "google_sql_database_instance",
    }
)

INGRESS_RULE_TYPES: frozenset[str] = frozenset(
    {
        "aws_security_group",
        "aws_security_group_rule",
        "aws_vpc_security_group_ingress_rule",
        "google_compute_firewall",
        "azurerm_postgresql_firewall_rule",
    }
)


def _port_range_covers_db(from_p: Any, to_p: Any, protocol: Any, db_ports: set[int]) -> bool:
    proto = str(protocol or "").lower()
    if proto in ("-1", "all"):
        return True
    if not isinstance(from_p, int) or not isinstance(to_p, int):
        return True
    if from_p == 0 and to_p in (0, 65535):
        return True
    return any(from_p <= p <= to_p for p in db_ports)


def evaluate_plan(plan: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    resource_changes = plan.get("resource_changes")
    if not isinstance(resource_changes, list):
        return {
            "status": "ERROR",
            "reason": "Terraform plan JSON missing 'resource_changes' list",
        }

    db_ports = set(spec.get("protected_db_ports", list(DB_PORTS)))
    public_cidrs = set(spec.get("prohibited_cidrs", list(PUBLIC_CIDRS)))

    violations: list[dict[str, Any]] = []
    unknowns: list[dict[str, Any]] = []
    inspected_addresses: list[str] = []

    for rc in resource_changes:
        if not isinstance(rc, dict):
            continue
        address = str(rc.get("address") or f"{rc.get('type')}.{rc.get('name')}")
        rtype = str(rc.get("type") or "")
        change = rc.get("change") or {}
        actions = change.get("actions") or []
        if actions == ["delete"] or actions == ["no-op"]:
            # Note: evaluate no-op/create/update active state unless deleted; keep no-op if after is present
            if actions == ["delete"]:
                continue

        after = change.get("after") if isinstance(change.get("after"), dict) else {}
        after_unknown = change.get("after_unknown") if isinstance(change.get("after_unknown"), dict) else {}

        # 1. Database instance public accessibility flags
        if rtype in DB_INSTANCE_TYPES:
            inspected_addresses.append(address)
            for flag_field in ("publicly_accessible", "public_network_access_enabled"):
                if after_unknown.get(flag_field) is True:
                    unknowns.append(
                        {
                            "resource_address": address,
                            "field": f"change.after_unknown.{flag_field}",
                            "detail": f"Controlling field {flag_field!r} on {address} is unknown/computed at plan time",
                        }
                    )
                elif after.get(flag_field) is True:
                    violations.append(
                        {
                            "resource_address": address,
                            "field": f"change.after.{flag_field}",
                            "actual": True,
                            "expected": False,
                            "detail": f"Database resource {address} sets {flag_field}=true (public ingress enabled)",
                        }
                    )

            # Google Cloud SQL settings.ip_configuration.ipv4_enabled + authorized_networks
            if rtype == "google_sql_database_instance":
                unk_settings = after_unknown.get("settings")
                if unk_settings is True:
                    unknowns.append(
                        {
                            "resource_address": address,
                            "field": "change.after_unknown.settings",
                            "detail": f"Computed settings block on {address} controls IP configuration",
                        }
                    )

        # 2. Security group / firewall ingress rules
        if rtype in INGRESS_RULE_TYPES:
            inspected_addresses.append(address)
            # Standalone rule fields
            if rtype in ("aws_security_group_rule", "aws_vpc_security_group_ingress_rule"):
                rule_type = str(after.get("type", "ingress")).lower()
                if rule_type == "ingress":
                    for cfield in ("cidr_ipv4", "cidr_ipv6", "cidr_blocks", "ipv6_cidr_blocks"):
                        if after_unknown.get(cfield) is True or (
                            isinstance(after_unknown.get(cfield), list) and any(after_unknown.get(cfield))
                        ):
                            unknowns.append(
                                {
                                    "resource_address": address,
                                    "field": f"change.after_unknown.{cfield}",
                                    "detail": f"Ingress CIDR {cfield!r} on {address} is computed/unknown",
                                }
                            )
                            continue
                        val = after.get(cfield)
                        cidrs = [val] if isinstance(val, str) else (val if isinstance(val, list) else [])
                        from_p = after.get("from_port")
                        to_p = after.get("to_port")
                        proto = after.get("ip_protocol") or after.get("protocol")
                        if any(c in public_cidrs for c in cidrs):
                            if after_unknown.get("from_port") is True or after_unknown.get("to_port") is True:
                                unknowns.append(
                                    {
                                        "resource_address": address,
                                        "field": "change.after_unknown.from_port",
                                        "detail": f"Public CIDR rule on {address} has unknown/computed port range",
                                    }
                                )
                            elif _port_range_covers_db(from_p, to_p, proto, db_ports):
                                bad_c = next(c for c in cidrs if c in public_cidrs)
                                violations.append(
                                    {
                                        "resource_address": address,
                                        "field": f"change.after.{cfield}",
                                        "actual": bad_c,
                                        "expected": "private CIDR (not 0.0.0.0/0 or ::/0) on database ports",
                                        "detail": f"Ingress rule {address} opens database port range to {bad_c}",
                                    }
                                )

            # Inline ingress blocks on aws_security_group
            if rtype == "aws_security_group":
                if after_unknown.get("ingress") is True:
                    unknowns.append(
                        {
                            "resource_address": address,
                            "field": "change.after_unknown.ingress",
                            "detail": f"Inline ingress block on {address} is unknown/computed",
                        }
                    )
                ingress_list = after.get("ingress") if isinstance(after.get("ingress"), list) else []
                unk_ing_list = after_unknown.get("ingress") if isinstance(after_unknown.get("ingress"), list) else []
                for idx, ing in enumerate(ingress_list):
                    if not isinstance(ing, dict):
                        continue
                    u_ing = unk_ing_list[idx] if idx < len(unk_ing_list) and isinstance(unk_ing_list[idx], dict) else {}
                    for cfield in ("cidr_blocks", "ipv6_cidr_blocks"):
                        if u_ing.get(cfield) is True or (
                            isinstance(u_ing.get(cfield), list) and any(u_ing.get(cfield))
                        ):
                            unknowns.append(
                                {
                                    "resource_address": address,
                                    "field": f"change.after_unknown.ingress[{idx}].{cfield}",
                                    "detail": f"Inline ingress[{idx}].{cfield} on {address} has unknown/computed CIDR",
                                }
                            )
                            continue
                        cidrs = ing.get(cfield) if isinstance(ing.get(cfield), list) else []
                        if any(c in public_cidrs for c in cidrs) and _port_range_covers_db(
                            ing.get("from_port"), ing.get("to_port"), ing.get("protocol"), db_ports
                        ):
                            bad_c = next(c for c in cidrs if c in public_cidrs)
                            violations.append(
                                {
                                    "resource_address": address,
                                    "field": f"change.after.ingress[{idx}].{cfield}",
                                    "actual": bad_c,
                                    "expected": "private CIDR (not 0.0.0.0/0 or ::/0)",
                                    "detail": f"Security group {address} ingress[{idx}] exposes database port to {bad_c}",
                                }
                            )

            # Azure PostgreSQL firewall rule (0.0.0.0 - 255.255.255.255 or 0.0.0.0 - 0.0.0.0)
            if rtype == "azurerm_postgresql_firewall_rule":
                if after_unknown.get("start_ip_address") is True or after_unknown.get("end_ip_address") is True:
                    unknowns.append(
                        {
                            "resource_address": address,
                            "field": "change.after_unknown.start_ip_address",
                            "detail": f"Firewall IP range on {address} is computed/unknown",
                        }
                    )
                elif after.get("start_ip_address") == "0.0.0.0":
                    violations.append(
                        {
                            "resource_address": address,
                            "field": "change.after.start_ip_address",
                            "actual": f"{after.get('start_ip_address')}-{after.get('end_ip_address')}",
                            "expected": "restricted private IP range",
                            "detail": f"Firewall rule {address} starts at 0.0.0.0 (public/Azure-wide database ingress)",
                        }
                    )

    if violations:
        v0 = violations[0]
        return {
            "status": "VIOLATED",
            "violations": violations,
            "unknowns": unknowns,
            "inspected_resources": inspected_addresses,
            "reason": v0["detail"],
        }

    if unknowns:
        u0 = unknowns[0]
        return {
            "status": "INCONCLUSIVE",
            "violations": [],
            "unknowns": unknowns,
            "inspected_resources": inspected_addresses,
            "reason": u0["detail"],
        }

    if not inspected_addresses:
        return {
            "status": "INCONCLUSIVE",
            "violations": [],
            "unknowns": [],
            "inspected_resources": [],
            "reason": "Submitted Terraform plan contains no recognized database or ingress resources to evaluate",
        }

    return {
        "status": "CHECKED_INSTANCE",
        "violations": [],
        "unknowns": [],
        "inspected_resources": inspected_addresses,
        "reason": f"Concrete Terraform plan passed public database ingress check across {len(inspected_addresses)} resource(s)",
    }


def main() -> int:
    with open("/work/in/job.json", "r", encoding="utf-8") as f:
        job = json.load(f)

    try:
        plan_doc = json.loads(job["plan_json"])
    except json.JSONDecodeError as exc:
        print(json.dumps({"status": "ERROR", "reason": f"Invalid Terraform plan JSON: {exc}"}))
        return 0

    if not isinstance(plan_doc, dict):
        print(json.dumps({"status": "ERROR", "reason": "Terraform plan JSON root must be an object"}))
        return 0

    out = evaluate_plan(plan_doc, job["spec"])
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
