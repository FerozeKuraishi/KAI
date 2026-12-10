"""Service-wide safety, payload, path, and worker admission limits (M1-01 / M1-02)."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ServiceConfig:
    contract_version: str = "1.0"
    max_request_bytes: int = 2 * 1024 * 1024
    max_expanded_bundle_bytes: int = 4 * 1024 * 1024
    max_single_file_bytes: int = 1 * 1024 * 1024
    max_file_count: int = 64
    max_path_depth: int = 8
    max_json_nesting_depth: int = 32
    max_active_workers: int = int(os.environ.get("KAI_MAX_ACTIVE_WORKERS", "2"))
    max_waiting_requests: int = int(os.environ.get("KAI_MAX_WAITING_REQUESTS", "4"))
    admission_wait_timeout_ms: int = int(os.environ.get("KAI_ADMISSION_WAIT_MS", "2000"))
    retry_after_seconds: int = 5
    max_log_excerpt_chars: int = 16_384


DEFAULT_CONFIG = ServiceConfig()
