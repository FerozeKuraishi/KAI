```python
def parse_openjml_output(stdout: str, stderr: str, target_method_short: str, max_warnings: int = 100) -> dict[str, Any]:
    summary_m = SUMMARY_RE.search(stdout)
    summary = {k: int(v) for k, v in summary_m.groupdict().items()} if summary_m else None

    failures: list[dict[str, Any]] = []
    for m in VERIFY_DIAG_RE.finditer(stdout):
        d = m.groupdict()
        d["line"] = int(d["line"])
        if d["assoc_line"] is not None:
            d["assoc_line"] = int(d["assoc_line"])
        failures.append(d)

    # Extract method-scoped sections between `Starting proof of <fq_method>` and `Completed proof of <fq_method>`
    method_blocks: list[tuple[str, str]] = []
    block_re = re.compile(
        r"Starting proof of (?P<fqm>\S+) with prover (?P<prover>\S+)\n(?P<body>.*?)"
        r"Completed proof of (?P=fqm) with prover \S+ - (?P<outcome>[^\n]+)",
        re.DOTALL,
    )
    for bm in block_re.finditer(stdout):
        method_blocks.append((bm.group("fqm"), bm.group(0)))

    target_block = ""
    for fqm, full_blk in method_blocks:
        base_name = fqm.split("(")[0].split(".")[-1]
        if base_name == target_method_short or fqm.startswith(target_method_short):
            target_block = full_blk
            break
    if not target_block:
        target_block = stdout

    feas_checks: list[dict[str, Any]] = []
    for fm in FEAS_LINE_RE.finditer(target_block):
        fd = fm.groupdict()
        fd["line"] = int(fd["line"])
        feas_checks.append(fd)

    return {
        "summary": summary,
        "failures": failures,
        "target_block": target_block,
        "feas_checks": feas_checks,
    }
```

This implementation extracts the method-scoped sections between `Starting proof of <fq_method>` and `Completed proof of <fq_method>` and uses them for failure diagnostics. The function returns a dictionary containing the summary, failures, target block, and feasibility checks.
