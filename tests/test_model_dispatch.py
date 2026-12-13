"""Tests for the optional, provider-agnostic model dispatcher (`scripts/model_dispatch.py`)."""
from __future__ import annotations

import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("model_dispatch", ROOT / "scripts" / "model_dispatch.py")
assert _spec is not None and _spec.loader is not None
md = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(md)


class _FakeHTTPResponse(io.BytesIO):
    def __init__(self, payload: dict):
        super().__init__(json.dumps(payload).encode("utf-8"))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def test_optional_prepare_only_runs_without_any_model(tmp_path):
    jobs_file = tmp_path / "packets.json"
    jobs_file.write_text(
        json.dumps([{"id": "prep-1", "task": "Draft adapter.", "facts": ["Pinned Z3 4.13.4"]}]),
        encoding="utf-8",
    )
    out = tmp_path / "out"
    rc = md.main(["--jobs", str(jobs_file), "--run-id", "r1", "--out-dir", str(out), "--prepare-only"])
    assert rc == 0
    rec = json.loads((out / "prep-1" / "attempt-001" / "record.json").read_text(encoding="utf-8"))
    assert rec["state"] == "PREPARED"
    assert rec["provider"] == "none"
    assert "Pinned Z3 4.13.4" in (out / "prep-1" / "attempt-001" / "prompt.txt").read_text(encoding="utf-8")


def test_auto_provider_resolution_covers_local_and_cloud_models():
    assert md.resolve_provider({"model": "qwen2.5-coder:14b"}) == "ollama"
    assert md.resolve_provider({"model": "qwen2.5-coder-14b", "host": "http://127.0.0.1:8000/v1"}) == "openai"
    assert md.resolve_provider({"model": "gpt-4.1-mini"}) == "openai"
    assert md.resolve_provider({"model": "claude-sonnet-4-5"}) == "anthropic"
    assert md.resolve_provider({"model": "gemini-2.5-pro"}) == "gemini"
    assert md.resolve_provider({"model": "none"}) == "none"
    assert md.resolve_provider({"command": ["cat"]}) == "command"


def test_local_openai_compatible_server_without_api_key(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("KAI_MODEL_API_KEY", raising=False)
    captured = {}

    def fake_urlopen(req, timeout=0):
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _FakeHTTPResponse(
            {
                "model": "local-vllm-qwen",
                "choices": [{"message": {"content": "```python\nx = 1\n```"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 42, "completion_tokens": 8},
            }
        )

    monkeypatch.setattr(md.urllib.request, "urlopen", fake_urlopen)
    job = {
        "id": "vllm-1",
        "provider": "openai",
        "host": "http://127.0.0.1:1234/v1",
        "model": "local-vllm-qwen",
        "task": "Return python.",
        "extract": "python",
    }
    rec = md.run_job(job, None, tmp_path, 10)
    assert rec["state"] == "PROPOSED"
    assert rec["provider"] == "openai"
    assert captured["url"] == "http://127.0.0.1:1234/v1/chat/completions"
    assert "Authorization" not in captured["headers"]
    assert (tmp_path / "vllm-1" / "attempt-001" / "draft.py").read_text(encoding="utf-8") == "x = 1\n"


def test_anthropic_and_gemini_providers_and_budget_blocking(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-ant-key")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gem-key")

    def fake_urlopen(req, timeout=0):
        if "anthropic" in req.full_url:
            return _FakeHTTPResponse(
                {
                    "model": "claude-sonnet-4-5",
                    "content": [{"type": "text", "text": '```json\n{"ok": true}\n```'}],
                    "stop_reason": "end_turn",
                    "usage": {"input_tokens": 30, "output_tokens": 10},
                }
            )
        return _FakeHTTPResponse(
            {
                "modelVersion": "gemini-2.5-pro",
                "candidates": [{"content": {"parts": [{"text": "truncated..."}]}, "finishReason": "MAX_TOKENS"}],
                "usageMetadata": {"promptTokenCount": 30, "candidatesTokenCount": 512},
            }
        )

    monkeypatch.setattr(md.urllib.request, "urlopen", fake_urlopen)

    ant_rec = md.run_job(
        {"id": "ant-1", "model": "claude-sonnet-4-5", "task": "JSON", "extract": "json", "num_predict": 512},
        None,
        tmp_path,
        10,
    )
    assert ant_rec["state"] == "PROPOSED"
    assert ant_rec["provider"] == "anthropic"

    gem_rec = md.run_job(
        {"id": "gem-1", "model": "gemini-2.5-pro", "task": "Draft", "num_predict": 512},
        None,
        tmp_path,
        10,
    )
    assert gem_rec["state"] == "BLOCKED"
    assert "output budget reached" in gem_rec["reason"]


def test_command_provider_executes_local_cli_runner(tmp_path):
    job = {
        "id": "cmd-1",
        "provider": "command",
        "model": "local-cli",
        "command": [sys.executable, "-c", "import sys; _ = sys.stdin.read(); print('```json\\n{\"cli\": 1}\\n```')"],
        "task": "Emit json.",
        "extract": "json",
    }
    rec = md.run_job(job, None, tmp_path, 10)
    assert rec["state"] == "PROPOSED"
    assert json.loads((tmp_path / "cmd-1" / "attempt-001" / "draft.json").read_text(encoding="utf-8")) == {"cli": 1}
