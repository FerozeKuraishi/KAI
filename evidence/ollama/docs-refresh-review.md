# Docs refresh with local Ollama drafting: review record

```text
Ticket and state: Docs refresh (README, plan, CI example), applied 2026-12-10. Not a verification ticket.
Inputs: review findings on README.md and KAI_IMPLEMENTATION_PLAN.md; packets in docs-run-00N/packets*.json
Changed files: README.md, KAI_IMPLEMENTATION_PLAN.md, ci/github-actions-kai-gate.yml, scripts/ollama_dispatch.py (new)
Models: qwen2.5-coder:14b (README, CI workflow, Ollama section), granite4.2:8b (plan status, M3-02/M5 tickets); Ollama 0.40.21, RTX 5060 Ti 16 GB
Commands: py -3.11 scripts/ollama_dispatch.py --jobs <packets> --run-id docs-run-00N --max-parallel 1..3
```

| Packet | Rounds | Outcome | Applied as |
|---|---|---|---|
| ci_workflow | 2 | r1 dropped `actions/checkout` and had a readiness check that could never fail; r2 fixed both | r2 verbatim; YAML parsed, 7 steps |
| readme | 2 | r1 had a duplicate title, instruction text pasted into the document and a wrong example report; r2 fixed some findings and dropped the report and the M1 command | Rewritten by the orchestrator from r2 and the checked facts |
| plan_ollama | 1 | Generic: placeholder models, `bash` fence for a PowerShell command, none of the run's problems | Rewritten by the orchestrator, adding the problems observed in this run |
| plan_status | 2 | r1 blocked: the reasoning model used its whole output budget; r2 (`think: false`) had wrong handoff paths and the wrong M0-04 approver | Status table built from the handoff paths; gates text corrected |
| plan_tickets | 3 | r1 blocked (reasoning); r2 reused the M3-01 freeze for M3-02 and made untestable claims; r3 applied about half of the 8 findings | Rewritten by the orchestrator from r3 |

Observations for later runs (recorded in the plan's Ollama section):
- granite4.2 reasons by default; without `think: false` it spent the whole output budget before answering.
- A different `num_ctx` for the same model forces a reload.
- PowerShell `ConvertTo-Json` turns a one-item array into an object; the dispatcher now accepts both.
- Both models copied instruction text from the facts into their output.
- Revision rounds applied only part of the review findings. Short structured outputs (the YAML) converged; long documents did not.
