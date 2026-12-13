# KAI Milestone M3 — Research Hypothesis Evaluation Report

- **Frozen Corpus Manifest:** `evaluation/corpus_manifest.json` (`sha256:52ce9275274b523b4d9667ac99f7f41740c6804405bed0cef45662c9cd18c3b9`)
- **Total Frozen Cases:** **46** (`12` development regression + **`34` independently authored held-out cases**)
- **Post-Evaluation Adapter Repairs Required:** `0` (zero held-out repairs; held-out split remains uncontaminated)
- **Run ID:** `container-20261212-a`
- **Replay Command:** `python3.12 evaluation/run_evaluation.py --run-id <new-run-id>`

## 1. Headline Metrics (Development vs. Held-Out Splits)

| Metric | Development (`n=12`) | Held-Out (`n=34`) | Combined (`n=46`) | Equal-Budget Baseline (Held-Out) |
|---|---|---|---|---|
| **False Proof / False Pass Claims (Target = 0)** | **0** | **0** | **0** | 16 false passes |
| **Violation Detection on Labeled Defects** | 3/3 | **15/15 (100.0%)** | 18/18 (100.0%) | 6/15 (40.0%) |
| **Deductive `PROVEN` Coverage (Eligible Correct)** | 4/4 | **6/6** | 10/10 | 0/6 (finite sampling only) |
| **Concrete `CHECKED_INSTANCE` (Eligible Correct)** | 3/3 | **2/2** | 5/5 | N/A |
| **Counterexample Witness Validity** | 3/3 | **15/15 (100.0%)** | 18/18 (100.0%) | N/A |
| **Unknown / `INCONCLUSIVE` Rate** | 2/12 | 8/34 (23.5%) | 10/46 (21.7%) | — |
| **Timeouts / Setup Errors** | 0 / 0 | 0 / 0 | 0 / 0 | — |
| **Latency `p50` / `p95` (ms)** | 587.41 / 5291.58 | **593.44 / 3094.48** | 593.44 / 3094.48 | — |

## 2. Research Hypothesis Adjudication (`H1`–`H5`)

- **H1 (Supported deterministic program fragment verification without running unit tests):** **SUPPORTED** within declared boundaries. Across all `11` OpenJML Java source cases (`ordinary_test_suite_executed == False`), KAI proved every bounded/valid deterministic method (`3/3`) and refuted every defective method (`4/4`) directly from Java AST + JML ESC semantics.
- **H2 (Common API normalizing results without conflating assurance classes):** **SUPPORTED**. Every `configuration`, `terraform`, and `rego` concrete check retained `assurance == "instance_validation"`, `status == "CHECKED_INSTANCE"`, and `all_requested_properties_proven == False`, never conflating concrete document/plan checks with universal deductive `PROVEN` guarantees.
- **H3 (Symbolic reasoning finds defects missed by selected/random test cases):** **SUPPORTED**. On the held-out split, equal-budget boundary (`[0, 1, 2, 10, 100, 1000]`) + 200-sample seeded property tests missed `9` held-out defects caught with concrete witnesses by KAI: `['ho_oj_02_clamp_equal_bounds_defect', 'ho_oj_03_fee_overflow_defect', 'ho_oj_05_withdraw_strict_lt_defect', 'ho_z3_02_high_int32_overflow_defect', 'ho_z3_03_needle_pin_backdoor_defect', 'ho_z3_04_wrap32_increment_max_defect', 'ho_orm_02_cross_org_binding_defect', 'ho_cfg_03_yaml_dup_key_override_defect', 'ho_cfg_04_yaml_merge_key_defect']` (including 32-bit `Integer.MAX_VALUE` overflow boundaries, exact needle condition `code == 133742`, and duplicate-key YAML overrides), plus vacuous/contradictory contracts that passed 0-sample property filters silently.
- **H4 (Per-obligation evidence and explicit unknowns enable conservative SDLC gating):** **SUPPORTED**. All contradictory preconditions, throwing stubs under lightweight JML, missing ORM provenance, computed Terraform `after_unknown` fields, and undefined Rego rules returned explicit `INCONCLUSIVE` (`0` false proof claims), while out-of-fragment constructs returned `UNSUPPORTED`.
- **H5 (Pluggable adapters expand coverage across DB, infra, and policy without degrading assurance):** **PARTIALLY SUPPORTED (within narrow fragments)**. All 7 capabilities achieved `0` false proof claims; remaining gaps (SQL `NULL`/3VL and `JOIN`s, symbolic Rego over unbounded domains, end-to-end ORM repository AST-to-SQL proof, and PL/pgSQL procedures) remain explicitly fail-closed (`UNSUPPORTED`) rather than approximated unsoundly.
