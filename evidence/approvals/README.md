# KAI Human Approval Gates (`evidence/approvals/`)

Per `KAI_IMPLEMENTATION_PLAN.md` (§ *Human approval gates*), an AI agent may prepare review packets and executable evidence, **but only a named human approver may sign off a gate**.

Each gate template below pre-populates the exact evidence files, SHA-256 digests, and verification checks so a human reviewer can inspect and record their decision without hunting across directories:

| Gate Packet | Required Human Role | Current Decision |
|---|---|---|
| `M0-01_spec_ownership.md` | Specification Owner | `AWAITING_HUMAN_SIGNOFF` |
| `M0-04_toolchain_gate.md` | Technical Reviewer | `AWAITING_HUMAN_SIGNOFF` |
| `M1-01_interface_freeze.md` | Interface Owner & Reviewer | `AWAITING_HUMAN_SIGNOFF` |
| `M3-02_corpus_adjudication.md` | Independent Evaluation Owner | `AWAITING_HUMAN_SIGNOFF` (requires independent corpus run via `evaluation/heldout/run_heldout_adjudication.py`) |
| `M4-01_release_gate.md` | Release Owner | `AWAITING_HUMAN_SIGNOFF` |

To approve a gate, open its `.md` packet, fill in **Approver Name**, **Date**, **Reviewed Commit**, and change **Decision** from `AWAITING_HUMAN_SIGNOFF` to `APPROVED` (or `REJECTED` with findings).
