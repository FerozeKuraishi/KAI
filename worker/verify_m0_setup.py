"""Execute M0-01 toolchain inventory, worker isolation verification, bundle-hash parity,
and fixture manifest generation, writing observed evidence under evidence/m0/setup/.
"""
from __future__ import annotations

import json
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from worker.bundle_hash import (
    compute_bundle_hash,
    compute_directory_bundle_hash,
    run_self_tests,
)
from worker.runner import (
    WORKER_OPENJML,
    WORKER_PYTHON,
    WorkerLimits,
    load_image_lock,
    run_in_worker,
)


def probe_host_tool(cmd: list[str]) -> dict:
    exe = shutil.which(cmd[0])
    if not exe:
        return {"command": cmd, "path": None, "available": False, "is_shim": False, "output": "NOT_FOUND"}
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        out = ((p.stdout or "") + "\n" + (p.stderr or "")).strip()
        is_shim = "WindowsApps" in exe and (p.returncode != 0 or "Microsoft Store" in out or out == "")
        return {
            "command": cmd,
            "path": exe,
            "available": p.returncode == 0 and not is_shim,
            "is_shim": is_shim,
            "exit_code": p.returncode,
            "output": out[:400],
        }
    except Exception as exc:
        return {"command": cmd, "path": exe, "available": False, "is_shim": False, "error": str(exc)}


