"""Tests for the Workbench fix-and-resubmit loop (tools/workbench/repair.py)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tools.workbench import repair
from tools.workbench import server as wb_server

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO = REPO_ROOT / "evidence" / "demo" / "verifier-14e4b838"


def _demo(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    req = json.loads((DEMO / f"{name}.request.json").read_text(encoding="utf-8"))
    rep = json.loads((DEMO / f"{name}.report.json").read_text(encoding="utf-8"))
    return req, rep


@pytest.fixture(autouse=True)
def _no_model(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("KAI_REPAIR_MODEL", "KAI_MODEL_PROVIDER", "KAI_MODEL_HOST", "KAI_MODEL_API_KEY"):
        monkeypatch.delenv(var, raising=False)


def test_build_job_from_violated_java_report() -> None:
    req, rep = _demo("dev_oj_02_auth_bad")
    job = repair.build_repair_job(req, rep)
    assert job["extract"] == "java"
    labels = [s["label"] for s in job["context_snippets"]]
    assert labels[0].startswith("ARTIFACT Authorization.java")
    assert any(lbl.startswith("SPECIFICATION Authorization.jml") and "do not change" in lbl for lbl in labels)
    failures = json.loads(job["context_snippets"][-1]["text"])
    assert failures[0]["counterexamples"][0]["input"] == {"limit": 1, "reserved": 1, "amount": 1}
    assert "Authorization.approve" in job["task"]
    assert "Do not modify, weaken or restate the specification" in job["task"]
    assert any("independently replayed" in f for f in job["facts"])
    assert "model" not in job


def test_sql_report_uses_sql_fence() -> None:
    req, rep = _demo("dev_sql_02_or_public_bypass")
    assert repair.build_repair_job(req, rep)["extract"] == "sql"


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda q, r: r.update(overall_status="PROVEN"), "nothing to repair"),
        (lambda q, r: q["artifact"].update(kind="terraform"), "terraform plan"),
        (lambda q, r: r["results"][0].update(counterexamples=[]), "no obligation with a counterexample"),
        (lambda q, r: q["artifact"].update(files=[]), r"files\[0\]"),
    ],
)
def test_refuses_what_it_cannot_repair(mutate: Any, message: str) -> None:
    req, rep = _demo("dev_oj_02_auth_bad")
    mutate(req, rep)
    with pytest.raises(repair.RepairError, match=message):
        repair.build_repair_job(req, rep)


def test_without_model_returns_copyable_prompt(tmp_path: Path) -> None:
    req, rep = _demo("dev_oj_02_auth_bad")
    result = repair.run_repair(req, rep, repo_root=REPO_ROOT, data_dir=tmp_path)
    assert result["state"] == "PREPARED"
    assert result["draft"] is None
    assert result["prompt"].startswith("SYSTEM:\n")
    assert "return amount <= limit;" in result["prompt"]
    assert '"reserved": 1' in result["prompt"]
    assert list((tmp_path / "repair_runs").glob("repair_java_*/attempt-001/record.json"))


def test_with_model_returns_proposed_draft(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    req, rep = _demo("dev_oj_02_auth_bad")
    monkeypatch.setenv("KAI_REPAIR_MODEL", "claude-test-model")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    dispatch = repair._dispatch_module(str(REPO_ROOT.resolve()))
    fixed = "public class Authorization {\n    public static boolean approve(int limit, int reserved, int amount) {\n        return amount <= limit - reserved;\n    }\n}"
    seen: dict[str, str] = {}

    def fake_anthropic(host: str, job: dict[str, Any], prompt: str, timeout: int) -> dict[str, Any]:
        seen["prompt"] = prompt
        return {
            "model": job["model"],
            "message": {"content": f"```java\n{fixed}\n```"},
            "done": True,
            "done_reason": "end_turn",
            "prompt_eval_count": 900,
            "eval_count": 60,
        }

    monkeypatch.setattr(dispatch, "call_anthropic", fake_anthropic)
    result = repair.run_repair(req, rep, repo_root=REPO_ROOT, data_dir=tmp_path)
    assert result["state"] == "PROPOSED"
    assert result["provider"] == "anthropic"
    assert result["draft"] == fixed + "\n"
    assert result["prompt"] is None
    assert "amount <= limit - reserved" in seen["prompt"]  # the spec travels with the prompt


def test_unfenced_model_reply_is_blocked_and_falls_back_to_prompt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    req, rep = _demo("dev_oj_02_auth_bad")
    monkeypatch.setenv("KAI_REPAIR_MODEL", "claude-test-model")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    dispatch = repair._dispatch_module(str(REPO_ROOT.resolve()))
    monkeypatch.setattr(
        dispatch,
        "call_anthropic",
        lambda *a, **k: {"model": "m", "message": {"content": "Sure! Just subtract reserved."}, "done": True, "prompt_eval_count": 1, "eval_count": 5},
    )
    result = repair.run_repair(req, rep, repo_root=REPO_ROOT, data_dir=tmp_path)
    assert result["state"] == "BLOCKED"
    assert result["draft"] is None
    assert result["prompt"]


def test_repair_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KAI_WORKBENCH_DATA_DIR", str(tmp_path))
    client = TestClient(wb_server.app)
    assert client.get("/api/repair/config").json() == {"model": None, "provider": "none", "mode": "prepare_only"}

    req, rep = _demo("dev_oj_02_auth_bad")
    ok = client.post("/api/repair", json={"request": req, "report": rep})
    assert ok.status_code == 200 and ok.json()["state"] == "PREPARED"

    proven = dict(rep, overall_status="PROVEN")
    refused = client.post("/api/repair", json={"request": req, "report": proven})
    assert refused.status_code == 422
    assert refused.json()["error"] == "not_repairable"
