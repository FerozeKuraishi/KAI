"""Z3 typed constraint and expression-model adapter (`z3_constraints`)."""

from kai_verifier.adapters.z3_constraints.z3_adapter import Z3ConstraintAdapter

ADAPTER_CLASS = Z3ConstraintAdapter
REGISTRATION_ORDER = 10

__all__ = ["Z3ConstraintAdapter", "ADAPTER_CLASS", "REGISTRATION_ORDER"]
