"""Auditability checks for scripts/ollama_dispatch.py with a mocked Ollama reply."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ollama_dispatch", ROOT / "scripts" / "ollama_dispatch.py")
dispatch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dispatch)

DIGESTS = {"qwen2.5-coder:14b": "9ec8897f747e246e970bc5cfdda85d22f1123dc2e3d34978a010a75968716849"}


def mock_reply(content):
    def _call(host, job, prompt, timeout):
        return {"model": job["model"], "message": {"content": content}, "done": True, "done_reason": "stop",
                "prompt_eval_count": 100, "eval_count": 20, "total_duration": 1_000_000_000}
    return _call


def job(extract=None, packet_id="p1"):
    j = {"id": packet_id, "model": "qwen2.5-coder:14b", "task": "Draft it.", "num_ctx": 4096, "num_predict": 512}
    if extract:
        j["extract"] = extract
    return j


def read_attempt(out_dir, packet_id="p1", n=1):
    d = out_dir / packet_id / f"attempt-{n:03d}"
    return d, json.loads((d / "record.json").read_text(encoding="utf-8"))


def test_markdown_extraction_keeps_raw_reply_draft_and_record_apart(tmp_path, monkeypatch):
    reply = "Here is the section.\n```markdown\n# Title\n\nBody text.\n```\n"
    monkeypatch.setattr(dispatch, "call_ollama", mock_reply(reply))
    rec = dispatch.run_job(job("markdown"), "http://x", tmp_path, 5, DIGESTS)
    d, saved = read_attempt(tmp_path)
    assert rec["state"] == saved["state"] == "PROPOSED"
    assert (d / "reply.txt").read_text(encoding="utf-8") == reply
    assert (d / "draft.md").read_text(encoding="utf-8") == "# Title\n\nBody text.\n"
    assert saved["draft"] == "draft.md"


def test_json_extraction_draft_and_metadata_parse_separately(tmp_path, monkeypatch):
    reply = 'Result:\n```json\n{"cases": [1, 2]}\n```\n'
    monkeypatch.setattr(dispatch, "call_ollama", mock_reply(reply))
    dispatch.run_job(job("json"), "http://x", tmp_path, 5, DIGESTS)
    d, saved = read_attempt(tmp_path)
    assert json.loads((d / "draft.json").read_text(encoding="utf-8")) == {"cases": [1, 2]}
    assert saved["state"] == "PROPOSED" and saved["id"] == "p1"
    assert "```json" in (d / "reply.txt").read_text(encoding="utf-8")
    assert json.loads((d / "packet.json").read_text(encoding="utf-8"))["extract"] == "json"


def test_record_identifies_model_options_and_prompt(tmp_path, monkeypatch):
    monkeypatch.setattr(dispatch, "call_ollama", mock_reply("ok"))
    dispatch.run_job(job(), "http://x", tmp_path, 5, DIGESTS)
    d, saved = read_attempt(tmp_path)
    assert saved["model"] == saved["reply_model"] == "qwen2.5-coder:14b"
    assert saved["model_digest"] == DIGESTS["qwen2.5-coder:14b"]
    assert saved["options"] == {"num_ctx": 4096, "num_predict": 512, "temperature": 0}
    prompt = (d / "prompt.txt").read_text(encoding="utf-8")
    assert saved["prompt_sha256"] == dispatch.sha256_bytes(prompt.encode("utf-8"))
    assert saved["system_prompt_sha256"] == dispatch.sha256_bytes(dispatch.SYSTEM.encode("utf-8"))


def test_unparseable_json_draft_is_blocked(tmp_path, monkeypatch):
    monkeypatch.setattr(dispatch, "call_ollama", mock_reply("```json\n{not json}\n```"))
    rec = dispatch.run_job(job("json"), "http://x", tmp_path, 5, DIGESTS)
    assert rec["state"] == "BLOCKED" and "does not parse" in rec["reason"]


def test_retry_preserves_first_attempt(tmp_path, monkeypatch):
    monkeypatch.setattr(dispatch, "call_ollama", mock_reply("first"))
    dispatch.run_job(job(), "http://x", tmp_path, 5, DIGESTS)
    monkeypatch.setattr(dispatch, "call_ollama", mock_reply("second"))
    rec2 = dispatch.run_job(job(), "http://x", tmp_path, 5, DIGESTS)
    first, _ = read_attempt(tmp_path, n=1)
    second, _ = read_attempt(tmp_path, n=2)
    assert (first / "reply.txt").read_text(encoding="utf-8") == "first"
    assert (second / "reply.txt").read_text(encoding="utf-8") == "second"
    assert rec2["attempt_dir"] == "p1/attempt-002"


def test_unknown_only_id_fails_before_any_work(tmp_path, monkeypatch):
    jobs_file = tmp_path / "packets.json"
    jobs_file.write_text(json.dumps([job()]), encoding="utf-8")
    monkeypatch.setattr(dispatch, "call_ollama", lambda *a, **k: pytest.fail("no packet should be dispatched"))
    out = tmp_path / "out"
    code = dispatch.main(["--jobs", str(jobs_file), "--run-id", "t", "--out-dir", str(out), "--only", "p1", "typo"])
    assert code == 2
    assert not out.exists()


@pytest.mark.parametrize("bad", ["", "../x", "a/b", "CON", "nul.txt", "x.", "a" * 65, "spa ce"])
def test_packet_ids_must_be_safe_directory_names(bad):
    with pytest.raises(ValueError):
        dispatch.validate_packet_id(bad)
