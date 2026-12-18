"""Fix-and-resubmit loop for the Workbench: turn a KAI counterexample into a repair draft.

The draft comes from an optional model through `scripts/model_dispatch.py` (any provider, or
none). It is only ever PROPOSED: the Workbench re-submits it to KAI, and only KAI's verdict
counts. The specification is never sent back for editing and never replaced by a draft.

Model selection is server-side only (environment), so the browser cannot pick an endpoint
or see a key:
  KAI_REPAIR_MODEL        model name, e.g. claude-sonnet-5-5, gemini-..., an Ollama tag. Unset:
                          prepare the prompt only (no model call) so it can be pasted anywhere.
  KAI_MODEL_PROVIDER      optional provider override (ollama | openai | anthropic | gemini).
  KAI_MODEL_HOST          optional base URL (local servers).
  KAI_MODEL_API_KEY / ANTHROPIC_API_KEY / GEMINI_API_KEY / OPENAI_API_KEY   cloud keys.
  KAI_REPAIR_TIMEOUT_SEC  model call timeout (default 300).
"""
from __future__ import annotations

import importlib.util
import json
import os
import uuid
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

REPAIRABLE_STATUSES = frozenset({"VIOLATED", "POTENTIAL_VIOLATION"})
# artifact.kind -> fenced-block language the model must answer in.
FENCE_BY_KIND = {
    "java": "java",
    "sql": "sql",
    "rego": "rego",
    "z3_expression": "json",
    "configuration": None,  # yaml or json, decided by the file extension
}
NOT_REPAIRABLE_KINDS = {
    "terraform": "A Terraform plan is generated output: fix the .tf source, run terraform plan again, and verify the new plan.",
    "orm_capture": "An ORM capture is observed output: fix the repository code that binds the parameters, capture it again, and verify the new capture.",
}
MAX_TRACE_LINES = 60
MAX_COUNTEREXAMPLES = 3


class RepairError(ValueError):
    """The request or report cannot be turned into a repair packet."""


