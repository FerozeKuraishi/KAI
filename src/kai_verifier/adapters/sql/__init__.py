"""Restricted SQL SELECT predicate tenant-isolation adapter (`sql`, M2-01)."""

from kai_verifier.adapters.sql.sql_adapter import SQLAdapter

ADAPTER_CLASS = SQLAdapter
REGISTRATION_ORDER = 30

__all__ = ["SQLAdapter", "ADAPTER_CLASS", "REGISTRATION_ORDER"]
