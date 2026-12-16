# KAI formal verification engine implementation plan

**Current state: M0–M5 are recorded DONE by agents; human approval and an independent evaluation are outstanding.** Every ticket from M0-01 to M5-07 has a `DONE` handoff, but each gate was reviewed by an agent role and the M3-01 corpus was written by the implementing agent. Review packets for each gate are ready in `evidence/approvals/`, all `AWAITING_HUMAN_SIGNOFF`. The next work is the [human approval gates](#human-approval-gates), including re-pinning the worker images, and [M3-02](#m3-02--evaluate-an-independently-authored-held-out-corpus). When this plan is reused for a fresh build, M0-01 is still the only ticket ready at the start: the first deliverable is a repeatable experiment showing what Z3 can establish about an expression model and what OpenJML can establish about actual Java source, and API implementation starts after that evidence exists and the M1 interface proposal has been reviewed.

Use **KAI** for the product name. The proposed implementation uses Python 3, FastAPI, Pydantic, Z3, and a subprocess-based OpenJML adapter in an isolated Linux worker. Record the versions that actually work in M0. The paths and ticket boundaries below are proposed working conventions. The technical requirements and naming decision come from the [v0.4 project brief](FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md) and [KAI identity decision](KAI_PROJECT_IDENTITY.md).

## Dispatch order

| Milestone | Assignments | Evidence required to advance |
|---|---|---|
| M0 · Establish the toolchain | M0-01 → M0-02 and M0-03 in parallel → M0-04 | Reproducible Z3 and OpenJML runs, unchanged approved contract, classified negative controls |
| M1 · Deliver the headless API | M1-01 schema review → M1-02 shared core → M1-03 and M1-04 in parallel → M1-05 endpoint and release checks | Both real engines reachable through the API, per-obligation evidence, conservative results on failure paths |
| M2 · Extend coverage | After M1-05, integrate M2-01 through M2-04 one adapter at a time. M2-05 depends on M2-01. M2-06 is conditional research. | Each advertised fragment has a capability declaration, positive and negative controls, evidence, and a documented assurance class |
| M3 · Evaluate | M3-01 uses the integrated release and a frozen corpus. M3-02 repeats the evaluation on a held-out corpus authored and adjudicated independently of the implementers. | Reproducible measurements, reviewed false claims and witness validity; human-approved labels |
| M4 · Integrate | M4-01 uses the reviewed release and evaluation report | Versioned CI policy, reproducible provenance and tested cache invalidation |
| M5 · Harden | M5-01 through M5-07 can run in parallel with separate write paths; M5-07 first if new adapters are planned | Reproducible images, working CI recipe, complete core and auth tests, specified cache key, portable replay |

One person or agent can take successive roles. Give concurrent agents different write paths. The integration owner merges their work, owns shared interfaces, and records which gates have passed. Agents can prepare gate reviews, but only a named person approves a gate (see [Human approval gates](#human-approval-gates)). Preserve each run's evidence under a distinct run ID.

## Status

Recorded on 2026-12-10 from the handoffs in `evidence/`; M5 rows added on 2026-12-13. Engineering state is the handoff label; human approval is tracked separately under [Human approval gates](#human-approval-gates).

| Ticket | Engineering state | Handoff | Commit | Human approval |
|---|---|---|---|---|
| M0-01 | DONE | `evidence/m0/setup/handoff_M0-01.md` | 114a141 | Awaiting (stronger JML contract) |
| M0-02 | DONE | `evidence/m0/z3/run-001/handoff_M0-02.md` | 114a141 | n/a |
| M0-03 | DONE | `evidence/m0/openjml/run-001/handoff_M0-03.md` | 114a141 | n/a |
| M0-04 | DONE | `evidence/m0/handoff_M0-04.md`, `evidence/m0/review.md` | 114a141 | Awaiting |
| M1-01 | DONE | `evidence/m1/handoff_M1-01.md` | 108fbb8 | Awaiting |
| M1-02 | DONE | `evidence/m1/handoff_M1-02.md` | 108fbb8 | n/a |
| M1-03 | DONE | `evidence/m1/handoff_M1-03.md` | 108fbb8 | n/a |
| M1-04 | DONE | `evidence/m1/handoff_M1-04.md` | 108fbb8 | n/a |
| M1-05 | DONE | `evidence/m1/release/handoff_M1-05.md` | 108fbb8 | n/a |
| M2-01 | DONE | `evidence/m2/handoff_M2-01.md` | b441b39 | n/a |
| M2-02 | DONE | `evidence/m2/handoff_M2-02.md` | b441b39 | n/a |
| M2-03 | DONE | `evidence/m2/handoff_M2-03.md` | b441b39 | n/a |
| M2-04 | DONE | `evidence/m2/handoff_M2-04.md` | b441b39 | n/a |
| M2-05 | DONE | `evidence/m2/handoff_M2-05.md` | b441b39 | n/a |
| M2-06 | Not started | — | — | n/a |
| M3-01 | DONE (self-assessed) | `evidence/m3/handoff_M3-01.md`, `evidence/m3/evaluation_report.md` | 12b2946 | Awaiting |
| M3-02 | Not started | — | — | Required |
| M4-01 | DONE | `evidence/m4/handoff_M4-01.md` | 6897c74 | Awaiting |
| M5-01 | DONE (re-pin pending) | `evidence/m5/M5-01/handoff_M5-01.md`, `evidence/m5/M5-01/README.md` | aa3c0ce | Required to re-pin `worker/image-lock.json` |
| M5-02 | DONE | `evidence/m5/M5-02/handoff_M5-02.md` | aa3c0ce | n/a |
| M5-03 | DONE | `evidence/m5/M5-03/handoff_M5-03.md` | aa3c0ce | n/a |
| M5-04 | DONE | `evidence/m5/M5-04/handoff_M5-04.md` | aa3c0ce | n/a |
| M5-05 | DONE | `evidence/m5/M5-05/handoff_M5-05.md` | aa3c0ce | n/a |
| M5-06 | DONE | `evidence/m5/M5-06/handoff_M5-06.md` | aa3c0ce | n/a |
| M5-07 | DONE | `evidence/m5/M5-07/handoff_M5-07.md` | aa3c0ce | n/a |

**M5 notes.** The worker images rebuild reproducibly at a fixed path (`evidence/docker/build-20261212/digest_check.txt`), but `worker/image-lock.json` still holds the M0–M4 digests until a reviewer approves the re-pin. The worker start digest check runs only when `KAI_ENFORCE_ROOTFS_DIGEST=1` is set; since 2026-12-13 it also works inside the container (`evidence/docker/build-20261213/`). The new `--staging` mode of `worker/build_rootfs.sh` has not yet been run. The suite has 122 tests and passes in WSL and from a fresh path (`evidence/m5/M5-06/`).

**Caveat.** The M3-01 corpus (12 development and 34 labelled held-out cases) was generated by the implementing agent in the same commit as the evaluation, so its held-out labels were visible to the implementer. Treat the M3-01 results as a development evaluation until M3-02 passes.

## Human approval gates

An agent may prepare a review packet but cannot approve a gate. Each approval is recorded in `evidence/approvals/<gate-id>.md` with the approver's name, the date, the commit and digests reviewed, and the decision. Until it is recorded, downstream work may continue, but its results are provisional and must not be presented as released.

| Gate | Approver | Status |
|---|---|---|
| M0-01 stronger JML fixture contract and specification ownership | Specification owner | Awaiting |
| M0-04 gate decision | Reviewer | Awaiting |
| M1-01 interface freeze | Interface owner and reviewer | Awaiting |
| M3 corpus labels and held-out authorship | Evaluation owner, independent of implementers | Awaiting (M3-02) |
| M4 release that a caller gates on | Release owner | Awaiting |

## Hand a ticket to a local agent

For an agent with workspace and terminal tools, give it this prompt from the project root. Change the ticket ID on subsequent assignments and attach the prerequisite handoff.

> Take ticket M0-01 from KAI_IMPLEMENTATION_PLAN.md. Read KAI_PROJECT_IDENTITY.md, FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md, the shared instructions, and the assigned ticket. Inspect the workspace and prerequisite evidence. Work only on that ticket. Run the specified checks in the permitted environment and return the handoff record. If an input, tool, or review is missing, identify it and say exactly how to resume.

Plain local Ollama models draft text; they do not run checks. Use `scripts/ollama_dispatch.py` to send them work packets in parallel and record every reply. An orchestrator (a person or a tool-enabled agent) writes the packets, reviews each draft, sends a revision packet with specific findings when a draft is wrong, applies the accepted text, and runs the ticket's checks. Run `ollama list` to find installed models. [Ollama chat API](https://docs.ollama.com/api/chat), [context settings](https://docs.ollama.com/context-length)

**Packets.** A packet file is a JSON list with one object per ticket or sub-task:

| Field | Meaning |
|---|---|
| `id` | Unique packet ID; names the output files |
| `model` | Installed model tag |
| `task` | The instruction, including the exact output shape |
| `context_files` | Project-relative files included verbatim |
| `context_snippets` | `{"label", "text"}` excerpts, such as one plan section |
| `facts` | Facts the orchestrator has checked against the repository |
| `num_ctx` / `num_predict` | Context and output budgets (defaults 16384 / 4096) |
| `think` | `false` for reasoning models unless the reasoning is wanted; it consumes the output budget |
| `extract` | Fence language (e.g. `yaml`): save the single fenced block as `<id>.<ext>` |

Give a model only the excerpts it needs and state facts explicitly; a small model copies instruction text into its output when facts and instructions are mixed, so phrase facts as content and keep directions in `task`. A revision packet attaches the previous draft as a context file and lists each review finding as a fact.

```json
[
  {"id": "M2-02-draft", "model": "qwen2.5-coder:14b", "num_ctx": 16384, "num_predict": 4096,
   "context_files": ["docs/contracts/capabilities-v1.md"],
   "context_snippets": [{"label": "ticket M2-02", "text": "### M2-02  Validate concrete JSON and YAML ..."}],
   "facts": ["Pinned parser: ruamel.yaml 0.18.6 (YAML 1.2)"],
   "task": "Propose the adapter module. Return one ```python block.", "extract": "python"},
  {"id": "M2-02-handoff", "model": "granite4.2:8b", "num_ctx": 16384, "num_predict": 2000, "think": false,
   "context_snippets": [{"label": "handoff template", "text": "Ticket and state: ..."}],
   "task": "Draft the handoff record skeleton with every unexecuted check marked PROPOSED."}
]
```

**Run.** From the project root on the Windows host:

```powershell
py -3.11 scripts/ollama_dispatch.py --jobs packets.json --run-id run-001 --max-parallel 2
```

Use `--only <id> ...` to rerun selected packets. In PowerShell, write packet files with `ConvertTo-Json -InputObject @($packets)`; piping a one-element array produces a single object, which the dispatcher also accepts.

**Outputs.** Each packet writes `evidence/ollama/<run-id>/<id>.md` (raw reply), `<id>.json` (model, input hashes, prompt hash, token counts, duration, `done_reason`, state), `<id>.thinking.txt` when the model returned reasoning, and the extracted block when requested. `PROPOSED` means a complete reply within budget. `BLOCKED` means the pre-flight size estimate exceeded the context, the reply hit its output budget, usage data was missing, or the expected fence was absent. Split a blocked packet, raise its budget or set `think: false`; never accept its partial output.

**Parallelism.** Different models run at the same time when their weights and context caches fit in GPU memory; otherwise Ollama queues or offloads them. With `OLLAMA_NUM_PARALLEL=1`, requests to the same model queue. Keep `num_ctx` identical for all packets sent to one model: a different value reloads the model. Check placement with `ollama ps` and memory with `nvidia-smi`. Pair a larger coding model with a smaller writing model rather than two large ones.

**Rules.** An Ollama reply is always a `PROPOSED` draft. The orchestrator verifies every fact against the repository before applying it and records review findings in the revision packet. A tool-enabled agent runs the ticket's checks and attaches observed evidence before the handoff can say `DONE`. An Ollama reply never decides a verification obligation. Keep each run's packets and outputs under a distinct run ID.

## Shared instructions

1. Read the ticket's prerequisites. Each ticket owns only its listed outputs. Record design choices about semantics and trust in short architecture decision records (ADRs). Use the names `kai_verifier` for the Python package and `kai-verifier` for the service. Keep the service headless. Ollama can help build it. Only the declared verification engine and its checked evidence can decide an obligation.
2. Keep the independent specification, submitted artifact, assumptions, and actual tool output identifiable by hash. Record who or what supplied the approved contract. Do not let an implementation agent weaken a contract, infer new required behavior from a test, replace the source with a hand model, or turn a stub into a verified dependency.
3. For each obligation, define admissibility **A**, implementation or declared model semantics **T**, and property **P**. Check feasibility of A, feasibility and coverage of modeled executions, and reachability of the assertion or its guard. Then ask whether **A ∧ T ∧ ¬P** is satisfiable, or collect the native verifier's corresponding assertion result. Account for integer width, overflow, exceptional exits, side effects, and dependencies in scope. State termination or liveness separately when relevant. Record any unmodeled behavior that affects the claim.
4. Run agent-generated code and untrusted artifact processing in an isolated worker, starting in M0. Preserve exact inputs and record actual commands and outputs. A tool's exit code, a plausible witness from an LLM, or a fixture's expected label alone cannot establish a result. Keep ordinary application tests outside the verification decision path.
5. Return one handoff per ticket. Use `PROPOSED` for an unexecuted patch, `DONE` when the acceptance checks have evidence, and `BLOCKED` with the failed step and smallest action needed to resume. These labels describe engineering work. KAI's property verdicts are specified in M1-01.

```text
Ticket and state:
Inputs and prerequisite handoff IDs:
Changed files or proposed patch:
Commands run, tool versions, working directory or image digest:
Checks: case / expected / observed / evidence path (stdout, stderr, exit, hashes):
Limitations, unresolved decisions or blocker:
Next eligible ticket and what its owner needs:
```

## M0  Establish the toolchain

### M0-01  Prepare the isolated environment and freeze the contract

**Owner and inputs.** Toolchain owner. Use both project documents, especially brief §§8, 11–12. This is the only ticket ready at project start.

**Work.** Inventory available Python, Z3, OpenJML, its compatible JDK and backend solver, and an isolation runtime. Prefer Linux or WSL2 for tooling. Separate dependency acquisition and image construction from offline verification runs. Pin working dependencies and the worker image by digest. Prepare a runner that receives immutable inputs without host mounts, starts a non-root process with read-only inputs and disposable scratch space, and enforces CPU, RAM, wall-time, process, and output limits. Disable worker networking and exclude host secrets. Clean up after success, timeout, and failure.

Keep the API and trusted worker launcher outside each job's isolation boundary. Dispatch every solver and artifact parser, including Z3, SQL and OPA, into a bounded ephemeral worker. For the local MVP, the trusted launcher may run on the host and use the container runtime CLI. Transfer bounded input and output through streams, stage inputs read-only, drop capabilities and enable no-new-privileges. Keep runtime sockets inaccessible to the API container and all workers. Pin a base compatible with the selected OpenJML distribution and test native libraries with the chosen scratch mount restrictions. Record capability-specific image digests so later tool additions preserve earlier replay environments.

Initialize Git if absent, add `.gitignore` and `.gitattributes` for LF text in project-owned source, and create the minimal Python project metadata and dependency lockfile for the experiments. Inventory host and worker tools separately and detect executable shims through actual version probes. Apply KAI branding and add the identity document's README introduction during setup.

Define bundle hashing once in `docs/contracts/bundle-hashing.md` and reuse it in M1. Preserve submitted bytes exactly. A proposed format is SHA-256 over a version prefix, file count, and records sorted by UTF-8 path bytes, with each record containing a fixed-width path length, validated POSIX relative path, fixed-width content length and raw bytes. Specify byte order and reject duplicate paths, traversal and ambiguous aliases. Hash artifact and spec bundles separately. Record entrypoint and other semantic options in the request identity. CRLF and LF inputs have distinct hashes. Test hash agreement across host and worker, plus changed-line-ending, Unicode-path and reordered-file cases. Project checkout conventions must never rewrite submitted artifacts during verification.

Copy the independently supplied §8 contract into a supported JML layout. Preserve the literal JML keywords `\result` and `\nothing`. Record the source, contract digest, entrypoint, and property ID. Prepare two versions of `Authorization.approve(int limit, int reserved, int amount)` that differ only in the return expression. The precondition is `0 <= reserved && reserved <= limit && 0 < amount`, the result must equal `amount <= limit - reserved`, and the method may modify nothing. Give the deliberately unsupported call and the contradictory precondition their own labeled fixtures and hashes.

Add an unchecked-exception stub and record how the pinned tool treats the original lightweight contract. An `ensures` clause applies to normal returns. Define a separately versioned fixture contract with explicit exception behavior, such as a supported `normal_behavior` case or `signals_only \nothing`, when the intended claim requires normal completion. Record specification-owner approval of that stronger requirement, then use its identical hash across the correct, defective and throwing bodies. Until approved, the stronger fixture is an experiment. Check normal-return reachability and disclose Java Error and termination coverage. [OpenJML exception specifications](https://www.openjml.org/tutorial/SpecifyingExceptions)

**Outputs and acceptance.** Own `worker/`, `fixtures/authorization/`, the initial semantics and isolation ADRs in `docs/adr/`, `docs/contracts/bundle-hashing.md`, the Git initialization and root project metadata, README introduction, branding edits, and the `evidence/m0/setup/` record. Demonstrate the effective isolation settings and resource limits, capture tool/version probes inside the worker, and publish a fixture manifest with hashes and expected results marked as expectations. Handoff supplies the runner invocation, image identity, fixture paths, and contract digest. Once the shared isolation and fixtures are ready, release each experiment as its engine becomes available. Record any missing tool, its failed probe, and resume instructions. M0 review requires both engines.

### M0-02  Check the expression model with Z3

**Owner and inputs.** Z3 agent, after the M0-01 Z3 setup is ready. Use the pinned worker, fixture manifest, and brief §8.

**Work.** Implement the small expression experiment in `experiments/z3/`. Use the §8 mathematical-integer constraints, including Java `int` upper bounds. Explain why `limit - reserved` stays in range for this domain. Check that the domain is satisfiable. Ask for a mismatch with `amount <= limit`, then with `amount <= limit - reserved`. Add the contradictory precondition as a vacuity control.

**Acceptance.** Under `evidence/m0/z3/<run-id>/`, save inputs, hashes, command, version, stdout, stderr and exit status. The expected outcomes are SAT with a model for the defective expression and UNSAT for the corrected expression. Evaluate the returned witness against both expressions. The inconsistent domain must produce a non-pass. Record actual outcomes, even on disagreement. Label every result as applying to the expression model.

### M0-03  Check actual Java source with OpenJML

**Owner and inputs.** Java agent, after the M0-01 OpenJML setup is ready. Use the same fixture manifest, runner and approved contract. Own `experiments/openjml/` and `evidence/m0/openjml/<run-id>/`.

**Work.** Invoke the pinned OpenJML static checker in ESC mode on each actual Java body. Show how the pinned tool resolves the specification and links the requested obligation to a source assertion. Use the identical contract digest for the defective and corrected pair. Run the unsupported library call and the contradictory assumption as separate controls. Inspect proof messages and enabled checks, including the frame condition.

Also run the throwing stub and a fixture with two mapped postconditions, one valid and one violated. Demonstrate what evidence supports each individual verdict even when another assertion fails. Lack of a diagnostic cannot establish proof. Record a stable mapping using spec hash, source span, clause kind and assertion identity without editing the submitted contract. Repeat with restrictive diagnostic limits and confirm omitted results remain inconclusive.

Pin effective arithmetic modes, feasibility checks and diagnostic limits using the installed version's help and observed behavior. OpenJML documents safe arithmetic for code and bigint arithmetic for specifications as defaults. Explicitly select modes, test an overflow boundary, and capture which entry and assertion reachability checks actually ran. Establish the accepted spellings and values for arithmetic, feasibility and warning-limit options in M0. [OpenJML arithmetic modes](https://www.openjml.org/tutorial/ArithmeticModes)

**Acceptance.** Save input hashes, exact argument list, tool/JDK/backend versions, elapsed time, raw stdout/stderr, exit status, assertion locations, warnings, and available counterexample trace. The corrected implementation must discharge the requested property in the feasible domain. The defective case must trigger the corresponding failure. Classify a feasible trace as a violation, an unvalidated abstract trace as potential, and a failed proof without a justified witness as inconclusive. A skipped assertion, unsupported call, or contradictory precondition must never produce a proof. Report discrepancies for M0-04.

### M0-04  Review and replay M0

**Owner and inputs.** Reviewer or integration owner. Requires both run directories, the pinned runner, the approved specification, and the fixture manifest from M0-01.

**Work and acceptance.** Replay the correct and defective pairs. Verify hashes, assertion mappings, control outcomes, feasibility checks, and the scope of each tool's claim. Audit at least one witness against the recorded semantics. An OpenJML proof failure without a concrete witness is acceptable for the defective case when accurately classified. Both engines must have actually run. Publish `evidence/m0/review.md` with the case-by-case observations, replay commands, artifact references, limitations, and the gate decision. A missing tool, unexplained mismatch, or false proof keeps M0 open. A passing review releases M1-01.

Review the exception, overflow and multiple-assertion experiments before releasing the schema ticket. Record any limitation on individual assertion results in the proposed Java capability.

## M1  Deliver the headless API

### M1-01  Review the API and capability contracts

**Owner and inputs.** Interface owner and reviewer, after M0-04. Use the M0 evidence and brief §§3, 5–7. Own the interface proposal in `docs/contracts/` and record the review decision there before implementation.

**Work.** Specify synchronous `POST /v1/verifications`, `GET /v1/capabilities`, and liveness at `GET /health`. Define a separate readiness check for available engines. Request fields cover immutable artifact and spec files, obligation IDs, entrypoint, assumptions, dependencies, engine, timeout and witness limit. Define a restricted typed expression format for Z3 and the tested JML layout for Java. Distinguish executable assumptions from descriptive text. Specify malformed-request HTTP responses separately from delivered reports, including delivered non-passes.

Declare `math_int` separately from machine integers. Initially support only types demonstrated by the adapter. Adding `int32` or `int64` requires explicit signedness, casts, comparison, division and overflow semantics, using bitvectors or an adequate checked-arithmetic encoding with input and intermediate bounds. An unsupported numeric mode must be rejected. Define witness validation against the complete relation `A(w) AND T(w) AND NOT P(w)`, including pre-state and post-state. Use a separate evaluator for supported expression and SQL semantics to catch translation discrepancies.

Adopt these proposed API choices in the M1 review. Reject empty or duplicate obligation IDs and an empty obligation list with HTTP 422. Return HTTP 413 for payload limits. For delivered nonempty reports, select the first present status in `VIOLATED > ERROR > POTENTIAL_VIOLATION > UNSUPPORTED > INCONCLUSIVE > CHECKED_INSTANCE > BOUNDED_VERIFIED > PROVEN`. This is a deterministic reporting priority. Every result and assurance label remains available for caller policy. A nominal proof with unmet evidence requirements becomes inconclusive before aggregation. Defensively reject an internally empty result set as an error with both proof flags false.

Define maximum request bytes, expanded archive bytes, file count, individual file size, path depth and nesting depth. Choose initial limits in M0/M1 from measured memory and representative fixtures and publish exact values in service configuration. Bound active workers and waiting requests. Return HTTP 503 with `Retry-After` when admission capacity is exhausted, before starting an engine. Record queue wait separately from verification time. A started solver exceeding its deadline produces an inconclusive report with a timeout reason.

| Per-obligation verdict | Evidence or condition |
|---|---|
| `PROVEN` | Universal property established within the declared semantics. The assertion was checked, its domain and guard are feasible, and the encoding and dependency coverage support the claim. |
| `VIOLATED` | Confirmed feasible counterexample within the declared scope, with the property, input or pre-state, path, expected and actual behavior, and relevant source location. |
| `POTENTIAL_VIOLATION` | The tool found an abstract witness whose feasibility still needs justification. |
| `BOUNDED_VERIFIED` | No violation within the stated bound. Report the bound and execution model. |
| `CHECKED_INSTANCE` | A concrete input, document, plan, or policy evaluation satisfies the instance check. |
| `INCONCLUSIVE` | Unknown, timeout, insufficient contract, incomplete semantics, vacuity, or failed proof without a justified witness. Include a reason. |
| `UNSUPPORTED` | Requested capability or construct is outside the fragment, or an obligation cannot be mapped to an assertion. |
| `ERROR` | Invalid input, broken tool invocation, or adapter failure. Distinguish request validation from failures during verification. |

**Release rules.** Return one result per requested ID and retain every status in the summary. A confirmed violation takes overall precedence. Engine warnings block proof claims from the affected run. Set `all_requested_properties_proven` only for a nonempty set with every obligation proven, admissibility and non-vacuity checked, and no relevant unverified dependency or unsupported scope. A mixed, partial, or empty report must never produce a universal pass. Set `all_supplied_test_obligations_proven` only for a complete, faithfully represented and proven test manifest. Use `null` for an absent manifest as a proposed convention. Set `ordinary_test_suite_executed` accurately. Bounded and instance outcomes can satisfy a caller's explicit policy while retaining their original labels.

**Acceptance.** Review request and report examples for success, violation mixed with a timeout, a skipped assertion, zero obligations, an absent test manifest, and a missing engine. Agree on mixed-status aggregation, validation errors, timeout handling, warning diagnostics, and evidence fields before freezing the interface. Each capability declares engine/adapter versions, language and fragment, spec format, semantics, bounds and assurance class. Each report identifies the inputs/spec by hash, assumptions, entrypoint, bounds, dependencies, assertion locations, raw tool result and logs. Mark example data as illustrative.

### M1-02  Implement the shared contract and worker boundary

**Owner and inputs.** Core agent, after M1-01 review. Own shared modules under `src/kai_verifier/`, the worker interface, and core tests. Use the approved schemas and M0 runner.

**Work and acceptance.** Implement request/response models, immutable bundle hashing, unique obligation IDs, capability dispatch, evidence capture and aggregation. Expose the six adapter operations `capabilities()`, `validate_request()`, `prepare()`, `verify()`, `normalize()`, and `collect_evidence()`. Treat concrete validators and proof adapters as different assurance classes. Test path and archive limits, duplicate or unsafe paths, safe scratch cleanup, redaction, timeout, missing tools, output limits, and failure to start a worker. Invoke pinned tools with argument arrays. Exclude arbitrary build plugins, scripts, credentials, and live external dependencies. A worker failure must survive normalization as a non-pass. Release the shared types and adapter conformance checks to both adapter owners.

Reuse the M0 hashing specification and worker runner. Enforce byte limits while receiving and unpacking inputs. Use a bounded admission controller whose active count respects configured memory and CPU capacity. Test saturation, cancellation, killed workers, slot release after failure, and API responsiveness during solver work. Exercise every pair of statuses against the reviewed aggregation rule and verify that mixed assurance cannot satisfy a universal gate.

### M1-03  Implement the Z3 constraint adapter

**Owner and inputs.** Z3 agent after M1-02. Own `src/kai_verifier/adapters/z3_constraints/` and matching tests. Use the reviewed typed grammar and M0-02 evidence.

**Work and acceptance.** Validate types and the allowed operators before constructing solver expressions. Check assumptions, execution feasibility, and per-property reachability. Map each ID to its named assertion. Run each M0 model through the adapter, including the contradictory domain. Test an unsupported expression and a controlled unknown or timeout. Preserve solver results, witness values, and the modeled numeric domain. Capability and report must name the expression model as the verified artifact.

Run Z3 inside the isolated worker. Test each supported numeric type at its boundaries, including intermediate overflow for machine arithmetic. Independently evaluate every proposed witness against the original typed expressions for A, T and the negated property. A translation or evaluator disagreement is an adapter error and blocks a violation claim. An abstraction witness with unresolved feasibility remains potential. Attach the validation result to the evidence.

### M1-04  Implement the OpenJML Java adapter

**Owner and inputs.** Java agent after M1-02. Own `src/kai_verifier/adapters/openjml/` and matching tests. Use M0-03 to identify the supported source, spec layout, assertion mapping, and pinned tool diagnostics.

**Work and acceptance.** Stage the exact submitted Java and JML inputs and run ESC in the isolated worker. Map the evidence back to the requested assertion and original source. Run the correct/defective pair, unsupported call, contradictory domain, throwing stub, overflow boundary and multiple-assertion fixtures through the adapter. Add missing contract, unmapped ID, nominally successful tool exit with a skipped assertion or warning, and failed proof without a feasible witness. Assert that a warning blocks proof even on exit code zero. Preserve pinned arithmetic, feasibility and diagnostic settings in evidence. Return representative counterexamples when available and disclose witness coverage and unverified dependencies.

### M1-05  Integrate the endpoint and exercise release decisions

**Owner and inputs.** Integration owner after M1-03 and M1-04. Own the FastAPI routes, capability registry, integration tests, README, and release evidence. Use the reviewed M1-01 contract.

**Work and acceptance.** Send actual requests through the synchronous endpoint to both real workers. From the HTTP reports, reproduce the M0 results and trace them to the original artifacts and logs. Exercise health/readiness, timeouts, malformed inputs, zero and duplicate IDs, vacuity, unsupported scope, partial coverage, bounded/instance aggregation fixtures, and a confirmed violation alongside an incomplete obligation. Assert both manifest flags and each status count. Distinguish injected failure tests from live verifier runs in the evidence. A service test suite may validate KAI itself. Authenticate any deployment exposed beyond localhost.

Extend the M0 README with a one-command local service start, a request example, and the supported boundaries. Test payload rejection, admission saturation and recovery through HTTP alongside the verification cases. Publish the M1 replay commands and gate result. The first usable engine is complete when a caller can submit either supported artifact and independently inspect the resulting evidence.

## M2  Extend one verified fragment at a time

Every M2 owner uses the M1 adapter interface, isolated worker, report semantics and conformance checks. Each owns the named adapter directory under `src/kai_verifier/adapters/`, matching fixtures/tests, and its evidence. The integration owner publishes each capability after its checks pass. The following tickets implement brief §§4 and 9.

Each capability records its parser, engine and worker image digest. Coordinate image recipe changes through the integration owner. Retain the earlier images needed to replay M0/M1 reports when adding OPA or other tools.

### M2-01  Verify a restricted SQL predicate

After M1-05, implement `sql/` for a declared SQL dialect and a single-table selection with non-null tenant IDs. Translate the submitted query's supported predicate syntax into a row-selection model. For a selected row, prove its tenant equals the caller's bound tenant, then return a violating row and binding for the missing filter. Test an unsupported operator and reject or explicitly model NULL, joins, duplicates and other dialect features before widening scope. Record assumptions and any row bound.

Use a pinned dialect-aware AST parser and an explicit supported-node whitelist. Test precedence and the tenant bypass `WHERE tenant_id = :t OR is_public = true`, with a public row belonging to another tenant. Validate every witness against the supported query's row-selection semantics, bindings and isolation property, recording discrepancies as adapter errors.

### M2-02  Validate concrete JSON and YAML

After M1-05, implement `configuration/` for strict parsing, schema and declared cross-field rules. Test a valid instance, a concrete field violation, duplicate keys, ambiguous YAML, missing fields, and unknown values. Report `CHECKED_INSTANCE` for instance success, with the offending field and rule for a failure. Any future claim over all valid instances needs a distinct formal encoding.

Declare the YAML version and scalar-resolution rules. Configure the loader to reject duplicate keys and unsupported aliases, merge keys and custom tags. Test `NO`, `on` and `off` against the declared rules, plus nested duplicates and excessive nesting. Apply duplicate-key rejection to JSON as well. Record the parser version and configuration in capability evidence.

### M2-03  Evaluate a Terraform plan

After M1-05, implement `terraform/` for resolved plan JSON and an approved rule on public database ingress. Treat accompanying HCL as source context and state which input the decision uses. Test a compliant plan, public ingress, and an unknown or computed value that controls the decision. Identify the resource address and field, report `CHECKED_INSTANCE` for a concrete pass, and preserve uncertainty for unresolved data. Scope the evidence to the submitted plan. Use no cloud credentials or Terraform apply.

### M2-04  Evaluate a concrete Rego decision

After M1-05, implement `rego/` with pinned OPA check/eval. Record policy, data, input, built-ins and the decision path. Compare an approved decision with the candidate on explicit role/action/tenant input. Cover matching and differing decisions, a missing tenant predicate and an undefined decision. Retain the concrete assurance label. An undefined decision requires an explicit modeled interpretation or a non-pass.

### M2-05  Accept an ORM query capture

After M2-01, add `orm_capture/` for actual emitted SQL, bound parameters, binding contract, and caller-supplied identity provenance. Reuse the SQL adapter. Check correct binding, another tenant's binding, and missing provenance. The report identifies the particular captured path and any assumptions linking it to the caller. End-to-end repository behavior requires a separately verified mapping.

### M2-06  Investigate procedure and symbolic policy adapters

After the relevant M2 adapter works, assign one research spike at a time. For PL/SQL or PL/pgSQL, select one dialect and translate actual supported balance-update syntax into state transitions. Check nonnegative balance and conservation. Bound or reject transactions, exceptions, triggers, dynamic SQL, and external calls. For Rego, define a finite input universe and compare complete enumeration with a sound translation before claiming symbolic coverage. Include undefined, negation and built-in semantics. Record where the approaches disagree. Publish a new capability only after evidence supports the translation and exact scope. Hand models and OPA partial evaluation alone remain experiments. Defer cross-artifact composition, bounded Java bytecode and further languages until each has its own semantics and review.

## M3  Evaluate the research hypotheses

### M3-01  Freeze and evaluate the corpus

**Owner and inputs.** Evaluation owner. Maintain development regression fixtures from M0 onward and an independently authored held-out evaluation set derived from capability specifications. Proposed allocation is at least 30 held-out cases within a corpus of at least 40, spanning correct, defective, unsupported and intentionally inconsistent inputs. Keep held-out inputs and labels unavailable to implementation agents until the release candidate is frozen. Before the evaluation, freeze artifact/spec hashes, expected labels, adjudication rules, and engine versions. Own `evaluation/` and the corresponding evidence.

Specify a baseline with boundary-focused unit tests and property-based tests, including equal per-case time/resource budgets, seeds and the property translation process. Report development and held-out results separately, with denominators by capability and class. Document any case used to repair an adapter after evaluation. Subsequent independent measurements require fresh held-out cases, while repaired cases remain regression controls.

**Acceptance.** Publish the case manifest, replay command, pinned environment, per-case results and denominators. Report violation detection on labeled defects, proven coverage, false verification claims, unknown rate, witness validity, p50/p95 latency and resource use. Count setup failures and timeouts separately. Compare against conventional unit/property tests on the same cases as a research baseline. Use H1/H3 for source-level contract and missed-defect experiments, H2/H4 for assurance labels and gate behavior, and H5 for measured adapter coverage and remaining gaps. A false proof claim misses the target of zero and requires diagnosis and reevaluation before release. Publish measured outcomes even when a hypothesis fails.

### M3-02  Evaluate an independently authored held-out corpus

**Owner and inputs.** Evaluation owner, independent of the implementers, after M3-01. The held-out corpus has at least 30 cases derived from the capability specifications, spanning correct, defective, unsupported and intentionally inconsistent inputs. Its authors have not seen adapter code. Labels stay outside the repository, or encrypted in it, until the release candidate is frozen. The evaluation owner writes the adjudication rules before any case is run. Own `evaluation/heldout/` and `evidence/m3/heldout/`.

**Work.** Freeze the new corpus manifest (artifact and spec hashes, sealed labels, adjudication rules) together with the release candidate commit and the engine and worker image versions. Only then unseal the labels. The evaluation owner, not an implementer, runs and adjudicates the cases. Use the M3-01 baseline protocol: equal per-case time and resource budgets, seeds and property translation process. Relabel the M3-01 results as a development evaluation and report development and held-out results separately, with denominators by capability and class. Document any case used to repair an adapter after evaluation; repaired cases remain regression controls.

**Acceptance.** Publish the case manifest, replay command, pinned environment, per-case results and denominators. Report the M3-01 metrics: violation detection on labelled defects, proven coverage, false verification claims, unknown rate, witness validity, p50/p95 latency and resource use, with setup failures and timeouts counted separately. Publish measured outcomes even when they are worse than M3-01. A false proof claim blocks release as in M3-01. The evaluation owner records approval of the labels and adjudication in `evidence/approvals/`. Later independent measurements need fresh held-out cases.

## M4  Integrate with callers

### M4-01  Version the contract and add a CI gate

**Owner and inputs.** Integration owner after M3-01. Use the reviewed capabilities, evidence and evaluation findings. Own CI integration, contract versioning, provenance, and cache tests.

**Acceptance.** Ship a CI example that consumes the API and gates on the caller's explicit assurance policy. Test universal success, confirmed violation, partial report, transport error and timeout. Tie cached results to artifact and specification hashes, obligations, formal assumptions, dependency identities, model semantics, bounds, effective options and tool/adapter versions. Test invalidation on changed input, contract, assumption, bound and engine version. Add persistent jobs, `202` and `GET /v1/verifications/{id}` only when long-running work requires them. Keep end-to-end replay available for the release a caller is gating on.

## M5  Harden the release

M5 closes the gaps found when reviewing the M0–M4 release. Its tickets have separate write paths and can run in parallel; run M5-07 first if new adapters are planned. Each ticket keeps its evidence under `evidence/m5/<ticket>/`.

### M5-01  Reproducible worker images

**Owner and inputs.** Toolchain owner. `worker/build_rootfs.sh` builds `rootfs-m0-v1`; `rootfs-m2-v1` (OPA 1.0.0 at `/opt/opa/opa`) has no build recipe in the repository, and `worker/image-lock.json` does not pin the OPA artifact's SHA-256. Own `worker/` build scripts and `worker/image-lock.json`.

**Work.** Add a build recipe for `rootfs-m2-v1` that verifies a pinned OPA artifact hash. Rebuild both images from a clean cache and compare their digests with `worker/image-lock.json`.

**Acceptance.** Both images build from a clean cache with every downloaded artifact verified by a pinned hash. A digest mismatch is recorded and explained, for example by archive timestamps, before any image is re-pinned. Earlier images needed to replay M0–M4 evidence are retained.

### M5-02  Working CI recipe

**Owner and inputs.** Integration owner. `ci/github-actions-kai-gate.yml` now calls an existing service through the repository variable `KAI_API_URL` and secret `KAI_API_TOKEN`, and fails with an error when the URL is unset or the service is not ready. Own `ci/` and a new ADR.

**Work.** Document a self-hosted runner recipe: a WSL2 or Linux host with the worker images and unprivileged user namespaces. Evaluate packaging the API as a container and record the decision in an ADR, since workers need user namespaces.

**Acceptance.** Run the workflow three times and keep the logs: against a ready service (passes), with `KAI_API_URL` unset (fails with the error message), and against a service that is not ready (fails with the error message).

### M5-03  Core test coverage

**Owner and inputs.** Core owner. M1-02's test list; the suite currently has 25 test functions across 10 files. Own `tests/`.

**Work.** Add tests for every M1-02 item: path and archive limits, duplicate or unsafe paths, scratch cleanup, redaction, timeouts, missing tools, output limits, worker start failure, admission saturation, cancellation, killed workers, slot release after failure, and API responsiveness during solver work. Exercise every pair of statuses through aggregation, and check that mixed assurance cannot satisfy a universal gate.

**Acceptance.** Each M1-02 item maps to at least one named test in a table in the handoff. The aggregation test enumerates all status pairs. The suite passes in the pinned environment.

### M5-04  Cache key specification

**Owner and inputs.** Integration owner. M4-01 requires the cache key to cover artifact and specification hashes, obligations, formal assumptions, dependency identities, model semantics, bounds, effective options, and tool and adapter versions. The M4 commit message claims a "10-dimension" cache; the M4 handoff reports invalidation tests for 6 (input, contract, assumption, bound, engine version, worker digest). Own `src/kai_verifier/cache.py`, its tests and `docs/contracts/cache-key.md`.

**Work.** Write the cache key as one explicit list in `docs/contracts/cache-key.md` that covers every M4-01 dimension, and make the code match it. Add one invalidation test per dimension that changes only that dimension.

**Acceptance.** The list and the code agree, and every dimension has a passing invalidation test. The handoff states which dimensions were added.

### M5-05  Authentication tests

**Owner and inputs.** Integration owner. `KAI_API_TOKEN` handling in `src/kai_verifier/api.py`. Own the authentication tests.

**Work.** Test a missing header, the wrong scheme, a wrong token and the correct token on `GET /v1/capabilities` and `POST /v1/verifications`, with and without `KAI_API_TOKEN` set.

**Acceptance.** Every failing case returns `401` with `WWW-Authenticate: Bearer`, and the correct token succeeds. `/health` and `/ready` answer without a token. Code review confirms the comparison uses `hmac.compare_digest`.

### M5-06  Portable replay

**Owner and inputs.** Release owner. The replay scripts and the service start command assume `/mnt/e/KAI` and an interpreter path inside the rootfs. Own `scripts/`, `experiments/` launchers and the README commands.

**Work.** Read the checkout path from `KAI_ROOT`, or derive it from the script location, everywhere. Add a `scripts/serve.sh` wrapper for the service start.

**Acceptance.** On a fresh clone at a different path, with the worker images installed, the M0 replays, M1 release gate, M3 evaluation and test suite reproduce the recorded results. No command contains a hard-coded checkout path.

### M5-07  Per-adapter registration

**Owner and inputs.** Core owner. `build_default_registry()` in `src/kai_verifier/registry.py` imports and registers all seven adapters by hand, so every M2 ticket edited the same file and M2-01 to M2-04 ran one after another. Own `src/kai_verifier/registry.py` and the registration interface.

**Work.** Let each adapter package declare its own registration, for example through a per-adapter entry module or package entry points, so a new adapter needs no edit to a shared file. Keep duplicate capability IDs rejected and the registration order deterministic.

**Acceptance.** All seven capabilities register as before, and `GET /v1/capabilities` output is unchanged apart from ordering, if documented. A test adds a dummy adapter without editing `registry.py`. Duplicate IDs still fail.

## Deferred work

- **M2-06 procedure and symbolic policy adapters.** Schedule after M3-02 and M5-03 pass, one research spike at a time under the existing M2-06 rules.
- **Asynchronous jobs** (`202` and `GET /v1/verifications/{id}`). M4-01 deferred them because measured p95 latency was under 3 seconds. Schedule them when a supported case's measured p95 approaches the configured request timeout, or a caller needs asynchronous submission. Version the contract when adding them.
