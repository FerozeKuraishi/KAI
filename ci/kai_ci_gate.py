"""CLI entrypoint for gating CI/CD pipelines on KAI verification reports (M4-01).

Usage:
  python ci/kai_ci_gate.py --request evaluation/cases/dev_oj_01_auth_ok.json \
      --url http://127.0.0.1:8000 --policy strict_deductive
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from kai_verifier.ci_gate import CallerAssurancePolicy, run_ci_gate_request


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="KAI Formal Verification CI Gate")
    parser.add_argument("--request", required=True, help="Path to KAI VerificationRequest JSON file")
    parser.add_argument("--url", default=os.environ.get("KAI_API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--token", default=os.environ.get("KAI_API_TOKEN"))
    parser.add_argument(
        "--policy",
        choices=["strict_deductive", "allow_concrete_instance"],
        default="strict_deductive",
        help="Explicit caller assurance policy",
    )
    parser.add_argument("--timeout-sec", type=float, default=35.0)
    args = parser.parse_args(argv)

    payload = json.loads(Path(args.request).read_text(encoding="utf-8"))
    policy = (
        CallerAssurancePolicy.strict_deductive()
        if args.policy == "strict_deductive"
        else CallerAssurancePolicy.allow_concrete_instance_checks()
    )

    decision = run_ci_gate_request(
        request_payload=payload,
        policy=policy,
        base_url=args.url,
        api_token=args.token,
        timeout_sec=args.timeout_sec,
    )
    print(json.dumps({**asdict(decision), "exit_code": int(decision.exit_code)}, indent=2))
    return int(decision.exit_code)


if __name__ == "__main__":
    sys.exit(main())
