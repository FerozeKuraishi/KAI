"""Persistent run history, latency/verdict metrics, CSV/JSON export, and custom case library.

Used exclusively by the decoupled Workbench client (`tools/workbench/server.py`).
Pure Python 3.11+ standard library only. Never imported by the headless `kai_verifier` core.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import math
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Any

CASE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
VERDICT_ORDER = (
    "PROVEN",
    "CHECKED_INSTANCE",
    "VIOLATED",
    "POTENTIAL_VIOLATION",
    "BOUNDED_VERIFIED",
    "INCONCLUSIVE",
    "UNSUPPORTED",
    "ERROR",
    # Workbench-only bucket: the request was refused (HTTP 4xx) before any worker ran,
    # so it is not a verification verdict and must not be counted as one.
    "REJECTED",
)
VIOLATION_STATUSES = frozenset({"VIOLATED", "POTENTIAL_VIOLATION"})
NOT_PROVEN_STATUSES = frozenset(
    {"CHECKED_INSTANCE", "BOUNDED_VERIFIED", "INCONCLUSIVE", "UNSUPPORTED", "ERROR"}
)


def _headline_result(report: dict[str, Any]) -> dict[str, Any]:
    """The obligation that determined overall_status (falls back to the first result)."""
    results = [r for r in (report.get("results") or []) if isinstance(r, dict)]
    if not results:
        return {}
    overall = report.get("overall_status")
    return next((r for r in results if r.get("status") == overall), results[0])


def validate_case_id(case_id: object) -> str:
    """Validate safe case/run filenames for both POSIX and Windows."""
    if not isinstance(case_id, str) or not CASE_ID_RE.match(case_id):
        raise ValueError("Invalid case_id: use 1-64 characters matching [A-Za-z0-9][A-Za-z0-9._-]*")
    if ".." in case_id or case_id.endswith(".") or "/" in case_id or "\\" in case_id:
        raise ValueError(f"Invalid case_id {case_id!r}: path traversal or trailing dot not allowed")
    stem = case_id.split(".")[0].upper()
    if stem in WINDOWS_RESERVED:
        raise ValueError(f"Invalid case_id {case_id!r}: reserved Windows device name")
    return case_id


def _slugify_title(title: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", title.strip()).strip("._-")
    if not slug:
        slug = "custom_case"
    slug = slug[:44]
    suffix = uuid.uuid4().hex[:8]
    candidate = f"{slug}_{suffix}"
    if candidate.split(".")[0].upper() in WINDOWS_RESERVED:
        candidate = f"case_{candidate}"
    return validate_case_id(candidate[:64])


def _nearest_rank_percentile(sorted_vals: list[float], pct: float) -> float:
    idx = max(0, min(len(sorted_vals) - 1, math.ceil(pct * len(sorted_vals)) - 1))
    return round(float(sorted_vals[idx]), 2)


def _compute_latency_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "p50": None, "p95": None, "max": None, "mean": None}
    s = sorted(float(v) for v in values)
    return {
        "count": len(s),
        "p50": _nearest_rank_percentile(s, 0.50),
        "p95": _nearest_rank_percentile(s, 0.95),
        "max": round(s[-1], 2),
        "mean": round(sum(s) / len(s), 2),
    }


def _compact_report(report: Any) -> dict[str, Any]:
    if not isinstance(report, dict):
        return {"raw": str(report)[:1000]}
    compact_results = []
    for res in report.get("results") or []:
        if not isinstance(res, dict):
            continue
        cexs = []
        for cx in (res.get("counterexamples") or [])[:3]:
            if isinstance(cx, dict):
                cexs.append(
                    {
                        "input": cx.get("input"),
                        "expected": cx.get("expected"),
                        "actual": cx.get("actual"),
                        "source_location": cx.get("source_location"),
                    }
                )
        compact_results.append(
            {
                "id": res.get("id"),
                "status": res.get("status"),
                "assurance": res.get("assurance"),
                "verified_artifact": res.get("verified_artifact"),
                "witness_validated": res.get("witness_validated"),
                "reason": res.get("reason"),
                "counterexamples": cexs,
            }
        )
    return {
        "verification_id": report.get("verification_id"),
        "overall_status": report.get("overall_status"),
        "summary": report.get("summary"),
        "all_requested_properties_proven": report.get("all_requested_properties_proven"),
        "results": compact_results,
        "limitations": (report.get("limitations") or [])[:6],
    }


class WorkbenchStore:
    """Thread-safe persistent JSONL run history & JSON custom case store."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.history_path = self.data_dir / "history.jsonl"
        self.custom_cases_dir = self.data_dir / "custom_cases"
        self._lock = threading.Lock()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.custom_cases_dir.mkdir(parents=True, exist_ok=True)

    def append_run(
        self,
        request_obj: dict[str, Any] | None,
        http_status: int,
        roundtrip_ms: float,
        cache: str,
        provenance_key: str,
        report: Any,
        *,
        label: str = "",
        case_id: str = "",
        source: str = "live",
    ) -> dict[str, Any]:
        req = request_obj if isinstance(request_obj, dict) else {}
        rep = report if isinstance(report, dict) else {}
        ev = rep.get("evidence") if isinstance(rep.get("evidence"), dict) else {}
        results = rep.get("results") if isinstance(rep.get("results"), list) else []
        res0 = _headline_result(rep)

        req_art = req.get("artifact") if isinstance(req.get("artifact"), dict) else {}
        req_opts = req.get("options") if isinstance(req.get("options"), dict) else {}

        engine = str(ev.get("engine") or req_opts.get("engine") or "unknown")
        artifact_kind = str(res0.get("verified_artifact") or req_art.get("kind") or "unknown")
        entrypoint = str(ev.get("entrypoint") or req_art.get("entrypoint") or "")

        if 400 <= http_status < 500:
            overall_status = "REJECTED"
        elif http_status != 200 or rep.get("overall_status") not in VERDICT_ORDER:
            overall_status = "ERROR"
        else:
            overall_status = str(rep["overall_status"])

        assurance = str(res0.get("assurance") or "")
        all_proven = bool(rep.get("all_requested_properties_proven", False))
        witness_validated = res0.get("witness_validated")
        worker_ms = ev.get("elapsed_ms")
        worker_ms_val = float(worker_ms) if isinstance(worker_ms, (int, float)) else None
        artifact_hash = str(ev.get("artifact_hash") or "")
        spec_hash = str(ev.get("spec_hash") or "")
        reason = str(
            res0.get("reason")
            or rep.get("detail")
            or rep.get("error")
            or (f"HTTP {http_status}" if http_status != 200 else "")
        )

        clean_label = str(label or case_id or entrypoint or engine).strip()
        run_record: dict[str, Any] = {
            "run_id": f"run-{uuid.uuid4().hex[:12]}",
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "source": str(source or "live"),
            "case_id": str(case_id or ""),
            "label": clean_label,
            "http_status": int(http_status),
            "engine": engine,
            "artifact_kind": artifact_kind,
            "entrypoint": entrypoint,
            "overall_status": overall_status,
            "assurance": assurance,
            "all_proven": all_proven,
            "obligation_count": len(results),
            "witness_validated": witness_validated,
            "cache": str(cache or "NONE"),
            "provenance_key": str(provenance_key or ""),
            "worker_ms": worker_ms_val,
            "http_ms": round(float(roundtrip_ms), 2),
            "artifact_hash": artifact_hash,
            "spec_hash": spec_hash,
            "reason": reason,
            "request": req if req else None,
            "report_summary": _compact_report(rep),
        }

        line = json.dumps(run_record, ensure_ascii=False, separators=(",", ":")) + "\n"
        with self._lock:
            with self.history_path.open("a", encoding="utf-8", newline="\n") as f:
                f.write(line)
        return run_record

    def _read_all_runs_locked(self) -> list[dict[str, Any]]:
        if not self.history_path.is_file():
            return []
        out: list[dict[str, Any]] = []
        with self.history_path.open("r", encoding="utf-8") as f:
            for line in f:
                raw = line.strip()
                if not raw:
                    continue
                try:
                    item = json.loads(raw)
                    if isinstance(item, dict):
                        out.append(item)
                except json.JSONDecodeError:
                    continue
        return out

    def list_runs(
        self,
        limit: int = 200,
        engine: str | None = None,
        status: str | None = None,
        source: str | None = None,
    ) -> list[dict[str, Any]]:
        eng_f = engine.strip() if engine and engine.strip() and engine.strip() != "all" else None
        st_f = status.strip() if status and status.strip() and status.strip() != "all" else None
        src_f = source.strip() if source and source.strip() and source.strip() != "all" else None

        with self._lock:
            runs = self._read_all_runs_locked()

        filtered = [
            r
            for r in reversed(runs)
            if (eng_f is None or r.get("engine") == eng_f)
            and (st_f is None or r.get("overall_status") == st_f)
            and (src_f is None or r.get("source") == src_f)
        ]
        if limit <= 0:
            return filtered
        return filtered[:limit]

    def clear_runs(self) -> int:
        with self._lock:
            existing = self._read_all_runs_locked()
            count = len(existing)
            if self.history_path.exists():
                self.history_path.unlink()
            return count

    def compute_metrics(self, runs: list[dict[str, Any]]) -> dict[str, Any]:
        total = len(runs)
        verdict_counts = {st: 0 for st in VERDICT_ORDER}
        http_vals: list[float] = []
        worker_vals: list[float] = []
        cap_buckets: dict[str, dict[str, Any]] = {}
        cache_hits = 0
        witness_valid_count = 0
        gate_pass_count = 0

        for r in runs:
            st = str(r.get("overall_status") or "ERROR")
            verdict_counts[st] = verdict_counts.get(st, 0) + 1
            if str(r.get("cache") or "").upper() == "HIT":
                cache_hits += 1
            if st == "VIOLATED" and r.get("witness_validated") is True:
                witness_valid_count += 1
            # Mirrors the strict CI gate headline flag (ci_gate.strict_deductive).
            if st == "PROVEN" and r.get("all_proven") is True:
                gate_pass_count += 1
            hms = r.get("http_ms")
            if isinstance(hms, (int, float)):
                http_vals.append(float(hms))
            wms = r.get("worker_ms")
            if isinstance(wms, (int, float)):
                worker_vals.append(float(wms))

            eng = str(r.get("engine") or "unknown")
            bucket = cap_buckets.setdefault(
                eng,
                {
                    "count": 0,
                    **{v.lower(): 0 for v in VERDICT_ORDER},
                    "_http": [],
                    "_worker": [],
                },
            )
            bucket["count"] += 1
            key = st.lower()
            if st in verdict_counts and key in bucket:
                bucket[key] += 1
            if isinstance(hms, (int, float)):
                bucket["_http"].append(float(hms))
            if isinstance(wms, (int, float)):
                bucket["_worker"].append(float(wms))

        by_capability: dict[str, dict[str, Any]] = {}
        for eng, b in sorted(cap_buckets.items()):
            h_stats = _compute_latency_stats(b["_http"])
            w_stats = _compute_latency_stats(b["_worker"])
            by_capability[eng] = {
                "count": b["count"],
                **{v.lower(): b[v.lower()] for v in VERDICT_ORDER},
                "violations": sum(b[v.lower()] for v in VIOLATION_STATUSES),
                "not_proven": sum(b[v.lower()] for v in NOT_PROVEN_STATUSES),
                "http_p50_ms": h_stats["p50"],
                "http_p95_ms": h_stats["p95"],
                "worker_p50_ms": w_stats["p50"],
            }

        violated_count = verdict_counts.get("VIOLATED", 0)
        timeline = [
            {
                "run_id": r.get("run_id"),
                "timestamp_utc": r.get("timestamp_utc"),
                "label": r.get("label"),
                "engine": r.get("engine"),
                "overall_status": r.get("overall_status"),
                "http_ms": r.get("http_ms"),
                "worker_ms": r.get("worker_ms"),
                "cache": r.get("cache"),
            }
            for r in reversed(runs[:50])
        ]

        return {
            "total_runs": total,
            "gate_pass_count": gate_pass_count,
            "verdict_counts": verdict_counts,
            "cache_hits": cache_hits,
            "cache_hit_rate": round(cache_hits / total, 4) if total else 0.0,
            "violated_count": violated_count,
            "witnesses_validated": witness_valid_count,
            "witness_valid_rate": round(witness_valid_count / violated_count, 4) if violated_count else None,
            "http_latency_ms": _compute_latency_stats(http_vals),
            "worker_latency_ms": _compute_latency_stats(worker_vals),
            "by_capability": by_capability,
            "timeline": timeline,
        }

    def export_runs_csv(self, runs: list[dict[str, Any]]) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        cols = [
            "run_id",
            "timestamp_utc",
            "source",
            "case_id",
            "label",
            "engine",
            "artifact_kind",
            "entrypoint",
            "overall_status",
            "assurance",
            "all_proven",
            "witness_validated",
            "cache",
            "worker_ms",
            "http_ms",
            "artifact_hash",
            "spec_hash",
            "reason",
        ]
        writer.writerow(cols)
        for r in runs:
            writer.writerow([r.get(c, "") for c in cols])
        return buf.getvalue()

    def list_custom_cases(self) -> list[dict[str, Any]]:
        with self._lock:
            cases: list[dict[str, Any]] = []
            for p in sorted(self.custom_cases_dir.glob("*.json")):
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    if isinstance(data, dict) and "case_id" in data and "request" in data:
                        cases.append(data)
                except (OSError, json.JSONDecodeError):
                    continue
        cases.sort(key=lambda c: str(c.get("updated_at") or ""), reverse=True)
        return cases

    def save_custom_case(
        self,
        title: str,
        capability: str,
        request_obj: dict[str, Any],
        notes: str = "",
        case_id: str | None = None,
    ) -> dict[str, Any]:
        clean_title = (title or "").strip()
        if not clean_title:
            raise ValueError("Custom case title must not be empty")
        if not isinstance(request_obj, dict):
            raise ValueError("request must be a JSON object")
        for req_key in ("artifact", "specification", "obligations", "options"):
            if req_key not in request_obj:
                raise ValueError(f"request is missing required field: {req_key!r}")

        cid = validate_case_id(case_id) if case_id else _slugify_title(clean_title)
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        target = self.custom_cases_dir / f"{cid}.json"
        tmp = self.custom_cases_dir / f".{cid}.tmp.{uuid.uuid4().hex[:6]}"

        with self._lock:
            created_at = now
            if target.is_file():
                try:
                    prev = json.loads(target.read_text(encoding="utf-8"))
                    created_at = str(prev.get("created_at") or now)
                except (OSError, json.JSONDecodeError):
                    pass
            record = {
                "case_id": cid,
                "title": clean_title,
                "capability": str(capability or request_obj.get("options", {}).get("engine") or "unknown"),
                "notes": str(notes or ""),
                "created_at": created_at,
                "updated_at": now,
                "request": request_obj,
            }
            tmp.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
            os.replace(tmp, target)
        return record

    def delete_custom_case(self, case_id: str) -> bool:
        cid = validate_case_id(case_id)
        target = self.custom_cases_dir / f"{cid}.json"
        with self._lock:
            if target.is_file():
                target.unlink()
                return True
            return False
