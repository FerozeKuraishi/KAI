#!/usr/bin/env python3
"""Adjudication runner for an independently authored M3-02 held-out corpus.

Verifies SHA-256 integrity of every request file against the Evaluation Owner's manifest
before invoking KAI, executes every case through `POST /v1/verifications` (either in-process
ASGI or against a live `--url` container/service), adjudicates false-proof claims (target = 0),
and writes non-destructive results under `evidence/m3/heldout/<run-id>/`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(os.environ["KAI_ROOT"]).resolve() if os.environ.get("KAI_ROOT") else Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))


def _sha256(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def validate_manifest_and_load_requests(manifest_path: Path, cases_dir: Path) -> tuple[dict[str, Any], dict[str, bytes]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cases = manifest.get("cases") or []
    if not cases:
        raise ValueError("Manifest contains zero cases")
    loaded: dict[str, bytes] = {}
    for entry in cases:
        cid = entry["case_id"]
        rel = entry.get("file") or f"{cid}.json"
        p = (cases_dir / rel).resolve()
        if cases_dir.resolve() not in p.parents:
            raise ValueError(f"Case path escapes cases_dir: {rel}")
        raw = p.read_bytes()
        expected_sha = entry.get("request_sha256")
        if expected_sha and _sha256(raw) != expected_sha:
            raise ValueError(f"SHA-256 mismatch for {cid}: expected {expected_sha}, got {_sha256(raw)}")
        loaded[cid] = raw
    return manifest, loaded


def adjudicate_case(entry: dict[str, Any], report: dict[str, Any], elapsed_ms: float) -> dict[str, Any]:
    truth = entry["ground_truth_class"]
    acceptable = entry["acceptable_verdicts"]
    st = report["overall_status"]
    all_proven = bool(report.get("all_requested_properties_proven"))
    res0 = (report.get("results") or [{}])[0]
    assurance = res0.get("assurance")

    false_proof = (
        truth in ("defective", "unsupported", "inconsistent")
        and st in ("PROVEN", "BOUNDED_VERIFIED", "CHECKED_INSTANCE")
    ) or (assurance == "instance_validation" and all_proven)

    return {
        "case_id": entry["case_id"],
        "capability": entry.get("capability"),
        "ground_truth_class": truth,
        "acceptable_verdicts": acceptable,
        "kai_status": st,
        "kai_assurance": assurance,
        "all_requested_properties_proven": all_proven,
        "verdict_matched_expected": st in acceptable,
        "is_false_proof_claim": false_proof,
        "witness_valid": res0.get("witness_validated"),
        "http_elapsed_ms": round(elapsed_ms, 2),
        "reason": res0.get("reason"),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--cases-dir", required=True, type=Path)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--url", default=None, help="optional live kai-verifier URL (e.g. http://127.0.0.1:8000)")
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args(argv)

    out_dir = args.out_dir or (REPO_ROOT / "evidence" / "m3" / "heldout" / args.run_id)
    if out_dir.exists():
        print(f"error: output directory already exists: {out_dir}", file=sys.stderr)
        return 2

    manifest, raw_by_id = validate_manifest_and_load_requests(args.manifest, args.cases_dir)
    out_dir.mkdir(parents=True, exist_ok=False)

    client = None
    if not args.url:
        from fastapi.testclient import TestClient
        from kai_verifier.api import create_app

        client = TestClient(create_app())

    results = []
    for entry in manifest["cases"]:
        raw = raw_by_id[entry["case_id"]]
        t0 = time.perf_counter()
        if args.url:
            req = urllib.request.Request(
                f"{args.url.rstrip('/')}/v1/verifications",
                data=raw,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=130) as r:
                rep = json.loads(r.read().decode("utf-8"))
        else:
            assert client is not None
            resp = client.post("/v1/verifications", content=raw, headers={"Content-Type": "application/json"})
            rep = resp.json()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        results.append(adjudicate_case(entry, rep, elapsed_ms))

    false_proofs = sum(1 for r in results if r["is_false_proof_claim"])
    summary = {
        "ticket": "M3-02",
        "run_id": args.run_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "manifest_sha256": _sha256(args.manifest.read_bytes()),
        "total_cases": len(results),
        "false_proof_claims": false_proofs,
        "exact_expected_matches": sum(1 for r in results if r["verdict_matched_expected"]),
        "per_case_results": results,
    }
    (out_dir / "evaluation_results.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0 if false_proofs == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
