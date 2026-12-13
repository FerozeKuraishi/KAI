# Improvement plan run, 2026-12-11

Executes [docs/KAI_LOCAL_OLLAMA_IMPROVEMENT_PLAN.md](../../../docs/KAI_LOCAL_OLLAMA_IMPROVEMENT_PLAN.md) items 1–5 and the release-evidence section. Base commit `463ad3c` plus the existing uncommitted documentation, CI and dispatcher work. Local models: `qwen2.5-coder:14b` (digest `9ec8897f…`) for drafts and `granite4.2:8b` for second review. Each packet's raw reply, extracted draft and record are in `<packet-id>/attempt-NNN/`. The first two packets (`sql_domain`, `cache_key`) ran under the old dispatcher and have flat files.

Model replies are drafts. Every adopted change was reviewed, rewritten where needed and checked by the commands below. Verdicts come only from the verification engines.

## Outcomes

| Item | Change | Acceptance result |
|---|---|---|
| 1 SQL scope | `worker_sql_runner.py`: removed the hidden `Length > 0` constraints on caller, row and parameter strings; replaced the `with_` key check (sqlglot 25.34 uses `with`) with an allowlist of populated SELECT args plus a tree-wide node denylist including `With`/`CTE`/`Join`/`Union` | Live HTTP, no cache: empty-string bypass → `VIOLATED`, witness tenant `''` validated; CTE → `UNSUPPORTED`; `dev_sql_01` control → `PROVEN`. Reports: `review-20261211/*.after.json`, `review-20261211/controls/` |
| 1 Java scope | `openjml_adapter.py`: entrypoint matched on class-qualified name (or full signature) against completed proof blocks; exactly one match required, no whole-output fallback; INCONCLUSIVE with a specific reason otherwise | Live HTTP: `Missing.approve` → `INCONCLUSIVE` ("no completed OpenJML proof block matches"); `dev_oj_01` control → `PROVEN`. Parser test covers missing, wrong method and overloads |
| 1 Evaluator | `run_evaluation.py`: verifies manifest against `corpus_manifest.sha256` and every request hash before creating a verifier; posts the verified bytes; writes to `evidence/m3/runs/<run-id>/`; no longer calls `freeze_corpus()` or rewrites the M3-01 handoff | Edited fixture or manifest in a disposable copy → exit 3 before any verifier. Two clean replays (`replay-20261211-a`, `-b`): 0 false proofs, 15/15 held-out defects, 0 verdict changes against `evidence/m3/evaluation_results.json`; 53 frozen-input and historical-report files byte-identical (`checks/replay_snapshot_*.txt`) |
| 2 Dispatcher | Per-packet attempt directories reserved atomically; `reply.txt`, `draft.<ext>`, `record.json`, `packet.json`, `prompt.txt` kept apart; model digest, generation options, system and prompt hashes recorded; JSON drafts must parse; unknown `--only` IDs exit 2; packet IDs validated as safe directory names | `tests/test_ollama_dispatch.py` (14). CLI: `--only cli_chek` → exit 2; `cli_check` run twice → `attempt-001` and `attempt-002` both intact |
| 3 HTTP input | `api.py`: body read through `request.stream()` with a cumulative cap; JSON decoded with duplicate-key, NaN/Infinity and float-overflow rejection | Chunked oversized body stops after the second receive with `413`; seven ambiguous-JSON cases → `422 invalid_json`; valid requests unchanged |
| 4 Cache key | `cache.py`: `KAI-CACHE-V2` keys every validated request field in order (bundle files as hashes); documented in `docs/contracts/cache-key.md` | `tests/test_cache_key_v2.py` (35 with M4 tests): one test per dimension, a coverage test that fails on undocumented request fields, and `MISS, HIT, MISS` naming the new supplier/assumptions, plus `HIT, HIT` after a disk-cache restart |
| 5 Rego | OPA SHA-256 from the official release pinned; `worker/build_rootfs_m2.sh`; per-capability `/ready` (`readiness.py`); `KAI_WORKER_BASE` honoured by the runner | See `evidence/m5/M5-01/README.md`: staged digest mismatch explained (pycache); Rego cases pass on the staged image; `/ready` 200 → 503 naming `rego` → 200 |

