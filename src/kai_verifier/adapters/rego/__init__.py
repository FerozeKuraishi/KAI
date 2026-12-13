"""Concrete OPA Rego decision evaluation adapter (`rego`, M2-04)."""

from kai_verifier.adapters.rego.rego_adapter import RegoAdapter

ADAPTER_CLASS = RegoAdapter
REGISTRATION_ORDER = 60

__all__ = ["RegoAdapter", "ADAPTER_CLASS", "REGISTRATION_ORDER"]