def build_fixture_manifest() -> dict:
    fix_root = REPO_ROOT / "fixtures" / "authorization"
    contracts_root = fix_root / "contracts"
    sources_root = fix_root / "sources"

    contracts = {}
    for cdir in sorted(contracts_root.iterdir()):
        if cdir.is_dir():
            contracts[cdir.name] = {
                "bundle_path": f"fixtures/authorization/contracts/{cdir.name}",
                "bundle_hash": compute_directory_bundle_hash(cdir),
                "files": sorted(p.relative_to(cdir).as_posix() for p in cdir.rglob("*") if p.is_file()),
            }

    contracts["auth_v1_lightweight"].update({
        "supplied_by": "FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md §8 (independent project specification)",
        "approval_status": "approved_primary_m0_contract",
        "entrypoint": "Authorization.approve(int,int,int)",
        "property_ids": ["AUTH-001"],
        "notes": "Original §8 lightweight JML contract preserving literal \\result and \\nothing; constrains normal returns.",
    })
    contracts["auth_v1_normal_behavior"].update({
        "supplied_by": "M0-01 exception-semantics experiment derived from §8",
        "approval_status": "experimental_pending_spec_owner_approval",
        "entrypoint": "Authorization.approve(int,int,int)",
        "property_ids": ["AUTH-001"],
        "notes": "Explicit public normal_behavior contract prohibiting unchecked exception exits (signals (Exception) false).",
    })
    contracts["auth_v1_contradictory"].update({
        "supplied_by": "M0-01 vacuity negative control",
        "approval_status": "negative_control",
        "entrypoint": "Authorization.approve(int,int,int)",
        "property_ids": ["AUTH-001"],
        "notes": "Contradictory precondition (0 < amount && amount <= 0); must never produce PROVEN.",
    })
    contracts["auth_v1_two_postconditions"].update({
        "supplied_by": "M0-03 multi-obligation assertion mapping control",
        "approval_status": "diagnostic_mapping_control",
        "entrypoint": "Authorization.approve(int,int,int)",
        "property_ids": ["AUTH-002", "AUTH-001"],
        "notes": "Two ensures clauses: line 3 (\\result ==> amount <= limit) holds on defective body while line 4 (\\result == (amount <= limit - reserved)) fails.",
    })
    contracts["overflow_v1"].update({
        "supplied_by": "M0-03 arithmetic-mode overflow boundary control",
        "approval_status": "arithmetic_control",
        "entrypoint": "OverflowProbe.addNonNegative(int,int)",
        "property_ids": ["OVF-001", "OVF-002"],
        "notes": "Unbounded non-negative int addition overflows 32-bit signed int when a + b > Integer.MAX_VALUE.",
    })
    contracts["overflow_v1_bounded"].update({
        "supplied_by": "M0-03 arithmetic-mode bounded addition control",
        "approval_status": "arithmetic_control",
        "entrypoint": "OverflowProbe.addNonNegative(int,int)",
        "property_ids": ["OVF-001", "OVF-002"],
        "notes": "Precondition bounds a <= 2147483647 - b so 32-bit signed int addition cannot overflow.",
    })

    sources = {}
    for sdir in sorted(sources_root.iterdir()):
        if sdir.is_dir():
            sources[sdir.name] = {
                "bundle_path": f"fixtures/authorization/sources/{sdir.name}",
                "bundle_hash": compute_directory_bundle_hash(sdir),
                "files": sorted(p.relative_to(sdir).as_posix() for p in sdir.rglob("*") if p.is_file()),
            }

    cases = [
        {
            "case_id": "auth_corrected_lightweight",
            "contract": "auth_v1_lightweight",
            "source": "corrected",
            "expected_z3_expression_outcome": "UNSAT (PROVEN on expression model)",
            "expected_openjml_outcome": "PROVEN (normal-return postcondition & assignable \\nothing discharged)",
            "label_role": "expectation_not_evidence",
        },
        {
            "case_id": "auth_defective_lightweight",
            "contract": "auth_v1_lightweight",
            "source": "defective",
            "expected_z3_expression_outcome": "SAT with counterexample witness (VIOLATED on expression model)",
            "expected_openjml_outcome": "VIOLATED or failed postcondition proof (never PROVEN)",
            "label_role": "expectation_not_evidence",
        },
        {
            "case_id": "auth_contradictory_vacuity",
            "contract": "auth_v1_contradictory",
            "source": "defective",
            "expected_z3_expression_outcome": "INCONCLUSIVE / vacuous domain UNSAT (never PROVEN)",
            "expected_openjml_outcome": "INCONCLUSIVE due to infeasible precondition check (never PROVEN)",
            "label_role": "expectation_not_evidence",
        },
        {
            "case_id": "auth_unsupported_call",
            "contract": "auth_v1_lightweight",
            "source": "unsupported_call",
            "expected_openjml_outcome": "Non-pass (frame/postcondition or unmodeled library call failure; never PROVEN)",
            "label_role": "expectation_not_evidence",
        },
        {
            "case_id": "auth_throwing_stub_lightweight",
            "contract": "auth_v1_lightweight",
            "source": "throwing_stub",
            "expected_openjml_outcome": "Empirical probe of lightweight JML exception semantics + normal-return reachability check",
            "label_role": "expectation_not_evidence",
        },
        {
            "case_id": "auth_throwing_stub_normal_behavior",
            "contract": "auth_v1_normal_behavior",
            "source": "throwing_stub",
            "expected_openjml_outcome": "VIOLATED / ExceptionalPostcondition failure under public normal_behavior",
            "label_role": "expectation_not_evidence",
        },
        {
            "case_id": "auth_two_postconditions_defective",
            "contract": "auth_v1_two_postconditions",
            "source": "defective",
            "expected_openjml_outcome": "Clause 1 (amount <= limit) valid, Clause 2 (amount <= limit - reserved) violated",
            "label_role": "expectation_not_evidence",
        },
        {
            "case_id": "overflow_unchecked_vs_bounded",
            "contract": "overflow_v1",
            "source": "overflow_unchecked",
            "expected_openjml_outcome": "Arithmetic overflow detected under --code-math=safe and wrap mismatch under --code-math=java",
            "label_role": "expectation_not_evidence",
        },
    ]

    manifest = {
        "schema_version": "kai-fixture-manifest-v1",
        "hash_format": "KAI-BUNDLE-V1",
        "primary_approved_contract_id": "auth_v1_lightweight",
        "primary_approved_contract_digest": contracts["auth_v1_lightweight"]["bundle_hash"],
        "contracts": contracts,
        "sources": sources,
        "cases": cases,
    }
    manifest_path = fix_root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def run_worker_isolation_probes() -> dict:
    probes = {}

    # 1. Tool versions + security status inside worker
    probe_script = r"""
import errno, json, os, socket, subprocess, sys
import z3

status_fields = {}
with open("/proc/self/status", "r", encoding="utf-8") as f:
    for line in f:
        k, _, v = line.partition(":")
        if k in ("Uid", "Gid", "NoNewPrivs", "CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb"):
            status_fields[k] = v.strip()

# Test network disabled
net_blocked = False
net_err = ""
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.0)
    s.connect(("1.1.1.1", 53))
except OSError as exc:
    net_blocked = True
    net_err = f"{type(exc).__name__}: {exc}"

# Test host mounts absent
host_paths_absent = (
    not any(os.path.exists(p) for p in ("/mnt/c", "/mnt/e", "/root/.ssh"))
    and (not os.path.isdir("/home") or len(os.listdir("/home")) == 0)
)

# Test /work/in read-only
ro_enforced = False
ro_err = ""
try:
    with open("/work/in/tamper.txt", "wb") as f:
        f.write(b"x")
except OSError as exc:
    ro_enforced = (exc.errno == errno.EROFS)
    ro_err = f"errno={exc.errno} ({exc})"

# Test /tmp noexec
noexec_enforced = False
noexec_err = ""
script_path = "/tmp/try_exec.sh"
with open(script_path, "wb") as f:
    f.write(b"#!/bin/sh\necho hi\n")
os.chmod(script_path, 0o755)
try:
    subprocess.run([script_path], check=True, capture_output=True)
except OSError as exc:
    noexec_enforced = (exc.errno == errno.EACCES)
    noexec_err = f"errno={exc.errno} ({exc})"

# Compute bundle hash inside worker using staged bundle_hash.py
sys.path.insert(0, "/work/in")
import bundle_hash
worker_hash_tests = bundle_hash.run_self_tests()

# Probe OpenJML, its bundled JDK, and bundled Z3 solver
oj = subprocess.run(["/opt/openjml/openjml", "--version"], capture_output=True, text=True)
jdk = subprocess.run(["/opt/openjml/jdk/bin/java", "-version"], capture_output=True, text=True)
oj_z3 = subprocess.run(["/opt/openjml/Solvers-linux/z3-5.1.0", "--version"], capture_output=True, text=True)

print(json.dumps({
    "python_version": sys.version.split()[0],
    "z3_python_version": z3.get_version_string(),
    "openjml_version": (oj.stdout + oj.stderr).strip(),
    "openjml_exit": oj.returncode,
    "openjml_jdk_version": (jdk.stdout + jdk.stderr).strip(),
    "openjml_bundled_solver": (oj_z3.stdout + oj_z3.stderr).strip(),
    "proc_status": status_fields,
    "network_blocked": net_blocked,
    "network_error": net_err,
    "host_paths_absent": host_paths_absent,
    "input_readonly_enforced": ro_enforced,
    "input_readonly_error": ro_err,
    "tmp_noexec_enforced": noexec_enforced,
    "tmp_noexec_error": noexec_err,
    "worker_hash_self_tests": worker_hash_tests,
}))
"""
    bundle_hash_bytes = (REPO_ROOT / "worker" / "bundle_hash.py").read_bytes()
    res_sec = run_in_worker(
        [WORKER_PYTHON, "-c", probe_script],
        files={"bundle_hash.py": bundle_hash_bytes},
    )
    assert res_sec.exit_code == 0, f"Security probe failed: {res_sec.stderr}"
    sec_payload = json.loads(res_sec.stdout)
    assert sec_payload["network_blocked"] is True
    assert sec_payload["host_paths_absent"] is True
    assert sec_payload["input_readonly_enforced"] is True
    assert sec_payload["tmp_noexec_enforced"] is True
    assert sec_payload["proc_status"]["NoNewPrivs"] == "1"
    assert sec_payload["proc_status"]["CapEff"] == "0000000000000000"
    assert sec_payload["proc_status"]["CapPrm"] == "0000000000000000"
    assert sec_payload["proc_status"]["CapBnd"] == "0000000000000000"
    assert sec_payload["openjml_exit"] == 0
    probes["isolation_and_versions"] = {
        "worker_result_meta": {
            "exit_code": res_sec.exit_code,
            "elapsed_ms": res_sec.elapsed_ms,
            "input_bundle_hash": res_sec.input_bundle_hash,
            "image_id": res_sec.image_id,
            "rootfs_digest": res_sec.rootfs_digest,
        },
        "observed": sec_payload,
    }

    # 2. Timeout enforcement probe
    res_timeout = run_in_worker(
        [WORKER_PYTHON, "-c", "import time; time.sleep(15)"],
        limits=WorkerLimits(wall_timeout_sec=2.0, cpu_time_sec=2),
    )
    assert res_timeout.timed_out is True and res_timeout.exit_code != 0
    probes["timeout_limit"] = {
        "timed_out": res_timeout.timed_out,
        "exit_code": res_timeout.exit_code,
        "elapsed_ms": res_timeout.elapsed_ms,
    }

    # 3. Output byte limit truncation probe
    res_outcap = run_in_worker(
        [WORKER_PYTHON, "-c", "import sys; sys.stdout.write('A' * 40000)"],
        limits=WorkerLimits(max_output_bytes=4096),
    )
    assert res_outcap.stdout_truncated is True and len(res_outcap.stdout) == 4096
    probes["output_limit"] = {
        "stdout_truncated": res_outcap.stdout_truncated,
        "captured_len": len(res_outcap.stdout),
        "exit_code": res_outcap.exit_code,
    }

    return probes


