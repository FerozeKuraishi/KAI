#!/usr/bin/env python3
"""POST saved verification requests to a running KAI service and save each report.

Usage: python3 scripts/http_replay.py --url http://127.0.0.1:8765 --out-suffix .after.json REQUEST.json [...]

Each report is written beside its request, replacing a trailing ".request.json" (or ".json")
with the suffix, unless --out-dir is given. Prints one summary line per request. Standard
library only, so it runs under any Python 3.11+.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path


def post(url: str, body: bytes, token: str | None, timeout: int) -> tuple[int, dict, dict]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{url}/v1/verifications", data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), json.loads(exc.read() or b"{}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--token")
    ap.add_argument("--out-suffix", default=".after.json")
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--timeout-sec", type=int, default=120)
    ap.add_argument("requests", nargs="+", type=Path)
    args = ap.parse_args()

    for path in args.requests:
        code, headers, report = post(args.url, path.read_bytes(), args.token, args.timeout_sec)
        stem = path.name.removesuffix(".request.json").removesuffix(".json")
        out = (args.out_dir or path.parent) / f"{stem}{args.out_suffix}"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        results = report.get("results") or []
        first = results[0] if results else {}
        print(json.dumps({
            "request": str(path), "report": str(out), "http": code,
            "cache": headers.get("X-KAI-Cache") or headers.get("x-kai-cache"),
            "overall_status": report.get("overall_status"),
            "witness_validated": first.get("witness_validated"),
            "reason": (first.get("reason") or report.get("detail") or "")[:160],
        }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
