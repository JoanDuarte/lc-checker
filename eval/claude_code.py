"""Measure real extractions through headless Claude Code on a subscription (no API key).

uv run --with pydantic --with pypdf python eval/claude_code.py run PDF [PDF ...] [--raw DIR]
    one real model request per PDF, one after another; appends to eval/claude-code-runs.json
python eval/claude_code.py report
    writes eval/results-claude-code.md from that file; no model call, stdlib only
"""
import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path
from statistics import median
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "eval")]

from lc_checker import check, llm  # noqa: E402
from lc_checker.parse import normalize_fields, parse_document  # noqa: E402
from run_pdf import SETS, SKIP, TXT, same  # noqa: E402

RUNS = ROOT / "eval" / "claude-code-runs.json"
RESULTS = ROOT / "eval" / "results-claude-code.md"
MODEL = "claude-sonnet-5-5"
EFFORT = "high"
TIMEOUT = 900
PRICE = {"model": "Claude Sonnet 5.5", "input": 2.00, "output": 10.00, "read": "2026-12-21",
         "url": "https://platform.claude.com/docs/en/about-claude/pricing"}  # USD per million tokens


def tokens_in(usage):
    return usage["inputTokens"] + usage["cacheReadInputTokens"] + usage["cacheCreationInputTokens"]


def request(parts, schema, raw_dir, label):
    """One `claude -p` request. Returns the measured part of a run record, or raises RuntimeError."""
    content = [{"type": "document", "source": {"type": "base64", "media_type": p[0], "data": base64.b64encode(p[1]).decode()}}
               if isinstance(p, tuple) else {"type": "text", "text": p} for p in parts]
    message = json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"
    command = ["claude", "-p", "--model", MODEL, "--effort", EFFORT, "--input-format", "stream-json", "--output-format", "stream-json",
               "--verbose", "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
               "--system-prompt", "Answer only with the requested structured output.", "--json-schema", json.dumps(schema)]
    # An API key in the environment would move the call from the subscription to API billing.
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    with (tempfile.TemporaryDirectory() as cwd,
          tempfile.NamedTemporaryFile("w", prefix=f"{label}-", suffix=".jsonl", dir=raw_dir, delete=False) as raw):
        print(f"  raw output: {raw.name}")
        start = time.perf_counter()
        try:
            done = subprocess.run(command, input=message, stdout=raw, stderr=subprocess.PIPE, text=True, cwd=cwd, env=env, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"no answer after {TIMEOUT} s") from None
        seconds = time.perf_counter() - start
    print(f"  {seconds:.2f} s")
    events = [json.loads(line) for line in Path(raw.name).read_text().splitlines() if line.startswith("{")]
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    if result is None:
        raise RuntimeError(f"no result line (exit code {done.returncode}): {done.stderr.strip()[-300:]}")
    if result.get("is_error") or done.returncode:
        raise RuntimeError(f"claude reported an error (exit code {done.returncode}, {result.get('subtype')}): {str(result.get('result'))[:300]}")
    if not isinstance(result.get("structured_output"), dict):
        raise RuntimeError(f"no structured_output in the result ({result.get('subtype')})")
    usage = result.get("modelUsage", {})
    models = [m for m in usage if m.startswith(MODEL)]
    if len(models) != 1:
        raise RuntimeError(f"expected exactly one {MODEL} entry in modelUsage, got {sorted(usage)}")
    used = usage[models[0]]
    return {
        "model": models[0],
        "claude_code": next(e["claude_code_version"] for e in events if e.get("subtype") == "init"),
        "seconds": round(seconds, 3),
        "api_seconds": result["duration_api_ms"] / 1000,
        "turns": result["num_turns"],
        "input_tokens": tokens_in(used),
        "output_tokens": used["outputTokens"],
        "side_calls": {m: {"input_tokens": tokens_in(u), "output_tokens": u["outputTokens"]} for m, u in usage.items() if m != models[0]},
        "reply": result["structured_output"],
    }


