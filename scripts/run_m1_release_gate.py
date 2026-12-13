"""Generate reproducible M1-05 HTTP release evidence separating live verifier HTTP runs
from injected failure/policy controls under evidence/m1/release/.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(os.environ["KAI_ROOT"]).resolve() if os.environ.get("KAI_ROOT") else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from kai_verifier.admission import BoundedAdmissionController
from kai_verifier.api import create_app
from kai_verifier.config import ServiceConfig
from tests.test_api_m1 import _java_payload, _z3_payload


def main() -> int:
    out_dir = REPO_ROOT / "evidence" / "m1" / "release"
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((REPO_ROOT / "fixtures" / "authorization" / "manifest.json").read_text(encoding="utf-8"))

    app = create_app()
    client = TestClient(app)

    live_runs = {
        "capabilities": client.get("/v1/capabilities").json(),
        "readiness": client.get("/ready").json(),
        "openjml_corrected": client.post("/v1/verifications", json=_java_payload("auth_v1_lightweight", "corrected")).json(),
        "openjml_defective": client.post("/v1/verifications", json=_java_payload("auth_v1_lightweight", "defective")).json(),
        "openjml_throwing_stub_lightweight": client.post("/v1/verifications", json=_java_payload("auth_v1_lightweight", "throwing_stub")).json(),
        "openjml_unsupported_call": client.post("/v1/verifications", json=_java_payload("auth_v1_lightweight", "unsupported_call")).json(),
        "openjml_contradictory": client.post("/v1/verifications", json=_java_payload("auth_v1_contradictory", "defective")).json(),
        "z3_corrected": client.post("/v1/verifications", json=_z3_payload(defective=False)).json(),
        "z3_defective": client.post("/v1/verifications", json=_z3_payload(defective=True)).json(),
        "z3_contradictory": client.post("/v1/verifications", json=_z3_payload(defective=True, contradictory=True)).json(),
    }

    assert live_runs["openjml_corrected"]["overall_status"] == "PROVEN"
    assert live_runs["openjml_corrected"]["evidence"]["spec_hash"] == manifest["primary_approved_contract_digest"]
    assert live_runs["openjml_defective"]["overall_status"] == "VIOLATED"
    assert live_runs["openjml_throwing_stub_lightweight"]["overall_status"] == "INCONCLUSIVE"
    assert live_runs["openjml_unsupported_call"]["overall_status"] == "POTENTIAL_VIOLATION"
    assert live_runs["openjml_contradictory"]["overall_status"] == "INCONCLUSIVE"
    assert live_runs["z3_corrected"]["overall_status"] == "PROVEN"
    assert live_runs["z3_defective"]["overall_status"] == "VIOLATED"
    assert live_runs["z3_contradictory"]["overall_status"] == "INCONCLUSIVE"

    # Injected / negative HTTP boundary controls
    small_client = TestClient(create_app(config=ServiceConfig(max_request_bytes=4096)))
    oversized = _z3_payload()
    oversized["scope"]["descriptive_assumptions"] = ["X" * 5000]
    r_413 = small_client.post("/v1/verifications", json=oversized)

    zero_obs = _z3_payload()
    zero_obs["obligations"] = []
    r_422 = client.post("/v1/verifications", json=zero_obs)

    sat_ctrl = BoundedAdmissionController(max_active=1, max_waiting=0, wait_timeout_ms=50, retry_after_seconds=5)
    sat_client = TestClient(create_app(admission=sat_ctrl))
    with sat_ctrl.acquire_slot():
        r_503 = sat_client.post("/v1/verifications", json=_z3_payload())
    r_recovered = sat_client.post("/v1/verifications", json=_z3_payload())

    injected_controls = {
        "payload_413": {"status_code": r_413.status_code, "body": r_413.json()},
        "zero_obligations_422": {"status_code": r_422.status_code, "body": r_422.json()},
        "admission_saturation_503": {
            "status_code": r_503.status_code,
            "retry_after": r_503.headers.get("retry-after"),
            "body": r_503.json(),
        },
        "post_saturation_recovery_200": {
            "status_code": r_recovered.status_code,
            "overall_status": r_recovered.json()["overall_status"],
        },
    }
    assert r_413.status_code == 413
    assert r_422.status_code == 422
    assert r_503.status_code == 503 and r_503.headers.get("retry-after") == "5"
    assert r_recovered.status_code == 200 and r_recovered.json()["overall_status"] == "PROVEN"

    evidence_doc = {
        "ticket": "M1-05",
        "gate_status": "PASS",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "live_verifier_http_runs": live_runs,
        "injected_failure_and_policy_controls": injected_controls,
    }
    (out_dir / "m1_release_evidence.json").write_text(
        json.dumps(evidence_doc, indent=2) + "\n", encoding="utf-8"
    )
    print("M1_RELEASE_GATE_PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
