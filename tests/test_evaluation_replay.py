"""The corpus replay verifies frozen inputs before any verifier runs and never rewrites them."""
import json
import shutil
from pathlib import Path

import pytest

import evaluation.run_evaluation as run_evaluation
from evaluation.run_evaluation import CorpusIntegrityError, load_frozen_corpus

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def corpus_copy(tmp_path):
    shutil.copytree(ROOT / "evaluation", tmp_path / "evaluation",
                    ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


def test_clean_corpus_loads_every_case():
    manifest, sha, requests = load_frozen_corpus(ROOT)
    assert len(requests) == manifest["total_cases"] == 46
    assert sha == (ROOT / "evaluation/corpus_manifest.sha256").read_text().split()[0]


def test_edited_fixture_stops_the_replay(corpus_copy):
    case = corpus_copy / "evaluation/cases/dev_sql_01_tenant_ok.json"
    case.write_bytes(case.read_bytes().replace(b"tenant_id = :t", b"tenant_id = :t OR 1 = 1"))
    with pytest.raises(CorpusIntegrityError, match="dev_sql_01_tenant_ok"):
        load_frozen_corpus(corpus_copy)


def test_edited_manifest_stops_the_replay(corpus_copy):
    manifest = corpus_copy / "evaluation/corpus_manifest.json"
    manifest.write_bytes(manifest.read_bytes() + b"\n")
    with pytest.raises(CorpusIntegrityError, match="corpus_manifest.sha256"):
        load_frozen_corpus(corpus_copy)


def test_request_path_outside_cases_is_rejected(corpus_copy):
    manifest_path = corpus_copy / "evaluation/corpus_manifest.json"
    doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    doc["cases"][0]["request_path"] = "evaluation/corpus_manifest.json"
    manifest_path.write_text(json.dumps(doc), encoding="utf-8")
    import hashlib
    (corpus_copy / "evaluation/corpus_manifest.sha256").write_text(
        "sha256:" + hashlib.sha256(manifest_path.read_bytes()).hexdigest() + "  corpus_manifest.json\n")
    with pytest.raises(CorpusIntegrityError, match="outside evaluation/cases"):
        load_frozen_corpus(corpus_copy)


def test_main_fails_before_creating_a_verifier(corpus_copy, monkeypatch, tmp_path):
    case = corpus_copy / "evaluation/cases/dev_oj_01_auth_ok.json"
    case.write_bytes(case.read_bytes() + b" ")
    monkeypatch.setattr(run_evaluation, "REPO_ROOT", corpus_copy)
    monkeypatch.setattr(run_evaluation, "create_app", lambda *a, **k: pytest.fail("verifier created"))
    out = tmp_path / "run"
    assert run_evaluation.main(["--run-id", "t1", "--out-dir", str(out)]) == 3
    assert not out.exists()


def test_main_refuses_an_existing_run_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(run_evaluation, "create_app", lambda *a, **k: pytest.fail("verifier created"))
    assert run_evaluation.main(["--run-id", "t2", "--out-dir", str(tmp_path)]) == 2
