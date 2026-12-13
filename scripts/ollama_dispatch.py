#!/usr/bin/env python3
"""Dispatch KAI work packets to local Ollama models in parallel and record the drafts.

Every reply is a PROPOSED draft. A reviewer or tool-enabled agent applies it, runs the
ticket's checks, and attaches observed evidence before any handoff can say DONE. An
Ollama reply never decides a verification obligation.

Usage:
    py -3.11 scripts/ollama_dispatch.py --jobs packets.json --run-id run-001 [--max-parallel 2]

Jobs file: a JSON list of packets, each with
    id            unique packet ID: letters, digits, '.', '_' or '-', at most 64 characters
    model         installed local model tag (see `ollama list`)
    task          the instruction text
    context_files optional list of project-relative files to include verbatim
    context_snippets optional list of {"label", "text"} excerpts (e.g. one plan section)
    facts         optional list of verified facts supplied by the orchestrator
    num_ctx       context tokens (default 16384); must fit the model and memory
    num_predict   output budget tokens (default 4096)
    temperature   sampling temperature (default 0)
    think         optional: false, true or "low"/"medium"/"high" for reasoning models
    extract       optional fence language (e.g. "python", "json", "markdown"): save the
                  single fenced block of that language as draft.<ext>

Outputs go to evidence/ollama/<run-id>/ unless --out-dir is given. Each packet run gets its
own attempt directory, <out>/<id>/attempt-NNN/, reserved atomically so a retry or a
concurrent invocation never overwrites an earlier attempt. It holds:
    packet.json   the packet exactly as dispatched
    prompt.txt    the user prompt sent to the model
    reply.txt     the raw model reply, unmodified (fences included)
    thinking.txt  the model's reasoning trace, when the server returns one
    draft.<ext>   the extracted fenced block, when `extract` is set
    record.json   run metadata: model tag and digest, generation options, system and prompt
                  hashes, input hashes, token counts, durations, done_reason and state
A packet that may not fit its context, stops on its output budget, or lacks the requested
fenced block (or, for `extract: json`, valid JSON) is recorded as BLOCKED, not PROPOSED.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEADROOM_TOKENS = 512
CHARS_PER_TOKEN_ESTIMATE = 3.0  # conservative pre-flight estimate; real count comes back from the server
EXTENSIONS = {"yaml": "yml", "yml": "yml", "markdown": "md", "md": "md", "python": "py", "json": "json",
              "powershell": "ps1", "bash": "sh"}
PACKET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
MAX_ATTEMPTS = 999

SYSTEM = (
    "You are a drafting agent for KAI, a headless formal verification service. "
    "Use only the supplied files and facts; never invent tool versions, results, file paths or evidence. "
    "If a needed fact is missing, write TODO(<what is missing>) instead of guessing. "
    "Do not weaken any contract, verdict rule or limitation. Return only what the task asks for."
)


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def validate_packet_id(packet_id: object) -> str:
    """Packet IDs become directory names, so they must be safe on Windows and POSIX."""
    if not isinstance(packet_id, str) or not PACKET_ID_RE.match(packet_id) or packet_id.endswith("."):
        raise ValueError(f"invalid packet id {packet_id!r}: use letters, digits, '.', '_' or '-' (max 64)")
    if packet_id.split(".")[0].upper() in WINDOWS_RESERVED:
        raise ValueError(f"invalid packet id {packet_id!r}: reserved device name on Windows")
    return packet_id


def reserve_attempt_dir(out_dir: Path, packet_id: str) -> Path:
    """Create and return the next free <out>/<id>/attempt-NNN directory.

    mkdir without exist_ok is atomic, so concurrent invocations each get a distinct attempt.
    """
    packet_dir = out_dir / validate_packet_id(packet_id)
    packet_dir.mkdir(parents=True, exist_ok=True)
    for n in range(1, MAX_ATTEMPTS + 1):
        candidate = packet_dir / f"attempt-{n:03d}"
        try:
            candidate.mkdir()
            return candidate
        except FileExistsError:
            continue
    raise RuntimeError(f"no free attempt directory under {packet_dir}")


def generation_options(job: dict) -> dict:
    return {
        "num_ctx": job.get("num_ctx", 16384),
        "num_predict": job.get("num_predict", 4096),
        "temperature": job.get("temperature", 0),
    }


def build_prompt(job: dict) -> tuple[str, dict[str, str]]:
    parts: list[str] = []
    hashes: dict[str, str] = {}
    for rel in job.get("context_files", []):
        path = (ROOT / rel).resolve()
        if ROOT not in path.parents:
            raise ValueError(f"context file outside project: {rel}")
        data = path.read_bytes()
        hashes[rel] = sha256_bytes(data)
        parts.append(f"FILE {rel}\n<<<\n{data.decode('utf-8')}\n>>>")
    for snip in job.get("context_snippets", []):
        text = snip["text"]
        hashes[f"snippet:{snip['label']}"] = sha256_bytes(text.encode("utf-8"))
        parts.append(f"EXCERPT {snip['label']}\n<<<\n{text}\n>>>")
    if job.get("facts"):
        parts.append("VERIFIED FACTS (from the orchestrator):\n" + "\n".join(f"- {f}" for f in job["facts"]))
    parts.append("TASK:\n" + job["task"])
    return "\n\n".join(parts), hashes


def fetch_model_digests(host: str, timeout: int = 15) -> dict[str, str]:
    """Map installed model tags to their content digests (Ollama /api/tags)."""
    with urllib.request.urlopen(f"{host}/api/tags", timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return {m["name"]: m.get("digest", "") for m in payload.get("models", []) if "name" in m}


def call_ollama(host: str, job: dict, prompt: str, timeout: int) -> dict:
    body = {
        "model": job["model"],
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
        "stream": False,
        "options": generation_options(job),
    }
    if "think" in job:
        body["think"] = job["think"]
    req = urllib.request.Request(
        f"{host}/api/chat", data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def extract_fence(text: str, lang: str) -> str | None:
    blocks = re.findall(r"```" + re.escape(lang) + r"[^\n]*\n(.*?)\n```", text, flags=re.S)
    if len(blocks) == 1:
        return blocks[0] + "\n"
    # Accept a whole reply wrapped in one fence that opens with ```<lang> but contains inner fences.
    m = re.match(r"\s*```" + re.escape(lang) + r"[^\n]*\n(.*)\n```\s*$", text, flags=re.S)
    return m.group(1) + "\n" if m else None


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def run_job(job: dict, host: str, out_dir: Path, timeout: int, model_digests: dict[str, str] | None) -> dict:
    attempt_dir = reserve_attempt_dir(out_dir, job["id"])
    options = generation_options(job)
    record: dict = {
        "id": job["id"],
        "attempt_dir": attempt_dir.relative_to(out_dir).as_posix(),
        "started_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "model": job["model"],
        "model_digest": (model_digests or {}).get(job["model"]),
        "options": options,
        "think": job.get("think"),
        "system_prompt_sha256": sha256_bytes(SYSTEM.encode("utf-8")),
        "dispatcher_sha256": sha256_bytes(Path(__file__).read_bytes()),
        "state": "BLOCKED",
    }
    _write(attempt_dir / "packet.json", json.dumps(job, indent=2, ensure_ascii=False) + "\n")
    try:
        prompt, hashes = build_prompt(job)
        _write(attempt_dir / "prompt.txt", prompt)
        num_ctx, num_predict = options["num_ctx"], options["num_predict"]
        estimate = int(len(prompt) / CHARS_PER_TOKEN_ESTIMATE)
        record.update(input_hashes=hashes, prompt_sha256=sha256_bytes(prompt.encode("utf-8")),
                      estimated_prompt_tokens=estimate)
        if estimate + num_predict + HEADROOM_TOKENS > num_ctx:
            record["reason"] = "pre-flight estimate exceeds context; split the packet or raise num_ctx"
            return record
        started = time.time()
        reply = call_ollama(host, job, prompt, timeout)
        record["wall_seconds"] = round(time.time() - started, 1)
        content = reply.get("message", {}).get("content", "")
        record.update(
            reply_model=reply.get("model"),
            reply_sha256=sha256_bytes(content.encode("utf-8")),
            prompt_eval_count=reply.get("prompt_eval_count"), eval_count=reply.get("eval_count"),
            done=reply.get("done"), done_reason=reply.get("done_reason"),
            total_duration_s=round((reply.get("total_duration") or 0) / 1e9, 1),
        )
        _write(attempt_dir / "reply.txt", content)
        thinking = reply.get("message", {}).get("thinking")
        if thinking:
            _write(attempt_dir / "thinking.txt", thinking)
        pec = reply.get("prompt_eval_count") or 0
        if not reply.get("done") or reply.get("prompt_eval_count") is None:
            record["reason"] = "missing completion or usage data"
        elif reply.get("done_reason") == "length" or (reply.get("eval_count") or 0) >= num_predict:
            record["reason"] = "output budget reached; revise the packet or raise num_predict"
        elif pec + num_predict + HEADROOM_TOKENS > num_ctx:
            record["reason"] = "insufficient context headroom; input may have been truncated"
        else:
            record["state"] = "PROPOSED"
        if job.get("extract") and record["state"] == "PROPOSED":
            block = extract_fence(content, job["extract"])
            ext = EXTENSIONS.get(job["extract"], job["extract"])
            if block is None:
                record["state"] = "BLOCKED"
                record["reason"] = f"expected exactly one ```{job['extract']} block"
            else:
                draft_path = attempt_dir / f"draft.{ext}"
                _write(draft_path, block)
                record["draft"] = draft_path.name
                record["draft_sha256"] = sha256_bytes(block.encode("utf-8"))
                if ext == "json":
                    try:
                        json.loads(block)
                    except json.JSONDecodeError as exc:
                        record["state"] = "BLOCKED"
                        record["reason"] = f"extracted JSON draft does not parse: {exc}"
    except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError) as exc:
        record["reason"] = f"{type(exc).__name__}: {exc}"
    finally:
        _write(attempt_dir / "record.json", json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    return record


def load_jobs(path: Path) -> list[dict]:
    jobs = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(jobs, dict):  # a single packet, e.g. from PowerShell ConvertTo-Json unwrapping a 1-item array
        jobs = [jobs]
    for job in jobs:
        validate_packet_id(job.get("id"))
    return jobs


def select_jobs(jobs: list[dict], only: list[str] | None) -> list[dict]:
    """Return the packets named by --only, rejecting any name that matches no packet."""
    if not only:
        return jobs
    known = {j["id"] for j in jobs}
    unknown = sorted(set(only) - known)
    if unknown:
        raise ValueError(f"--only names unknown packet IDs: {', '.join(unknown)} (known: {', '.join(sorted(known))})")
    wanted = set(only)
    return [j for j in jobs if j["id"] in wanted]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", required=True, type=Path)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--host", default="http://127.0.0.1:11434")
    ap.add_argument("--max-parallel", type=int, default=2,
                    help="concurrent packets; same-model packets still queue unless OLLAMA_NUM_PARALLEL > 1")
    ap.add_argument("--timeout-sec", type=int, default=1800)
    ap.add_argument("--only", nargs="*", help="run only these packet IDs; an unknown ID is an error")
    args = ap.parse_args(argv)

    try:
        validate_packet_id(args.run_id)
        jobs = select_jobs(load_jobs(args.jobs), args.only)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    ids = [j["id"] for j in jobs]
    if len(ids) != len(set(ids)):
        print("error: duplicate packet IDs", file=sys.stderr)
        return 2
    if not jobs:
        print("error: no packets to run", file=sys.stderr)
        return 2
    out_dir = args.out_dir or ROOT / "evidence" / "ollama" / args.run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        model_digests: dict[str, str] | None = fetch_model_digests(args.host)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"warning: could not read model digests: {exc}", file=sys.stderr)
        model_digests = None

    records = []
    with cf.ThreadPoolExecutor(max_workers=max(1, args.max_parallel)) as pool:
        futures = {pool.submit(run_job, j, args.host, out_dir, args.timeout_sec, model_digests): j["id"] for j in jobs}
        for fut in cf.as_completed(futures):
            rec = fut.result()
            records.append(rec)
            print(f"{rec['id']:<24} {rec['model']:<22} {rec['state']:<9} {rec['attempt_dir']:<28} "
                  f"in={rec.get('prompt_eval_count')} out={rec.get('eval_count')} "
                  f"t={rec.get('wall_seconds')}s {rec.get('reason', '')}", flush=True)
    return 0 if all(r["state"] == "PROPOSED" for r in records) else 1


if __name__ == "__main__":
    sys.exit(main())