@lru_cache(maxsize=1)
def _dispatch_module(repo_root: str) -> ModuleType:
    path = Path(repo_root) / "scripts" / "model_dispatch.py"
    if not path.is_file():
        raise RepairError(f"model dispatcher not found at {path}")
    spec = importlib.util.spec_from_file_location("kai_model_dispatch", path)
    if spec is None or spec.loader is None:
        raise RepairError(f"cannot load model dispatcher from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def repair_config() -> dict[str, Any]:
    model = os.environ.get("KAI_REPAIR_MODEL", "").strip()
    return {
        "model": model or None,
        "provider": os.environ.get("KAI_MODEL_PROVIDER", "").strip() or ("auto" if model else "none"),
        "mode": "model" if model else "prepare_only",
    }


def _fence_for(kind: str, path: str) -> str:
    if kind in NOT_REPAIRABLE_KINDS:
        raise RepairError(NOT_REPAIRABLE_KINDS[kind])
    if kind not in FENCE_BY_KIND:
        raise RepairError(f"artifact kind {kind!r} is not supported by the repair loop")
    fence = FENCE_BY_KIND[kind]
    if fence is None:
        fence = "json" if path.lower().endswith(".json") else "yaml"
    return fence


def _failing_results(report: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        r
        for r in (report.get("results") or [])
        if isinstance(r, dict) and r.get("status") in REPAIRABLE_STATUSES and r.get("counterexamples")
    ]


def _compact_failures(failing: list[dict[str, Any]]) -> str:
    out = []
    for r in failing:
        cexs = []
        for cx in r.get("counterexamples", [])[:MAX_COUNTEREXAMPLES]:
            if not isinstance(cx, dict):
                continue
            trace = cx.get("trace") or []
            cexs.append(
                {
                    "input": cx.get("input"),
                    "expected": cx.get("expected"),
                    "actual": cx.get("actual"),
                    "source_location": cx.get("source_location"),
                    "trace": trace[:MAX_TRACE_LINES] + (["... (trace truncated)"] if len(trace) > MAX_TRACE_LINES else []),
                }
            )
        out.append(
            {
                "obligation_id": r.get("id"),
                "status": r.get("status"),
                "reason": r.get("reason"),
                "witness_validated": r.get("witness_validated"),
                "locator": r.get("locator"),
                "counterexamples": cexs,
            }
        )
    return json.dumps(out, indent=2, ensure_ascii=False)


def build_repair_job(request: Any, report: Any, *, model: str | None = None) -> dict[str, Any]:
    if not isinstance(request, dict) or not isinstance(report, dict):
        raise RepairError("request and report must both be JSON objects")
    artifact = request.get("artifact") if isinstance(request.get("artifact"), dict) else {}
    files = artifact.get("files") if isinstance(artifact.get("files"), list) else []
    if not files or not isinstance(files[0], dict) or not isinstance(files[0].get("content"), str):
        raise RepairError("request.artifact.files[0] with text content is required")
    kind = str(artifact.get("kind") or "")
    art_path = str(files[0].get("path") or "artifact")
    fence = _fence_for(kind, art_path)

    overall = report.get("overall_status")
    if overall not in REPAIRABLE_STATUSES:
        raise RepairError(f"nothing to repair: overall_status is {overall!r}; the loop starts from a VIOLATED or POTENTIAL_VIOLATION report")
    failing = _failing_results(report)
    if not failing:
        raise RepairError("the report has no obligation with a counterexample to repair against")

    spec = request.get("specification") if isinstance(request.get("specification"), dict) else {}
    snippets = [{"label": f"ARTIFACT {art_path} (kind={kind}) - the file to repair", "text": files[0]["content"]}]
    for sf in spec.get("files") or []:
        if isinstance(sf, dict) and isinstance(sf.get("content"), str):
            snippets.append(
                {"label": f"SPECIFICATION {sf.get('path')} (format={spec.get('format')}) - read-only, do not change", "text": sf["content"]}
            )
    snippets.append({"label": "KAI FAILING OBLIGATIONS AND COUNTEREXAMPLES", "text": _compact_failures(failing)})

    entrypoint = artifact.get("entrypoint") or (request.get("scope") or {}).get("entrypoint") or ""
    replayed = all(r.get("witness_validated") is True for r in failing)
    facts = [
        f"KAI reported overall_status={overall} for {art_path} against an independently supplied specification.",
        (
            "Every counterexample above was independently replayed by KAI and is a real failing input."
            if replayed
            else "At least one counterexample above was NOT independently replayed; treat it as a likely, not certain, failure."
        ),
        f"The entrypoint is {entrypoint!r}." if entrypoint else "No entrypoint was given.",
    ]
    task = (
        f"Rewrite {art_path} so that it satisfies every obligation in the specification, including for each "
        "counterexample input above. Keep the same file name, the same class, function or rule names, and the "
        f"same entrypoint{f' {entrypoint}' if entrypoint else ''}. Keep any behaviour the specification does not "
        "constrain. Do not modify, weaken or restate the specification, and do not add assumptions to make the "
        f"failure disappear. Return the complete corrected file in exactly one ```{fence} fenced block and nothing "
        "else. Your draft will be re-verified by KAI; it is not accepted until KAI reports PROVEN."
    )
    job: dict[str, Any] = {
        "id": f"repair_{kind}_{uuid.uuid4().hex[:10]}",
        "context_snippets": snippets,
        "facts": facts,
        "task": task,
        "extract": fence,
        "temperature": 0,
        "max_tokens": 8192,
    }
    if model:
        job["model"] = model
    return job


def run_repair(request: Any, report: Any, *, repo_root: Path, data_dir: Path) -> dict[str, Any]:
    cfg = repair_config()
    job = build_repair_job(request, report, model=cfg["model"])
    dispatch = _dispatch_module(str(repo_root.resolve()))
    out_dir = data_dir / "repair_runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    timeout = int(os.environ.get("KAI_REPAIR_TIMEOUT_SEC", "300") or 300)

    record = dispatch.run_job(
        job,
        None,
        out_dir,
        timeout,
        provider=cfg["provider"] if cfg["model"] else "none",
        prepare_only=not cfg["model"],
    )
    attempt_dir = out_dir / job["id"] / Path(record["attempt_dir"]).name
    result: dict[str, Any] = {
        "state": record.get("state"),
        "reason": record.get("reason"),
        "provider": record.get("provider"),
        "model": record.get("reply_model") or record.get("model"),
        "packet_id": job["id"],
        "artifact_path": str(request["artifact"]["files"][0].get("path") or "artifact"),
        "language": job["extract"],
        "draft": None,
        "prompt": None,
    }
    draft_name = record.get("draft")
    if record.get("state") == "PROPOSED" and draft_name:
        result["draft"] = (attempt_dir / draft_name).read_text(encoding="utf-8")
    prompt_path = attempt_dir / "prompt.txt"
    if record.get("state") != "PROPOSED" and prompt_path.is_file():
        # No model (or a blocked reply): hand back the exact prompt so it can be run anywhere.
        result["prompt"] = f"SYSTEM:\n{dispatch.SYSTEM}\n\n{prompt_path.read_text(encoding='utf-8')}"
    return result
