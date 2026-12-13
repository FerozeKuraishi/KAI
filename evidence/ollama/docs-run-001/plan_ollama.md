## Hand a ticket to a local agent

For an agent with workspace and terminal tools, give it this prompt from the project root. Change the ticket ID on subsequent assignments and attach the prerequisite handoff.

> Take ticket M0-01 from KAI_IMPLEMENTATION_PLAN.md. Read KAI_PROJECT_IDENTITY.md, FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md, the shared instructions, and the assigned ticket. Inspect the workspace and prerequisite evidence. Work only on that ticket. Run the specified checks in the permitted environment and return the handoff record. If an input, tool, or review is missing, identify it and say exactly how to resume.

To build a packet file, create a JSON object for each ticket or sub-task with the following fields:

- `id`: unique packet ID, used for output file names
- `model`: installed local model tag (see `ollama list`)
- `task`: the instruction text
- `context_files`: optional list of project-relative files to include verbatim
- `context_snippets`: optional list of {"label", "text"} excerpts (e.g. one plan section)
- `facts`: optional list of verified facts supplied by the orchestrator
- `num_ctx`: context tokens (default 16384); must fit the model and memory
- `num_predict`: output budget tokens (default 4096)
- `think`: optional: false, true or "low"/"medium"/"high" for reasoning models
- `extract`: optional fence language (e.g. "yaml", "markdown"): save the single fenced block of that language as <id>.<ext> beside the raw reply

Example packet file (`packets.json`):

```json
[
    {
        "id": "M0-01",
        "model": "model1",
        "task": "Complete ticket M0-01",
        "context_files": ["KAI_PROJECT_IDENTITY.md", "FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md"],
        "context_snippets": [{"label": "section1", "text": "## Section 1 content"}],
        "facts": ["Fact 1", "Fact 2"],
        "num_ctx": 16384,
        "num_predict": 4096,
        "think": "medium",
        "extract": "yaml"
    },
    {
        "id": "M0-02",
        "model": "model2",
        "task": "Complete ticket M0-02",
        "context_files": ["KAI_PROJECT_IDENTITY.md", "FormalVerify_API_PROJECT_HYPOTHESIS_v0.4.md"],
        "context_snippets": [{"label": "section2", "text": "## Section 2 content"}],
        "facts": ["Fact 3", "Fact 4"],
        "num_ctx": 16384,
        "num_predict": 4096,
        "think": "high",
        "extract": "markdown"
    }
]
```

Run command:

```bash
py -3.11 scripts/ollama_dispatch.py --jobs packets.json --run-id run-001 --max-parallel 2
```

Outputs go to `evidence/ollama/<run-id>/` unless `--out-dir` is given: `<id>.md` (raw reply), `<id>.json` (model, input hashes, token counts, durations, done_reason, state) and the extracted block when requested. A packet that may not fit its context, or that stops on its output budget, is recorded as BLOCKED rather than PROPOSED.

Parallelism guidance: Different models can run at the same time when they fit in memory. Use `OLLAMA_NUM_PARALLEL` for same-model concurrency. Check `ollama ps` during generation.

Rules:
- An Ollama reply is always a PROPOSED draft.
- The orchestrator verifies every fact against the repository before applying it.
- A tool-enabled agent runs the ticket's checks and attaches observed evidence before the handoff can say DONE.
- An Ollama reply never decides a verification obligation.
- A BLOCKED packet is split or given a larger budget rather than accepted.

For more details, see the [Ollama generation API](https://docs.ollama.com/api/generate) and [context settings](https://docs.ollama.com/context-length).