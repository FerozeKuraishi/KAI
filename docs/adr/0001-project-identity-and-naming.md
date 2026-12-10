# ADR 0001: Project Identity and Naming Conventions

- **Status:** Accepted
- **Date:** 2026-12-09
- **Milestone:** M0-01

## Context

The technical hypothesis baseline originated under the working title `FormalVerify` (`FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md`). `KAI_PROJECT_IDENTITY.md` adopts **KAI** (解) as the canonical product name without expanding or altering the technical scope or mathematical trust boundary.

## Decision

1. Use **KAI** (proper name, never expanded as an acronym) for product branding, documentation, reports, and service metadata.
2. Use `kai_verifier` for the Python package namespace (`src/kai_verifier/`) and `kai-verifier` for the headless verification service and container/worker identifiers.
3. Retain the historical filename `FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md` while updating its heading to reflect KAI branding and preserving all technical decisions verbatim.
4. Keep KAI strictly headless and verification-engine-backed: no LLM participates in the verification decision path, and naming never implies unconditional correctness beyond declared specifications, models, and assumptions.
