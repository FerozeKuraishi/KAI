"""OpenJML Java source ESC adapter (`openjml`)."""

from kai_verifier.adapters.openjml.openjml_adapter import OpenJMLAdapter

ADAPTER_CLASS = OpenJMLAdapter
REGISTRATION_ORDER = 20

__all__ = ["OpenJMLAdapter", "ADAPTER_CLASS", "REGISTRATION_ORDER"]