def run(pdfs, raw_dir):
    import pypdf  # noqa: F401  (llm.text_layer returns "" without it, which would record a false scan)
    extraction = llm._models()[0]
    schema = extraction.model_json_schema()
    files = [(p.resolve().relative_to(ROOT).as_posix(), p.read_bytes()) for p in pdfs]
    runs = json.loads(RUNS.read_text()) if RUNS.exists() else []
    raw_dir = Path(raw_dir or tempfile.mkdtemp(prefix="claude-code-raw-")).resolve()
    raw_dir.mkdir(parents=True, exist_ok=True)
    print(f"raw output directory: {raw_dir}")
    failed = 0
    production_ask = llm._ask
    try:
        for file, pdf in files:
            def ask(parts, kind, file=file, pdf=pdf):
                if kind != "extraction":
                    raise ValueError(f"this runner only measures extraction, not {kind}")
                measured = request(parts, schema, raw_dir, "-".join(Path(file).with_suffix("").parts[-2:]))
                reply = extraction.model_validate(measured["reply"]).model_dump()
                runs.append({"file": file, "sha256": hashlib.sha256(pdf).hexdigest(), "date": date.today().isoformat(),
                             **measured, "text_layer": llm.text_layer(pdf)})
                RUNS.write_text(json.dumps(runs, indent=1) + "\n")
                return reply

            print(file)
            llm._ask = ask
            try:
                doc = llm.extract(pdf_bytes=pdf)
                print(f"  recorded: {doc['kind']}, {len(doc['provenance'])} fields")
            except Exception as e:
                failed += 1
                print(f"  FAILED: {type(e).__name__}: {e}")
    finally:
        llm._ask = production_ask
    print(f"{len(files) - failed} succeeded, {failed} failed; {len(runs)} runs in {RUNS.relative_to(ROOT)}")
    return 1 if failed else 0


def cost(r):
    return (r["input_tokens"] * PRICE["input"] + r["output_tokens"] * PRICE["output"]) / 1e6


def score(r):
    """For a sample PDF: (fields read right, fields on the document, {field not on the document: value returned}). None for any other file.

    Scores the model's own reading. llm.extract can replace a value with the one in the text layer, which would hide a misread.
    """
    path = ROOT / r["file"]
    if path.parent not in SETS.values():
        return None
    truth = parse_document((TXT / f"{path.stem}.txt").read_text())
    said = {f: r["reply"][f]["value"] for f in llm.FIELD_LABELS if (r["reply"].get(f) or {}).get("value")}
    got = normalize_fields(dict(said))
    fields = [f for f in truth if f not in SKIP and truth[f] not in (None, "", [])]
    extra = {f: v for f, v in said.items() if f not in fields}
    return sum(f in got and same(got[f], truth[f]) for f in fields), len(fields), extra


def replay(runs):
    """Check the recorded readings as one presentation: (discrepancies from the PDFs, discrepancies from the .txt originals).

    Uses the first run of each sample PDF. Each discrepancy is (rule, document).
    """
    first = {}
    for r in runs:
        if score(r):
            first.setdefault((ROOT / r["file"]).read_bytes(), r)
    lc, *texts = sorted(TXT.glob("*.txt"))

    def ask(parts, schema):  # No goods comparison was recorded. It only adds review findings, never a discrepancy.
        return first[parts[0][1]]["reply"] if schema == "extraction" else {"conflicts": []}

    def discrepancies(files, use_llm):
        findings = check(lc.read_text(), files, use_llm=use_llm)["findings"]
        return [(f["rule"], f["document"]) for f in findings if f["severity"] == "discrepancy"]

    with mock.patch.object(llm, "_ask", ask), mock.patch.object(llm, "text_layer", lambda pdf: first[pdf]["text_layer"]):
        from_pdfs = discrepancies([(Path(r["file"]).name, pdf) for pdf, r in first.items()], True)
    return from_pdfs, discrepancies([(p.name, p.read_text()) for p in texts], False)


def summary(runs):
    """Headline numbers over the sample runs. Trap PDFs are left out. Each spread is (median, lowest, highest)."""
    sample = [r for r in runs if score(r)]
    if not sample:
        raise ValueError("no runs of the sample PDFs recorded yet")

    def spread(values):
        values = list(values)
        return median(values), min(values), max(values)

    right, fields, extra = zip(*map(score, sample))
    return {"runs": len(sample), "documents": len({r["file"] for r in sample}), "fields_right": sum(right), "fields": sum(fields),
            "extra_values": sum(map(len, extra)),
            "cost_usd": spread(map(cost, sample)),
            **{k: spread(r[k] for r in sample) for k in ("seconds", "api_seconds", "input_tokens", "output_tokens")}}