Full suite in the pinned WSL environment: 97 passed, 0 failed (`checks/pytest_full_final.txt`). It was 10 failing in `tests/test_review_hardening.py` before the changes.

## Model draft dispositions

| Packet | Model | State | Disposition |
|---|---|---|---|
| `build-proof-scope/java` (earlier run) | qwen2.5-coder:14b | PROPOSED | Rejected: reproduced the short-name match and whole-output fallback, dropped most return fields |
| `build-20261211/http_input` (earlier run) | qwen2.5-coder:14b | PROPOSED | Idea of `parse_constant` adopted; rejected the rest: still read the whole body first, used `object_hook` (cannot see duplicate keys) and an invalid `scan_once` override |
| `build-20261211/dispatch_attempts` (earlier run) | qwen2.5-coder:14b | PROPOSED | Rejected: retry directories not atomic, did not fix the `<id>.json` collision between extracted JSON and the record |
| `build-cache-replay-20261211/draft` (earlier run) | qwen2.5-coder:14b | — | Not used: its prompt was corrupted by PowerShell (`System.Object[]` in every line) |
| `sql_domain` | qwen2.5-coder:14b | PROPOSED | Constraint removal matched; guard rejected: rejected keys whose value is empty, dropped the aggregate/subquery/NULL walk, indented the function into the class |
| `cache_key` | qwen2.5-coder:14b | PROPOSED | Superseded: added supplier, descriptions and assumptions but still hand-listed fields (missed `scope.entrypoint`) and sorted dependencies |
| `rego_build_recipe` | qwen2.5-coder:14b | PROPOSED | Structure adopted; fixed missing `/opt/opa` directory, relative paths after `cd`, merging into a non-empty staging dir, and added the OPA version check |
| `eval_replay` | qwen2.5-coder:14b | PROPOSED | Rejected: hashed re-serialized JSON instead of file bytes and compared against the whole `.sha256` line, so it could never pass; path containment did not resolve `..` |
| `review_proof_scope` | granite4.2:8b | PROPOSED | 6 findings, none actionable: removing `Length > 0` is the fix, not a defect; the allowlist rejects unknown keys by construction; ambiguous overloads returning INCONCLUSIVE is intended |
| `review_http_cache` | granite4.2:8b | PROPOSED | 6 findings, none actionable; each contradicted by code and passing tests (no append past the limit, `object_pairs_hook` applies at every depth, supplier is in the dumped request). Semantics and bounds stay in the key per M4-01 |
| `review_readiness` | granite4.2:8b | BLOCKED (output budget) | Partial reply: the /ready handler was outside its context; no actionable defect |

## Commands

```bash
# WSL, from /mnt/e/KAI, pinned Python with PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH=<rootfs-m0-v1>/opt/pylibs:src:.
python3.12 -m pytest -q -rA
python3.12 -m uvicorn kai_verifier.api:app --host 127.0.0.1 --port 8765
python3 scripts/http_replay.py --url http://127.0.0.1:8765 evidence/ollama/review-20261211/{sql_empty_string_bypass,sql_cte,java_missing_target}.request.json
python3.12 evaluation/run_evaluation.py --run-id replay-20261211-a   # and -b
bash worker/build_rootfs_m2.sh
KAI_WORKER_BASE=$HOME/.cache/kai-ready-test python3.12 scripts/check_ready_rego.py $HOME/.cache/kai-build/opa_linux_amd64_static
```

```powershell
# Windows host
py -3.11 scripts/ollama_dispatch.py --jobs evidence/ollama/improve-20261211/<packets>.json --run-id improve-20261211
```

## Open

- M5-01: rebuild rootfs-m0-v1 in staging, explain its drift, re-pin both images after review, enforce digests at worker start.
- M3-02: independent held-out corpus with a separate evaluation owner. The replays above re-run the original self-authored corpus only.
- Worker output is still capped after `communicate()` buffers it (review plan follow-up).
