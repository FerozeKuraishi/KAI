# KAI review and local model iteration plan

Prepared 2026-12-11 against commit `463ad3c` and the existing uncommitted documentation, CI and Ollama dispatcher changes.

## Review scope

Review the delivered engine and recorded Carbon/Claude work by inspecting source, commits, handoffs and local-model drafts. Commits use the shared author KAI Orchestrator, so individual authorship cannot be established from Git alone. Preserve existing work while correcting demonstrated defects. Local model suggestions require source review and executable evidence before adoption.

## Prioritized work

| Priority | Finding from source review | Action and completion evidence |
|---|---|---|
| P0 | SQL adds `Length(string) > 0` for callers, rows and parameters although the capability declares only non-null values. The CTE guard checks a version-sensitive AST key. | Reproduce an empty-string tenant bypass and CTE handling through HTTP. Remove hidden domain restrictions and reject unsupported AST constructs with the pinned parser. Verify valid tenant queries still prove and bypasses produce audited witnesses. |
| P0 | OpenJML output selection uses a short method name and falls back to whole output when no match exists. | Ask a local model to audit missing and ambiguous entrypoint evidence. Require evidence for the requested method before proof. Add a targeted missing/ambiguous-method check and rerun real Java verification. |
| P1 | The API reads the full body before applying its byte cap and ordinary JSON decoding silently accepts duplicate object keys. | Stream with a cumulative byte cap, reject ambiguous JSON, and check chunked oversized bodies plus normal requests through the application entry point. |
| P1 | The build report calls the original evaluation independent while the revised plan records implementer-authored cases. | Qualify the build report consistently. Preserve historical metrics as development observations. |
| Follow-up | Worker output is capped after `communicate()` buffers it. Image digest enforcement, readiness per capability, and reproducible OPA installation need further work. | Document as remaining hardening work with explicit acceptance checks. Avoid claiming this iteration establishes whole-service soundness or completes M5. |

## Local model workflow

1. Record this plan before dispatching implementation work.
2. Send small source-grounded packets through the existing `scripts/ollama_dispatch.py` using installed local coding models. Save packet files, input hashes and outputs under a new evidence directory.
3. Run direct verifier reproductions before editing. Have local models propose minimal patches and review their handling of existing inputs.
4. Apply reviewed changes. Submit the resulting diff and observed findings to another local-model review round. Resolve actionable feedback and document rejected suggestions.
5. Run focused engineering checks for these defects and direct HTTP verification with real isolated workers. Report exact outcomes and limitations. Ordinary test-suite execution remains outside KAI's verification decision path.

## Acceptance

Complete the scoped SQL, Java evidence, HTTP ingestion and reporting corrections with recorded before/after behavior, or record a concrete blocker for any unresolved item. Retain valid existing callers and conservative verdicts. Save the review disposition and exact commands with the local model evidence. Independent corpus evaluation and the remaining M5 tickets stay open.
