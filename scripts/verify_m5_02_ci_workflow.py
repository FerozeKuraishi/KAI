"""Execute the three M5-02 CI workflow acceptance runs and archive raw logs under evidence/m5/M5-02/:
1. Ready KAI service over live TCP -> workflow exits 0 (Java strict_deductive, SQL strict_deductive, Terraform allow_concrete_instance)
2. KAI_API_URL unset -> workflow exits 1 with '::error::KAI_API_URL is not set...'
3. Not-ready KAI service (/ready returning HTTP 503) -> workflow exits 1 with '::error::KAI service did not become ready...'
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading
from pathlib import Path

REPO_ROOT = Path(os.environ["KAI_ROOT"]).resolve() if os.environ.get("KAI_ROOT") else Path(__file__).resolve().parent.parent


class _NotReadyHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = b'{"status":"NOT_READY","not_ready_capabilities":["rego"]}'
        self.send_response(503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):  # noqa: A003
        return


def _run_workflow(env_overrides: dict[str, str], log_path: Path) -> tuple[int, str]:
    env = dict(os.environ)
    env["KAI_ROOT"] = str(REPO_ROOT)
    env["KAI_PYTHON"] = sys.executable
    for k, v in env_overrides.items():
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v
    proc = subprocess.run(
        ["bash", str(REPO_ROOT / "ci" / "run_workflow_steps.sh")],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
        check=False,
    )
    combined = (proc.stdout + ("\n" + proc.stderr if proc.stderr else "")).strip() + "\n"
    log_path.write_text(combined, encoding="utf-8", newline="\n")
    return proc.returncode, combined


def main() -> int:
    out_dir = REPO_ROOT / "evidence" / "m5" / "M5-02"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Run 2: KAI_API_URL unset
    rc_unset, out_unset = _run_workflow({"KAI_API_URL": ""}, out_dir / "run2_unset_url.log")
    assert rc_unset == 1, f"Expected exit 1 on unset URL, got {rc_unset}"
    assert "::error::KAI_API_URL is not set" in out_unset

    # Run 3: Service returning 503 on /ready
    not_ready_srv = HTTPServer(("127.0.0.1", 0), _NotReadyHandler)
    nr_port = not_ready_srv.server_address[1]
    t_nr = threading.Thread(target=not_ready_srv.serve_forever, daemon=True)
    t_nr.start()
    try:
        rc_nr, out_nr = _run_workflow(
            {
                "KAI_API_URL": f"http://127.0.0.1:{nr_port}",
                "KAI_READY_ATTEMPTS": "3",
                "KAI_READY_SLEEP_SEC": "0.2",
            },
            out_dir / "run3_not_ready_service.log",
        )
    finally:
        not_ready_srv.shutdown()
    assert rc_nr == 1, f"Expected exit 1 on 503 /ready, got {rc_nr}"
    assert "::error::KAI service did not become ready" in out_nr

    # Run 1: Live ready kai-verifier over real TCP
    live_port = 18092
    live_url = f"http://127.0.0.1:{live_port}"
    srv_env = dict(os.environ)
    srv_env["PYTHONDONTWRITEBYTECODE"] = "1"
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "kai_verifier.api:app", "--host", "127.0.0.1", "--port", str(live_port)],
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=srv_env,
    )
    try:
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"{live_url}/health", timeout=1.0) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.2)
        rc_ready, out_ready = _run_workflow(
            {"KAI_API_URL": live_url, "KAI_READY_ATTEMPTS": "15", "KAI_READY_SLEEP_SEC": "1"},
            out_dir / "run1_ready_service.log",
        )
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()

    assert rc_ready == 0, f"Expected exit 0 against ready service, got {rc_ready}: {out_ready}"
    assert "CI_WORKFLOW_ALL_GATES_PASSED" in out_ready

    summary = {
        "ticket": "M5-02",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "runs": {
            "run1_ready_service": {"exit_code": rc_ready, "log": "evidence/m5/M5-02/run1_ready_service.log"},
            "run2_unset_url": {"exit_code": rc_unset, "log": "evidence/m5/M5-02/run2_unset_url.log"},
            "run3_not_ready_service": {"exit_code": rc_nr, "log": "evidence/m5/M5-02/run3_not_ready_service.log"},
        },
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("M5_02_CI_WORKFLOW_CHECKS_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
