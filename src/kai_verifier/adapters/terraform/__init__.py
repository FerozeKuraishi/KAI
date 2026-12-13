"""Resolved Terraform plan JSON concrete policy evaluator adapter (`terraform`, M2-03)."""

from kai_verifier.adapters.terraform.terraform_adapter import TerraformAdapter

ADAPTER_CLASS = TerraformAdapter
REGISTRATION_ORDER = 50

__all__ = ["TerraformAdapter", "ADAPTER_CLASS", "REGISTRATION_ORDER"]
