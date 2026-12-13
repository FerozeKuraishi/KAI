# Handoff M5-06: Portable replay

- **Ticket:** `M5-06`
- **State:** `DONE`
- **Files owned:**
  - `scripts/serve.sh` (new): starts the service, with `KAI_ROOT` taken from the environment or the script location
  - `scripts/run_python.sh` (new): runs any replay, gate or test with the worker Python and `PYTHONPATH`, with no fixed checkout path
  - `scripts/start_workbench.sh`, `start_workbench.bat`
  - `scripts/run_m1_release_gate.py`, `scripts/verify_m4_live_ci.py`, `evaluation/run_evaluation.py`
  - `experiments/z3/run_m0_z3.py`, `experiments/openjml/run_m0_openjml.py`
  - `worker/runner.py` (`KAI_WSL_HOME` or the caller's home instead of a fixed user name), `worker/verify_m0_setup.py`
  - `tools/workbench/server.py`

## Hard-coded paths

`git grep -nIE "/mnt/e/KAI|/home/feroze|[Ee]:\\\\+KAI" -- ':!evidence' ':!*.md'` returns no matches. Recorded evidence under `evidence/` keeps its original paths and is not rewritten.

## Acceptance run (2026-12-13)

The repository was copied without `.git` to `/tmp/kai-m5-06-full` in WSL Ubuntu, with `KAI_ROOT` unset. Every step ran through `scripts/run_python.sh` from that copy. Log: [`full_portable_run.log`](full_portable_run.log).

| Step | Command | Result |
|---|---|---|
| M0 Z3 replay | `experiments/z3/run_m0_z3.py --run-id m5-06-full` | `M0-02_OK`, input hash `sha256:ed636145…` |
| M0 OpenJML replay | `experiments/openjml/run_m0_openjml.py --run-id m5-06-full` | `M0-03_OK` (the log keeps only the last four case lines) |
| M1 release gate | `scripts/run_m1_release_gate.py` | `M1_RELEASE_GATE_PASS` |
| M3 evaluation | `evaluation/run_evaluation.py --run-id m5-06-full` | `M3_EVALUATION_PASS`: 46 cases, 0 false proofs, held-out defects 15/15, witnesses 18/18; matches the recorded M3-01 metrics |
| Test suite | `-m pytest` | all 122 tests pass |

A shorter run of the M5-02 workflow checks plus the Z3 replay, the M1 gate and 44 tests at `/tmp/kai-m5-06-portable` is in [`portable_and_ci_run.log`](portable_and_ci_run.log).

## Limits

- Worker images must be installed under `KAI_WORKER_BASE` (default `~/.local/share/kai-worker`). The check used the installed images; it did not rebuild them.
- The command notes in the replay handoff templates now say `(cwd: repository root)` instead of naming a drive.
