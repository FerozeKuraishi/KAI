"""Bounded worker admission controller with queue saturation and Retry-After handling (M1-02)."""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

from kai_verifier.config import DEFAULT_CONFIG


class AdmissionSaturatedError(RuntimeError):
    """Raised before starting an engine when active + waiting capacity is exhausted (HTTP 503)."""

    def __init__(self, message: str, retry_after_seconds: int = DEFAULT_CONFIG.retry_after_seconds) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True)
class AdmissionLease:
    queue_wait_ms: int
    active_at_acquire: int


class BoundedAdmissionController:
    def __init__(
        self,
        max_active: int = DEFAULT_CONFIG.max_active_workers,
        max_waiting: int = DEFAULT_CONFIG.max_waiting_requests,
        wait_timeout_ms: int = DEFAULT_CONFIG.admission_wait_timeout_ms,
        retry_after_seconds: int = DEFAULT_CONFIG.retry_after_seconds,
    ) -> None:
        if max_active < 1:
            raise ValueError("max_active must be >= 1")
        if max_waiting < 0:
            raise ValueError("max_waiting must be >= 0")
        self._max_active = max_active
        self._max_waiting = max_waiting
        self._wait_timeout_sec = max(0.001, wait_timeout_ms / 1000.0)
        self._retry_after_seconds = retry_after_seconds

        self._cond = threading.Condition()
        self._active = 0
        self._waiting = 0

    @property
    def active_count(self) -> int:
        with self._cond:
            return self._active

    @property
    def waiting_count(self) -> int:
        with self._cond:
            return self._waiting

    @contextmanager
    def acquire_slot(self) -> Iterator[AdmissionLease]:
        t0 = time.monotonic()
        deadline = t0 + self._wait_timeout_sec
        with self._cond:
            if self._active >= self._max_active:
                if self._waiting >= self._max_waiting:
                    raise AdmissionSaturatedError(
                        f"Verification worker queue saturated (active={self._active}, waiting={self._waiting})",
                        retry_after_seconds=self._retry_after_seconds,
                    )
                self._waiting += 1
                try:
                    while self._active >= self._max_active:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise AdmissionSaturatedError(
                                f"Timed out waiting for available verification worker slot after {int(self._wait_timeout_sec * 1000)}ms",
                                retry_after_seconds=self._retry_after_seconds,
                            )
                        self._cond.wait(timeout=remaining)
                finally:
                    self._waiting -= 1

            self._active += 1
            active_now = self._active
            wait_ms = int(round((time.monotonic() - t0) * 1000))

        try:
            yield AdmissionLease(queue_wait_ms=wait_ms, active_at_acquire=active_now)
        finally:
            with self._cond:
                self._active -= 1
                self._cond.notify()
