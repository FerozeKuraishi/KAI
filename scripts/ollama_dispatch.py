#!/usr/bin/env python3
"""Backwards-compatible wrapper around `scripts/model_dispatch.py`.

Supports any model provider (`--provider auto|none|ollama|openai|anthropic|gemini|command`
or `--prepare-only` with no model at all), defaulting to `auto` (Ollama for local model
tags, OpenAI-compatible for `/v1` local/cloud servers, Anthropic for `claude-*`, Gemini
for `gemini-*`) and saving under `evidence/ollama/<run-id>/` when `--out-dir` is omitted.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("model_dispatch", _SCRIPT_DIR / "model_dispatch.py")
assert _spec is not None and _spec.loader is not None
_md = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_md)

ROOT = _md.ROOT
HEADROOM_TOKENS = _md.HEADROOM_TOKENS
CHARS_PER_TOKEN_ESTIMATE = _md.CHARS_PER_TOKEN_ESTIMATE
EXTENSIONS = _md.EXTENSIONS
PACKET_ID_RE = _md.PACKET_ID_RE
WINDOWS_RESERVED = _md.WINDOWS_RESERVED
MAX_ATTEMPTS = _md.MAX_ATTEMPTS
SYSTEM = _md.SYSTEM

sha256_bytes = _md.sha256_bytes
validate_packet_id = _md.validate_packet_id
reserve_attempt_dir = _md.reserve_attempt_dir
generation_options = _md.generation_options
build_prompt = _md.build_prompt
fetch_model_digests = _md.fetch_model_digests
call_ollama = _md.call_ollama
call_openai_compat = _md.call_openai_compat
call_anthropic = _md.call_anthropic
call_gemini = _md.call_gemini
call_command = _md.call_command
extract_fence = _md.extract_fence
load_jobs = _md.load_jobs
select_jobs = _md.select_jobs


def run_job(
    job: dict,
    host: str | None,
    out_dir: Path,
    timeout: int,
    model_digests: dict[str, str] | None = None,
    *,
    provider: str = "auto",
    prepare_only: bool = False,
) -> dict:
    # Pass this module's `call_ollama` reference so existing tests monkeypatching
    # `ollama_dispatch.call_ollama` intercept Ollama calls seamlessly.
    return _md.run_job(
        job,
        host,
        out_dir,
        timeout,
        model_digests,
        provider=provider,
        prepare_only=prepare_only,
        ollama_caller=call_ollama,
    )


def main(argv: list[str] | None = None) -> int:
    _md.call_ollama = call_ollama
    return _md.main(argv, default_provider="auto", default_out_subdir="ollama")


if __name__ == "__main__":
    sys.exit(main())
