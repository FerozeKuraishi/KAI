```python
import os
import tempfile

# Change 1: Reserve retry attempt directories safely across concurrent CLI invocations
def get_retry_dir(out_dir: Path, attempt: int) -> Path:
    retry_dir = out_dir / f"retry_{attempt}"
    while retry_dir.exists():
        attempt += 1
        retry_dir = out_dir / f"retry_{attempt}"
    retry_dir.mkdir(parents=True, exist_ok=True)
    return retry_dir

# Change 2: Preserve the raw reply and extracted artifact and metadata separately for JSON and Markdown
def save_outputs(job: dict, out_dir: Path, content: str, block: str | None, record: dict):
    (out_dir / f"{job['id']}.md").write_text(content, encoding="utf-8", newline="\n")
    if block is not None:
        ext = EXTENSIONS.get(job["extract"], job["extract"])
        (out_dir / f"{job['id']}.{ext}").write_text(block, encoding="utf-8", newline="\n")
    (out_dir / f"{job['id']}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")

# Change 3: Reject unknown --only packet IDs before submitting work
def validate_only_ids(jobs: list[dict], only_ids: set[str]) -> None:
    unknown_ids = only_ids - {job["id"] for job in jobs}
    if unknown_ids:
        raise ValueError(f"Unknown packet IDs: {', '.join(unknown_ids)}")

# Modify main function to incorporate changes
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", required=True, type=Path)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--host", default="http://127.0.0.1:11434")
    ap.add_argument("--max-parallel", type=int, default=2,
                    help="concurrent packets; same-model packets still queue unless OLLAMA_NUM_PARALLEL > 1")
    ap.add_argument("--timeout-sec", type=int, default=1800)
    ap.add_argument("--only", nargs="*", help="run only these packet IDs")
    args = ap.parse_args()

    jobs = json.loads(args.jobs.read_text(encoding="utf-8-sig"))
    if isinstance(jobs, dict):  # a single packet, e.g. from PowerShell ConvertTo-Json unwrapping a 1-item array
        jobs = [jobs]
    if args.only:
        validate_only_ids(jobs, set(args.only))
        jobs = [j for j in jobs if j["id"] in set(args.only)]
    ids = [j["id"] for j in jobs]
    if len(ids) != len(set(ids)):
        print("duplicate packet IDs", file=sys.stderr)
        return 2
    out_dir = args.out_dir or ROOT / "evidence" / "ollama" / args.run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    records = []
    with cf.ThreadPoolExecutor(max_workers=max(1, args.max_parallel)) as pool:
        futures = {pool.submit(run_job, j, args.host, out_dir, args.timeout_sec): j["id"] for j in jobs}
        for fut in cf.as_completed(futures):
            rec = fut.result()
            records.append(rec)
            print(f"{rec['id']:<24} {rec['model']:<22} {rec['state']:<9} "
                  f"in={rec.get('prompt_eval_count')} out={rec.get('eval_count')} "
                  f"t={rec.get('wall_seconds')}s {rec.get('reason', '')}", flush=True)
    for rec in records:
        save_outputs(jobs[records.index(rec)], out_dir, rec.get("content", ""), rec.get("block", None), rec)
    return 0 if all(r["state"] == "PROPOSED" for r in records) else 1
```