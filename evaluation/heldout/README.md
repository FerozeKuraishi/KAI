# M3-02 Independent Held-Out Evaluation Protocol & Runner

Per `KAI_IMPLEMENTATION_PLAN.md` (`M3-02`), an agent or adapter implementer **cannot** self-certify an independent held-out benchmark:
- The `M3-02` held-out corpus ($\ge 30$ cases across the 7 capabilities and 4 ground-truth classes: `correct`, `defective`, `unsupported`, `inconsistent`) must be authored by a human **Evaluation Owner** who has not inspected adapter source code, using only `docs/contracts/api-v1.md` and `docs/contracts/capabilities-v1.md`.
- Expected labels must remain outside the repository (or encrypted) until the release candidate commit and worker digests are frozen.

## How the Independent Evaluation Owner Runs M3-02

1. Place frozen request JSON files (`POST /v1/verifications` payloads) in an external directory or `evaluation/heldout/cases/` and record their SHA-256 manifest + unsealed labels JSON (`manifest.json`).
2. Freeze the release candidate commit and verify `/ready` returns `200`.
3. Run the sealed-manifest evaluator:
   ```bash
   bash scripts/run_python.sh evaluation/heldout/run_heldout_adjudication.py \
     --manifest /path/to/unsealed_heldout_manifest.json \
     --cases-dir /path/to/heldout_cases \
     --run-id m3-02-rc1
   ```
4. Results are written to `evidence/m3/heldout/<run-id>/evaluation_results.json`, and the Evaluation Owner records human sign-off in `evidence/approvals/M3-02_corpus_adjudication.md`.
