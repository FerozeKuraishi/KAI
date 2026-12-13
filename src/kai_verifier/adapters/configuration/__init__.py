"""Strict JSON and YAML 1.2 concrete configuration validator adapter (`configuration`, M2-02)."""

from kai_verifier.adapters.configuration.configuration_adapter import ConfigurationAdapter

ADAPTER_CLASS = ConfigurationAdapter
REGISTRATION_ORDER = 40

__all__ = ["ConfigurationAdapter", "ADAPTER_CLASS", "REGISTRATION_ORDER"]