def report_text(runs):
    s = summary(runs)
    from_pdfs, from_text = replay(runs)
    false_alarms = [d for d in from_pdfs if d not in from_text]
    unique = lambda key: ", ".join(sorted({r[key] for r in runs}))
    row = lambda label, key, fmt: "| " + " | ".join([label, *(fmt.format(v) for v in s[key])]) + " |"
    side = sorted({m for r in runs for m in r["side_calls"]})
    side_in, side_out = (median(sum(c[k] for c in r["side_calls"].values()) for r in runs) for k in ("input_tokens", "output_tokens"))
    lines = [
        "# Time and tokens per document, measured with Claude Code", "",
        f"Model: `{unique('model')}` at effort `{EFFORT}`, through headless Claude Code {unique('claude_code')} on a subscription. "
        f"Dates: {unique('date')}. Runs: {len(runs)}, of which {s['runs']} on {s['documents']} sample documents and "
        f"{len(runs) - s['runs']} on trap PDFs.", "",
        "Rebuild this file without a model call: `python eval/claude_code.py report`.", "",
        "## Per document", "",
        f"Over all {s['runs']} sample runs. A document that ran more than once counts once per run. Trap PDFs are left out.", "",
        "| | median | lowest | highest |", "|---|---|---|---|",
        row("wall seconds", "seconds", "{:.1f}"), row("API seconds", "api_seconds", "{:.1f}"),
        row("input tokens", "input_tokens", "{:,.0f}"), row("output tokens", "output_tokens", "{:,.0f}"),
        row("estimated cost (USD)", "cost_usd", "{:.4f}"), "",
        f"Fields read right: **{s['fields_right']}/{s['fields']}**. "
        f"Values returned for fields the document does not have: **{s['extra_values']}**, listed under [Every run](#every-run).", "",
        "## Effect on the check", "",
        f"Checked as one presentation, the first recorded reading of each of the {s['documents']} sample documents gives "
        f"**{len(from_pdfs)} discrepancies** where the text set gives **{len(from_text)}**. "
        f"False alarms: {'; '.join(f'`{rule}` ({document})' for rule, document in false_alarms) or 'none'}.", "",
        "The invoice has no packages field, but the model returned \"big bags in 5 x 20ft containers\" for it. The checker read that as "
        "5 packages, against 125 on the other documents. The words are on the page, so quote verification marks the value as verified. "
        "[results-pdf.md](results-pdf.md) describes the same error on a scan. This time it is on a PDF with a text layer.", "",
        "## Method", "",
        "- Each run is the production `llm.extract` on one PDF, with its gateway request replaced by one `claude -p` request. "
        "The PDF, the prompt and the output schema are the production ones. Runs go one after another.",
        "- Wall seconds cover the whole `claude` process: its start, the request, and Claude Code's own side call. "
        "A gateway request has neither the process start nor the side call.",
        "- API seconds are the `duration_api_ms` that Claude Code reports for the whole run. They can include the side call and can exceed "
        "the wall time when requests overlap.",
        f"- The side call is to {', '.join(f'`{m}`' for m in side) or 'no other model'}, with a median of {side_in:,.0f} input and "
        f"{side_out:,.0f} output tokens per run. Those tokens are not in the tables or the cost.",
        "- Input tokens are uncached, cache read and cache creation tokens together. They include what Claude Code adds to the request.",
        f"- Cost is an estimate, not a bill: tokens x list price for {PRICE['model']}, {PRICE['input']:.2f} USD per million input tokens and "
        f"{PRICE['output']:.2f} USD per million output tokens, from the [price list]({PRICE['url']}) read {PRICE['read']}. "
        "All input is priced as uncached.",
        "- Fields read right compares the model's own reading with the text parser on the .txt original, before `llm.extract` compares it "
        "with the PDF's text layer.",
        "- A field the document does not have is one the text parser does not read from the .txt original. The parties returned for the "
        "insurance certificate and the cover letter are on those pages. The packages value on the invoice is the error.",
        "- The runner prints failed calls. They are not in this file.", "",
        "The samples are synthetic and typed. These numbers are not real-world accuracy, and real scans can take longer and read worse.", "",
        "## Every run", "",
        "| document | wall seconds | tokens in | tokens out | estimated cost (USD) | fields read right | not on the document |",
        "|---|---|---|---|---|---|---|"]
    for r in runs:
        scored = score(r)
        lines.append(f"| {'/'.join(Path(r['file']).parts[-2:])} | {r['seconds']:.1f} | {r['input_tokens']:,} | {r['output_tokens']:,} | "
                     f"{cost(r):.4f} | " + (f"{scored[0]}/{scored[1]} | {', '.join(f'{f} = {v}' for f, v in scored[2].items()) or 'none'} |"
                                            if scored else "trap, not scored | |"))
    return "\n".join(lines) + "\n"


def report():
    text = report_text(json.loads(RUNS.read_text()))
    RESULTS.write_text(text)
    print(text, end="")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    runner = commands.add_parser("run", help="one real model request per PDF")
    runner.add_argument("pdf", nargs="+", type=Path)
    runner.add_argument("--raw", metavar="DIR", help="where raw output goes (default: a new temp dir); it holds session ids, so keep it out of git")
    commands.add_parser("report", help="write the results file from the recorded runs")
    args = parser.parse_args()
    return run(args.pdf, args.raw) if args.command == "run" else report()


if __name__ == "__main__":
    sys.exit(main())
