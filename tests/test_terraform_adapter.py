"""M2-03 tests for TerraformAdapter: compliant plan (CHECKED_INSTANCE), public database
ingress (VIOLATED with resource address and field), computed/unknown after_unknown value
controlling the decision (INCONCLUSIVE), and explicit HCL source-context disclosure.
"""
from __future__ import annotations

import json

from kai_verifier.adapters.base import execute_verification
from kai_verifier.adapters.terraform import TerraformAdapter
from kai_verifier.admission import BoundedAdmissionController
from kai_verifier.conformance import assert_adapter_conformance
from kai_verifier.models import AssuranceClass, VerdictStatus, VerificationRequest


def _tf_req(plan_doc: dict, include_hcl: bool = True) -> VerificationRequest:
    files = [{"path": "plan.json", "content": json.dumps(plan_doc)}]
    if include_hcl:
        files.append(
            {
                "path": "main.tf",
                "content": 'resource "aws_db_instance" "orders_db" {\n  engine = "postgres"\n}\n',
            }
        )
    spec = {
        "rule": "no_public_database_ingress",
        "protected_db_ports": [5432, 3306, 1433],
        "prohibited_cidrs": ["0.0.0.0/0", "::/0"],
    }
    return VerificationRequest.model_validate(
        {
            "contract_version": "1.0",
            "artifact": {"kind": "terraform", "entrypoint": "plan.json", "files": files},
            "specification": {
                "id": "TF-DB-INGRESS-V1",
                "format": "tf_ingress_v1",
                "supplied_by": "cloud-sec",
                "files": [{"path": "rule.json", "content": json.dumps(spec)}],
            },
            "obligations": [{"id": "TF-DB-001", "description": "No public database ingress"}],
            "scope": {"entrypoint": "plan.json"},
            "options": {"engine": "terraform_plan", "timeout_ms": 10_000},
        }
    )


def test_terraform_conformance_compliant_public_ingress_and_unknown_values():
    adapter = TerraformAdapter()
    ctrl = BoundedAdmissionController()

    # 1. Compliant private database + private CIDR security group -> CHECKED_INSTANCE
    compliant_plan = {
        "format_version": "1.2",
        "resource_changes": [
            {
                "address": "aws_db_instance.orders_db",
                "type": "aws_db_instance",
                "name": "orders_db",
                "change": {
                    "actions": ["create"],
                    "after": {"publicly_accessible": False},
                    "after_unknown": {"id": True, "arn": True},
                },
            },
            {
                "address": "aws_security_group.orders_db_sg",
                "type": "aws_security_group",
                "name": "orders_db_sg",
                "change": {
                    "actions": ["create"],
                    "after": {
                        "ingress": [
                            {"from_port": 5432, "to_port": 5432, "protocol": "tcp", "cidr_blocks": ["10.20.0.0/16"]}
                        ]
                    },
                    "after_unknown": {"id": True},
                },
            },
        ],
    }
    req_ok = _tf_req(compliant_plan, include_hcl=True)
    assert_adapter_conformance(adapter, req_ok)
    rep_ok = execute_verification(adapter, req_ok, ctrl)
    assert rep_ok.overall_status == VerdictStatus.CHECKED_INSTANCE
    assert rep_ok.results[0].assurance == AssuranceClass.INSTANCE_VALIDATION
    assert rep_ok.all_requested_properties_proven is False
    # Explicitly states decision uses plan.json while main.tf is context only
    assert rep_ok.evidence.extra["decision_input_used"] == "plan.json"
    assert rep_ok.evidence.extra["accompanying_hcl_context_only"] == ["main.tf"]

    # 2. Public database CIDR ingress (`0.0.0.0/0` on port 5432) -> VIOLATED with exact address & field!
    public_cidr_plan = {
        "format_version": "1.2",
        "resource_changes": [
            compliant_plan["resource_changes"][0],
            {
                "address": "aws_security_group.orders_db_sg",
                "type": "aws_security_group",
                "name": "orders_db_sg",
                "change": {
                    "actions": ["create"],
                    "after": {
                        "ingress": [
                            {"from_port": 5432, "to_port": 5432, "protocol": "tcp", "cidr_blocks": ["0.0.0.0/0"]}
                        ]
                    },
                    "after_unknown": {},
                },
            },
        ],
    }
    rep_bad = execute_verification(adapter, _tf_req(public_cidr_plan), ctrl)
    assert rep_bad.overall_status == VerdictStatus.VIOLATED
    cex = rep_bad.results[0].counterexamples[0]
    assert cex.input["resource_address"] == "aws_security_group.orders_db_sg"
    assert cex.input["field"] == "change.after.ingress[0].cidr_blocks"
    assert cex.actual == "0.0.0.0/0"

    # 3. Unknown / computed value controlling the decision (`after_unknown.publicly_accessible == True`) -> INCONCLUSIVE!
    unknown_plan = {
        "format_version": "1.2",
        "resource_changes": [
            {
                "address": "aws_db_instance.orders_db",
                "type": "aws_db_instance",
                "name": "orders_db",
                "change": {
                    "actions": ["create"],
                    "after": {},
                    "after_unknown": {"publicly_accessible": True},
                },
            }
        ],
    }
    rep_unk = execute_verification(adapter, _tf_req(unknown_plan), ctrl)
    assert rep_unk.overall_status == VerdictStatus.INCONCLUSIVE
    assert "aws_db_instance.orders_db" in rep_unk.results[0].reason
