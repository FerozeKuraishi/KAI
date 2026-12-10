# KAI — Project Identity and Naming Decision

**Status:** Adopted  
**Decision:** Rename FormalVerify to KAI  
**Product:** Headless formal verification service

## 1. Project name

The project is named **KAI** (解), inspired by *Genjutsu Kai* from Naruto — the release of an illusion through the disruption of its underlying mechanism.

The metaphor is intentional: AI-generated software can appear correct, and passing selected tests can create confidence without establishing universal correctness. KAI introduces independent, machine-checkable reasoning to establish properties or expose counterexamples within an explicitly defined scope.

**Primary tagline:** AI generates. KAI verifies.

**Secondary tagline:** Break the illusion of correctness.

**Engineering principle:** Evidence, not assumptions.

KAI is a proper name, not an acronym. Do not invent an expansion for it.

## 2. Product definition

KAI is an independent, API-first formal verification engine. Given an artifact, its expected properties, relevant dependencies, execution semantics and assumptions, KAI attempts to establish whether each property holds or returns a counterexample when it can determine a violation.

KAI is not a code generator, an AI code reviewer, a repair agent, a UI product or a conventional test runner. Its core verification decisions must be backed by appropriate verification engines, not an LLM's opinion.

The existing project hypothesis, `FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md`, remains the technical baseline. This document supersedes its naming and branding only; it does not expand or replace its technical scope.

## 3. North star

Traditional testing evaluates selected executions. Passing tests may leave untested defects undiscovered.

Formal verification attempts to establish a property or find a counterexample, where the method can decide it.

**The guarantee is always subject to the correctness of the specification, model and assumptions.** KAI must never imply that arbitrary software is universally correct, that every conceivable failure has been enumerated, or that all conventional tests can always be replaced.

Report proven properties, violated properties with concrete counterexamples where available, and inconclusive or unsupported obligations separately. Distinguish bounded verification, deterministic validation and executed tests from unbounded formal proof. Never report an unsupported, timed-out or unknown result as proven.

## 4. Naming conventions

| Context | Convention |
|---|---|
| Product and documentation | KAI |
| Full descriptive name | KAI — Formal Verification Engine |
| Suggested repository | `kai` |
| Suggested service / container | `kai-verifier` |
| Suggested Python package, if applicable | `kai_verifier` |
| Suggested CLI, if one is needed | `kai` |
| Verification API | `POST /v1/verifications` (retain existing contract) |
| Optional log / metric namespace | `kai` |
| Project identity document | `KAI_PROJECT_IDENTITY.md` |

These are proposed internal identifiers, not a claim that external package, domain or trademark names are available. Preserve existing public interfaces and compatibility unless explicitly approved.

## 5. Scope remains unchanged

KAI is a headless endpoint-based verifier with pluggable adapters for Java, SQL, PL/SQL, PL/pgSQL, ORM/database interfaces, Terraform, JSON, YAML and OPA Rego, with additional artifact types subject to the existing technical roadmap. Support and assurance levels must be stated per adapter; listing an artifact type is not a claim that general formal verification of that type has already been implemented.

## 6. Instructions to the IDE agent

1. Read this identity decision and the existing v0.4 API project hypothesis together.
2. Treat KAI as the canonical product name in new source, documentation, examples and service metadata.
3. Inspect the repository for existing `FormalVerify` references and distinguish branding from functional identifiers, dependencies and API contracts.
4. If implementation already exists, propose a minimal rename plan; do not silently break imports, package coordinates, container consumers, persistent data or public interfaces. Do not change third-party tool names.
5. If starting a new repository, use the suggested identifiers where practical and preserve the endpoint-based architecture.
6. Update the README and project hypothesis title/branding, recording the naming decision in an ADR if the repository maintains ADRs. Preserve the original technical decisions and milestones.
7. Keep the mathematical trust boundary intact: the name is branding, not a promise of unconditional correctness.
8. Continue with the existing implementation milestone after the naming update. Do not add a UI, AI generation, automated repair or new services merely because of the rename.

## 7. README introduction

> **KAI — Formal Verification Engine**
>
> AI generates. KAI verifies.
>
> KAI is an independent, API-first verification service that uses formal reasoning to establish specified properties of software and configuration artifacts or expose counterexamples. It reports the scope, assumptions and limitations of every result, separating proven, violated and inconclusive obligations.

---

*Break the illusion of correctness.*
