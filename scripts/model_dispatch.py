#!/usr/bin/env python3
"""Optional, provider-agnostic work-packet drafter for KAI (local or cloud models, or no model).

KAI's verification engine (`kai_verifier`) never uses an LLM in its verification decision path.
Drafting code or documentation packets with a model is strictly OPTIONAL:
  - Use `--prepare-only` (or `"provider": "none"`) to materialize `packet.json` and `prompt.txt`
    with SHA-256 input hashes without calling any model server at all.
  - Use any local model server:
      * `ollama`  — local/remote Ollama (`/api/chat`, e.g. http://127.0.0.1:11434)
      * `openai`  — any OpenAI-compatible endpoint, including local `vLLM`, `llama.cpp`,
                    `LM Studio`, `LocalAI`, `LiteLLM` (no API key required locally), or
                    remote OpenAI / OpenRouter / DeepSeek / Groq
      * `command` — any local CLI model executable reading prompt from stdin
  - Or use cloud APIs when desired:
      * `anthropic` — Claude Messages API (`/v1/messages`)
      * `gemini`    — Google Gemini GenerateContent API (`/v1beta/models/...:generateContent`)

Every model reply is recorded strictly as `PROPOSED` (or `BLOCKED` on truncation/parse failure).
Only KAI's deterministic verification engines and observed test evidence establish a result.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def resolve_root() -> Path:
    env_root = os.environ.get("KAI_ROOT", "").strip()
    if env_root:
        return Path(env_root).resolve()
    return Path(__file__).resolve().parent.parent


ROOT = resolve_root()
HEADROOM_TOKENS = 512
CHARS_PER_TOKEN_ESTIMATE = 3.0
EXTENSIONS = {
    "yaml": "yml",
    "yml": "yml",
    "markdown": "md",
    "md": "md",
    "python": "py",
    "json": "json",
    "powershell": "ps1",
    "bash": "sh",
    "dockerfile": "dockerfile",
    "text": "text",
}
PACKET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
MAX_ATTEMPTS = 999
SUPPORTED_PROVIDERS = ("auto", "none", "ollama", "openai", "anthropic", "gemini", "command")

DEFAULT_HOSTS = {
    "ollama": "http://127.0.0.1:11434",
    "openai": "http://127.0.0.1:8000/v1",
    "anthropic": "https://api.anthropic.com",
    "gemini": "https://generativelanguage.googleapis.com",
}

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


def generation_options(job: dict[str, Any]) -> dict[str, Any]:
    return {
        "num_ctx": job.get("num_ctx", 16384),
        "num_predict": job.get("num_predict", job.get("max_tokens", 4096)),
        "temperature": job.get("temperature", 0),
    }


def resolve_provider(job: dict[str, Any], cli_provider: str = "auto", host: str | None = None) -> str:
    explicit = (job.get("provider") or "").strip().lower()
    if explicit and explicit != "auto":
        if explicit == "openai_compat":
            return "openai"
        if explicit not in SUPPORTED_PROVIDERS:
            raise ValueError(f"unsupported provider {explicit!r}; expected one of {SUPPORTED_PROVIDERS}")
        return explicit

    if cli_provider and cli_provider != "auto":
        return "openai" if cli_provider == "openai_compat" else cli_provider

    env_prov = os.environ.get("KAI_MODEL_PROVIDER", "").strip().lower()
    if env_prov and env_prov != "auto":
        return "openai" if env_prov == "openai_compat" else env_prov

    if job.get("command"):
        return "command"

    model = str(job.get("model") or "").strip().lower()
    if not model or model == "none":
        return "none"
    if model.startswith("claude-"):
        return "anthropic"
    if model.startswith("gemini-"):
        return "gemini"
    eff_host = (job.get("host") or host or "").strip().lower()
    if eff_host.endswith("/v1") or "api.openai.com" in eff_host or "openrouter.ai" in eff_host:
        return "openai"
    if model.startswith(("gpt-", "o1-", "o3-", "o4-")):
        return "openai"
    return "ollama"


def resolve_host(provider: str, job: dict[str, Any], cli_host: str | None) -> str:
    if job.get("host"):
        return str(job["host"]).rstrip("/")
    if cli_host:
        return cli_host.rstrip("/")
    env_host = os.environ.get("KAI_MODEL_HOST", "").strip()
    if env_host:
        return env_host.rstrip("/")
    if provider == "openai" and str(job.get("model", "")).lower().startswith(("gpt-", "o1-", "o3-", "o4-")):
        return "https://api.openai.com/v1"
    return DEFAULT_HOSTS.get(provider, "").rstrip("/")


def resolve_api_key(provider: str, job: dict[str, Any]) -> str:
    env_name = job.get("api_key_env")
    if env_name:
        return os.environ.get(str(env_name), "").strip()
    generic = os.environ.get("KAI_MODEL_API_KEY", "").strip()
    if generic:
        return generic
    if provider == "openai":
        return os.environ.get("OPENAI_API_KEY", "").strip()
    if provider == "anthropic":
        return os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if provider == "gemini":
        return (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    return ""


def build_prompt(job: dict[str, Any], root: Path | None = None) -> tuple[str, dict[str, str]]:
    base_root = (root or resolve_root()).resolve()
    parts: list[str] = []
    hashes: dict[str, str] = {}
    for rel in job.get("context_files", []):
        path = (base_root / rel).resolve()
        if base_root not in path.parents:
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
    """Map installed Ollama model tags to their content digests (/api/tags)."""
    with urllib.request.urlopen(f"{host.rstrip('/')}/api/tags", timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return {m["name"]: m.get("digest", "") for m in payload.get("models", []) if "name" in m}


def call_ollama(host: str, job: dict[str, Any], prompt: str, timeout: int) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": job["model"],
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
        "stream": False,
        "options": generation_options(job),
    }
    if "think" in job:
        body["think"] = job["think"]
    req = urllib.request.Request(
        f"{host.rstrip('/')}/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def call_openai_compat(host: str, job: dict[str, Any], prompt: str, timeout: int) -> dict[str, Any]:
    """Call any local (vLLM, llama.cpp, LM Studio) or cloud OpenAI-compatible chat endpoint."""
    opts = generation_options(job)
    base = host.rstrip("/")
    endpoint = f"{base}/chat/completions" if base.endswith("/v1") else f"{base}/v1/chat/completions"
    body: dict[str, Any] = {
        "model": job["model"],
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
        "temperature": opts["temperature"],
        "max_tokens": opts["num_predict"],
        "stream": False,
    }
    headers = {"Content-Type": "application/json; charset=utf-8"}
    api_key = resolve_api_key("openai", job)
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(endpoint, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    choices = raw.get("choices") or [{}]
    c0 = choices[0]
    msg = c0.get("message") or {}
    usage = raw.get("usage") or {}
    finish = c0.get("finish_reason") or "stop"
    return {
        "model": raw.get("model", job["model"]),
        "message": {
            "content": msg.get("content") or "",
            "thinking": msg.get("reasoning_content") or msg.get("thinking"),
        },
        "done": True,
        "done_reason": "length" if finish in ("length", "max_tokens") else finish,
        "prompt_eval_count": usage.get("prompt_tokens"),
        "eval_count": usage.get("completion_tokens"),
        "usage_optional": "prompt_tokens" not in usage,
    }


def call_anthropic(host: str, job: dict[str, Any], prompt: str, timeout: int) -> dict[str, Any]:
    opts = generation_options(job)
    api_key = resolve_api_key("anthropic", job)
    if not api_key:
        raise ValueError("missing Anthropic API key (set ANTHROPIC_API_KEY or KAI_MODEL_API_KEY)")
    base = host.rstrip("/")
    endpoint = f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"
    body = {
        "model": job["model"],
        "system": SYSTEM,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": opts["num_predict"],
        "temperature": opts["temperature"],
    }
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    req = urllib.request.Request(endpoint, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    text_parts: list[str] = []
    thinking_parts: list[str] = []
    for blk in raw.get("content") or []:
        if blk.get("type") == "text":
            text_parts.append(blk.get("text", ""))
        elif blk.get("type") == "thinking":
            thinking_parts.append(blk.get("thinking", ""))
    usage = raw.get("usage") or {}
    stop = raw.get("stop_reason") or "end_turn"
    return {
        "model": raw.get("model", job["model"]),
        "message": {
            "content": "".join(text_parts),
            "thinking": "\n".join(thinking_parts) if thinking_parts else None,
        },
        "done": True,
        "done_reason": "length" if stop == "max_tokens" else stop,
        "prompt_eval_count": usage.get("input_tokens"),
        "eval_count": usage.get("output_tokens"),
    }


def call_gemini(host: str, job: dict[str, Any], prompt: str, timeout: int) -> dict[str, Any]:
    opts = generation_options(job)
    api_key = resolve_api_key("gemini", job)
    if not api_key:
        raise ValueError("missing Gemini API key (set GEMINI_API_KEY, GOOGLE_API_KEY, or KAI_MODEL_API_KEY)")
    model_name = str(job["model"])
    if model_name.startswith("models/"):
        model_name = model_name[len("models/") :]
    encoded_model = urllib.parse.quote(model_name, safe="-._")
    endpoint = f"{host.rstrip('/')}/v1beta/models/{encoded_model}:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": opts["temperature"],
            "maxOutputTokens": opts["num_predict"],
        },
    }
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "x-goog-api-key": api_key,
    }
    req = urllib.request.Request(endpoint, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    cands = raw.get("candidates") or [{}]
    cand0 = cands[0]
    parts = (cand0.get("content") or {}).get("parts") or []
    content = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
    finish = str(cand0.get("finishReason") or "STOP").upper()
    usage = raw.get("usageMetadata") or {}
    return {
        "model": raw.get("modelVersion", job["model"]),
        "message": {"content": content},
        "done": True,
        "done_reason": "length" if finish == "MAX_TOKENS" else finish.lower(),
        "prompt_eval_count": usage.get("promptTokenCount"),
        "eval_count": usage.get("candidatesTokenCount"),
    }


def call_command(job: dict[str, Any], prompt: str, timeout: int, default_cmd: list[str] | None = None) -> dict[str, Any]:
    cmd = job.get("command") or default_cmd
    if not cmd or not isinstance(cmd, list) or not all(isinstance(x, str) for x in cmd):
        raise ValueError("command provider requires a non-empty string list in packet 'command' or --command")
    full_input = f"SYSTEM:\n{SYSTEM}\n\n{prompt}"
    proc = subprocess.run(
        cmd,
        input=full_input,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"command exited with {proc.returncode}: {proc.stderr.strip()[:300]}")
    return {
        "model": job.get("model") or cmd[0],
        "message": {"content": proc.stdout},
        "done": True,
        "done_reason": "stop",
        "prompt_eval_count": int(len(full_input) / CHARS_PER_TOKEN_ESTIMATE),
        "eval_count": int(len(proc.stdout) / CHARS_PER_TOKEN_ESTIMATE),
        "usage_optional": True,
    }


def extract_fence(text: str, lang: str) -> str | None:
    blocks = re.findall(r"```" + re.escape(lang) + r"[^\n]*\n(.*?)\n```", text, flags=re.S)
    if len(blocks) == 1:
        return blocks[0] + "\n"
    m = re.match(r"\s*```" + re.escape(lang) + r"[^\n]*\n(.*)\n```\s*$", text, flags=re.S)
    return m.group(1) + "\n" if m else None


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def run_job(
    job: dict[str, Any],
    host: str | None,
    out_dir: Path,
    timeout: int,
    model_digests: dict[str, str] | None = None,
    *,
    provider: str = "auto",
    prepare_only: bool = False,
    default_cmd: list[str] | None = None,
    ollama_caller=None,
) -> dict[str, Any]:
    attempt_dir = reserve_attempt_dir(out_dir, job["id"])
    eff_provider = "none" if prepare_only else resolve_provider(job, cli_provider=provider, host=host)
    eff_host = resolve_host(eff_provider, job, host)
    options = generation_options(job)
    model_name = job.get("model") or "none"

    record: dict[str, Any] = {
        "id": job["id"],
        "provider": eff_provider,
        "attempt_dir": attempt_dir.relative_to(out_dir).as_posix(),
        "started_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "model": model_name,
        "model_digest": (model_digests or {}).get(model_name) if eff_provider == "ollama" else None,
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
        record.update(
            input_hashes=hashes,
            prompt_sha256=sha256_bytes(prompt.encode("utf-8")),
            estimated_prompt_tokens=estimate,
        )

        if eff_provider == "none":
            record["state"] = "PREPARED"
            record["reason"] = "prepared without model invocation (optional model step skipped)"
            return record

        if eff_provider == "ollama" and estimate + num_predict + HEADROOM_TOKENS > num_ctx:
            record["reason"] = "pre-flight estimate exceeds context; split the packet or raise num_ctx"
            return record

        started = time.time()
        if eff_provider == "ollama":
            caller = ollama_caller or call_ollama
            reply = caller(eff_host, job, prompt, timeout)
        elif eff_provider == "openai":
            reply = call_openai_compat(eff_host, job, prompt, timeout)
        elif eff_provider == "anthropic":
            reply = call_anthropic(eff_host, job, prompt, timeout)
        elif eff_provider == "gemini":
            reply = call_gemini(eff_host, job, prompt, timeout)
        elif eff_provider == "command":
            reply = call_command(job, prompt, timeout, default_cmd=default_cmd)
        else:
            raise ValueError(f"unsupported provider {eff_provider!r}")

        record["wall_seconds"] = round(time.time() - started, 1)
        content = reply.get("message", {}).get("content", "")
        record.update(
            reply_model=reply.get("model"),
            reply_sha256=sha256_bytes(content.encode("utf-8")),
            prompt_eval_count=reply.get("prompt_eval_count"),
            eval_count=reply.get("eval_count"),
            done=reply.get("done"),
            done_reason=reply.get("done_reason"),
            total_duration_s=round((reply.get("total_duration") or 0) / 1e9, 1),
        )
        _write(attempt_dir / "reply.txt", content)
        thinking = reply.get("message", {}).get("thinking")
        if thinking:
            _write(attempt_dir / "thinking.txt", thinking)

        pec = reply.get("prompt_eval_count")
        usage_optional = bool(reply.get("usage_optional"))
        if not reply.get("done") or (pec is None and not usage_optional):
            record["reason"] = "missing completion or usage data"
        elif reply.get("done_reason") == "length" or (reply.get("eval_count") or 0) >= num_predict:
            record["reason"] = "output budget reached; revise the packet or raise num_predict"
        elif eff_provider == "ollama" and (pec or 0) + num_predict + HEADROOM_TOKENS > num_ctx:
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
    except (urllib.error.URLError, OSError, ValueError, RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        record["reason"] = f"{type(exc).__name__}: {exc}"
    finally:
        _write(attempt_dir / "record.json", json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    return record


def load_jobs(path: Path) -> list[dict[str, Any]]:
    jobs = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(jobs, dict):
        jobs = [jobs]
    for job in jobs:
        validate_packet_id(job.get("id"))
    return jobs


def select_jobs(jobs: list[dict[str, Any]], only: list[str] | None) -> list[dict[str, Any]]:
    if not only:
        return jobs
    known = {j["id"] for j in jobs}
    unknown = sorted(set(only) - known)
    if unknown:
        raise ValueError(f"--only names unknown packet IDs: {', '.join(unknown)} (known: {', '.join(sorted(known))})")
    wanted = set(only)
    return [j for j in jobs if j["id"] in wanted]


def main(argv: list[str] | None = None, *, default_provider: str = "auto", default_out_subdir: str = "model_runs") -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", required=True, type=Path)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument(
        "--provider",
        choices=SUPPORTED_PROVIDERS,
        default=default_provider,
        help="model backend: auto, none (no model), ollama, openai (local vLLM/llama.cpp/LM Studio or cloud), anthropic, gemini, command",
    )
    ap.add_argument("--prepare-only", action="store_true", help="write prompts and input hashes without calling any model")
    ap.add_argument("--host", default=None, help="override provider base URL (e.g. http://127.0.0.1:11434 or http://127.0.0.1:8000/v1)")
    ap.add_argument("--model", default=None, help="optional override model name applied to packets that omit 'model'")
    ap.add_argument("--command", nargs="+", default=None, help="CLI command + args when --provider command is used")
    ap.add_argument("--max-parallel", type=int, default=2)
    ap.add_argument("--timeout-sec", type=int, default=1800)
    ap.add_argument("--only", nargs="*", help="run only these packet IDs; an unknown ID is an error")
    args = ap.parse_args(argv)

    try:
        validate_packet_id(args.run_id)
        jobs = select_jobs(load_jobs(args.jobs), args.only)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.model:
        jobs = [{**j, "model": j.get("model") or args.model} for j in jobs]

    ids = [j["id"] for j in jobs]
    if len(ids) != len(set(ids)):
        print("error: duplicate packet IDs", file=sys.stderr)
        return 2
    if not jobs:
        print("error: no packets to run", file=sys.stderr)
        return 2

    out_dir = args.out_dir or resolve_root() / "evidence" / default_out_subdir / args.run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    uses_ollama = not args.prepare_only and any(
        resolve_provider(j, cli_provider=args.provider, host=args.host) == "ollama" for j in jobs
    )
    model_digests: dict[str, str] | None = None
    if uses_ollama:
        ollama_host = resolve_host("ollama", {}, args.host)
        try:
            model_digests = fetch_model_digests(ollama_host)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            print(f"warning: could not read Ollama model digests: {exc}", file=sys.stderr)

    records = []
    with cf.ThreadPoolExecutor(max_workers=max(1, args.max_parallel)) as pool:
        futures = {
            pool.submit(
                run_job,
                j,
                args.host,
                out_dir,
                args.timeout_sec,
                model_digests,
                provider=args.provider,
                prepare_only=args.prepare_only,
                default_cmd=args.command,
            ): j["id"]
            for j in jobs
        }
        for fut in cf.as_completed(futures):
            rec = fut.result()
            records.append(rec)
            print(
                f"{rec['id']:<24} {rec['provider']:<10} {str(rec['model']):<22} {rec['state']:<9} "
                f"{rec['attempt_dir']:<28} in={rec.get('prompt_eval_count')} out={rec.get('eval_count')} "
                f"t={rec.get('wall_seconds')}s {rec.get('reason', '')}",
                flush=True,
            )
    ok_states = {"PROPOSED", "PREPARED"}
    return 0 if all(r["state"] in ok_states for r in records) else 1


if __name__ == "__main__":
    sys.exit(main())
