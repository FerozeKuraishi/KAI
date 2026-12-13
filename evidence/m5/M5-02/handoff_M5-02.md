# Handoff M5-02 — Working CI Recipe, Container ADR & Three Workflow Runs

- **Ticket:** `M5-02`
- **State:** `DONE`
- **Files Owned:**
  - `docs/adr/0004-container-packaging-and-self-hosted-ci.md`
  - `ci/SELF_HOSTED_CI_RECIPE.md`
  - `ci/run_workflow_steps.sh`
  - `ci/github-actions-kai-gate.yml`
  - `docker-compose.yml`
  - `scripts/verify_m5_02_ci_workflow.py`

## Acceptance Evidence (`evidence/m5/M5-02/`)
Executed all three workflow scenarios over live TCP sockets via `scripts/verify_m5_02_ci_workflow.py` (`summary.json`):
1. **Ready service (`run1_ready_service.log`):** Passed (`exit 0`) across Java `strict_deductive`, SQL `strict_deductive`, and Terraform `allow_concrete_instance`.
2. **`KAI_API_URL` unset (`run2_unset_url.log`):** Failed (`exit 1`) with `::error::KAI_API_URL is not set. Please configure the repository variable.`
3. **Not-ready service returning `HTTP 503` on `/ready` (`run3_not_ready_service.log`):** Failed (`exit 1`) with `::error::KAI service did not become ready within 30 seconds.`
