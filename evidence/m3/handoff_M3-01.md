# M3-01 Handoff Record

```text
Ticket and state: M3-01 DONE (MILESTONE M3 PASSED)
Inputs and prerequisite handoff IDs: M1-05 DONE, M2-01..M2-05 DONE
Changed files or proposed patch: evaluation/build_frozen_corpus.py, evaluation/run_evaluation.py, evaluation/corpus_manifest.json, evaluation/corpus_manifest.sha256, evaluation/cases/*.json (46 frozen cases), evidence/m3/evaluation_results.json, evidence/m3/evaluation_report.md, evidence/m3/handoff_M3-01.md
Commands run, tool versions, working directory or image digest:
  - wsl -d Ubuntu --exec ... python3.12 evaluation/run_evaluation.py (cwd: /mnt/e/KAI)
  - Worker images: rootfs-m0-v1 (sha256:1311f7ae635fd7938320b97440adaccb1566d7f86ce28379f0daad2319cf9b4f) & rootfs-m2-v1 (sha256:fbea381f9c3c1f97f23dfcac27dad8a171f6f06635ebdc7886e0ec3d03e85e1d)
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
  - Frozen corpus size & split / >=40 total, >=30 held-out / 46 total (12 dev + 34 held-out), manifest=sha256:52ce9275274b523b4d9667ac99f7f41740c6804405bed0cef45662c9cd18c3b9 / evaluation/corpus_manifest.json
  - False proof claims / 0 / 0 across all 46 cases / evidence/m3/evaluation_results.json
  - Held-out defect detection (KAI vs equal-budget baseline) / measured / KAI 15/15 vs baseline 6/15 / evidence/m3/evaluation_report.md
  - Witness validity / 100% / 18/18 / evidence/m3/evaluation_results.json
Limitations, unresolved decisions or blocker:
  - Zero post-evaluation adapter repairs were needed; held-out split remains uncontaminated.
Next eligible ticket and what its owner needs:
  - M4-01 (Version the contract and add a CI gate) is RELEASED. Supply evidence/m3/evaluation_report.md and reviewed capabilities.
```
