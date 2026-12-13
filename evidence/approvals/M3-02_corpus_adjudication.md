# Gate Review Packet: `M3-02` Independent Held-Out Corpus & Adjudication

- **Required Role:** Evaluation Owner (Named Human, independent of adapter implementers)
- **Approver Name:** `<pending>`
- **Date:** `<pending>`
- **Decision:** `AWAITING_HUMAN_SIGNOFF`

## Prerequisite Action
1. Author $\ge 30$ held-out cases independently from `docs/contracts/api-v1.md` and `docs/contracts/capabilities-v1.md` without inspecting `src/kai_verifier/adapters/`.
2. Freeze manifest + release candidate commit, then execute `evaluation/heldout/run_heldout_adjudication.py` (see `evaluation/heldout/README.md`).
3. Confirm `false_proof_claims == 0` in `evidence/m3/heldout/<run-id>/evaluation_results.json` and record sign-off here.
