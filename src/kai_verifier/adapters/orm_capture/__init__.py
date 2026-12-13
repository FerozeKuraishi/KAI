"""ORM emitted query capture and parameter-binding provenance adapter (`orm_capture`, M2-05)."""

from kai_verifier.adapters.orm_capture.orm_capture_adapter import ORMCaptureAdapter

ADAPTER_CLASS = ORMCaptureAdapter
REGISTRATION_ORDER = 70

__all__ = ["ORMCaptureAdapter", "ADAPTER_CLASS", "REGISTRATION_ORDER"]
