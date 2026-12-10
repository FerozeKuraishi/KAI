"""Evidence and diagnostic secret redaction utilities (M1-02)."""
from __future__ import annotations

import re

_REDACTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[^\s\"']+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._\-]{12,}"), r"\1[REDACTED]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"), "[REDACTED_API_KEY]"),
    (
        re.compile(r"(?i)\b(password|passwd|secret|token|api_key|apikey|access_token|client_secret)\s*([=:])\s*([^\s\"',;]+)"),
        r"\1\2[REDACTED]",
    ),
]


def redact_text(text: str, max_chars: int | None = None) -> str:
    if not text:
        return ""
    out = text
    for pat, repl in _REDACTION_PATTERNS:
        out = pat.sub(repl, out)
    if max_chars is not None and len(out) > max_chars:
        out = out[:max_chars] + "\n...[truncated]"
    return out