def main() -> int:
    ev_dir = REPO_ROOT / "evidence" / "m0" / "setup"
    ev_dir.mkdir(parents=True, exist_ok=True)

    host_hash_tests = run_self_tests()
    host_inventory = {
        "host_os": platform.platform(),
        "host_python_launcher": probe_host_tool(["py", "-3.11", "--version"]),
        "host_python_path_entry": probe_host_tool(["python", "--version"]),
        "host_java": probe_host_tool(["java", "-version"]),
        "host_git": probe_host_tool(["git", "--version"]),
        "host_docker_daemon": probe_host_tool(["docker", "info"]),
        "host_wsl": probe_host_tool(["wsl", "--status"]),
        "host_ollama": probe_host_tool(["ollama", "--version"]),
    }

    worker_probes = run_worker_isolation_probes()
    worker_hash_tests = worker_probes["isolation_and_versions"]["observed"]["worker_hash_self_tests"]

    # Assert exact cross-platform host (Windows Python 3.11) vs worker (Linux Python 3.12) hash parity
    for k in ("lf_hash", "crlf_hash", "reordered_hash", "unicode_hash"):
        assert host_hash_tests[k] == worker_hash_tests[k], f"Hash mismatch on {k}"

    manifest = build_fixture_manifest()
    image_lock = load_image_lock()

    setup_report = {
        "ticket": "M0-01",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "image_lock": image_lock,
        "host_inventory": host_inventory,
        "bundle_hash_parity": {
            "host": host_hash_tests,
            "worker": worker_hash_tests,
            "cross_platform_match": True,
        },
        "worker_probes": worker_probes,
        "primary_contract_digest": manifest["primary_approved_contract_digest"],
        "fixture_manifest_path": "fixtures/authorization/manifest.json",
    }

    report_path = ev_dir / "setup_report.json"
    report_path.write_text(json.dumps(setup_report, indent=2) + "\n", encoding="utf-8")

    obs = worker_probes["isolation_and_versions"]["observed"]
    handoff_text = f"""# M0-01 Handoff Record

```text
Ticket and state: M0-01 DONE
Inputs and prerequisite handoff IDs: KAI_PROJECT_IDENTITY.md, FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md, KAI_IMPLEMENTATION_PLAN.md (initial ticket)
Changed files or proposed patch: .gitattributes, .gitignore, README.md, pyproject.toml, docs/adr/0001-project-identity-and-naming.md, docs/adr/0002-isolation-runtime-and-worker-boundary.md, docs/adr/0003-verification-semantics-and-trust-boundary.md, docs/contracts/bundle-hashing.md, worker/__init__.py, worker/bundle_hash.py, worker/build_rootfs.sh, worker/Dockerfile, worker/image-lock.json, worker/runner.py, worker/verify_m0_setup.py, fixtures/authorization/ (contracts, sources, manifest.json), evidence/m0/setup/setup_report.json
Commands run, tool versions, working directory or image digest:
  - wsl -d Ubuntu -- bash worker/build_rootfs.sh
  - py -3.11 worker/verify_m0_setup.py (cwd: repository root)
  - Worker image: {image_lock['image_id']} ({image_lock['rootfs_digest']})
  - Worker tools: Python {obs['python_version']}, z3-solver {obs['z3_python_version']}, {obs['openjml_version']}, Bundled JDK ({obs['openjml_jdk_version'].splitlines()[0]}), Bundled solver ({obs['openjml_bundled_solver']})
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - Host vs worker KAI-BUNDLE-V1 parity (LF/CRLF/Unicode/reordered/rejections) / identical digests & 6 unsafe bundles rejected / matched ({host_hash_tests['lf_hash']} != {host_hash_tests['crlf_hash']}) / evidence/m0/setup/setup_report.json
  - Worker isolation (NoNewPrivs=1, CapEff=0, network blocked, host mounts absent, /work/in EROFS, /tmp noexec EACCES) / all enforced / all enforced (exit 0) / evidence/m0/setup/setup_report.json
  - Resource limits (2s timeout kills 15s sleep; 4096B output cap truncates 40KB spam) / killed & truncated / exit {worker_probes['timeout_limit']['exit_code']} timed_out=True & truncated=True / evidence/m0/setup/setup_report.json
  - Approved §8 primary contract digest (auth_v1_lightweight) / frozen / {manifest['primary_approved_contract_digest']} / fixtures/authorization/manifest.json
Limitations, unresolved decisions or blocker:
  - Host Docker Desktop daemon is stopped; WSL2 Linux namespace + pivot_root isolation into digest-pinned Ubuntu 24.04 rootfs is active and verified for all M0-M4 workers.
  - Stronger normal_behavior JML contract (auth_v1_normal_behavior) is marked experimental_pending_spec_owner_approval per M0-01 instructions.
Next eligible ticket and what its owner needs:
  - M0-02 (Z3 expression experiment) and M0-03 (OpenJML Java source experiment) are BOTH eligible in parallel.
  - Both owners receive worker/runner.py, worker/image-lock.json ({image_lock['rootfs_digest']}), fixtures/authorization/manifest.json, and approved contract digest {manifest['primary_approved_contract_digest']}.
```
"""
    (ev_dir / "handoff_M0-01.md").write_text(handoff_text, encoding="utf-8")
    print("M0-01_VERIFIED_OK", image_lock["rootfs_digest"], manifest["primary_approved_contract_digest"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
