"""Evaluate AI extraction on the PDF versions of the sample; write eval/results-pdf.md.

AI_GATEWAY_API_KEY=... python eval/run_pdf.py      (one gateway request per PDF: 14 requests)
python eval/run_pdf.py --cached                     (rescore the saved extractions in eval/pdf-extractions.json: no key)

uv run --with pydantic --with pypdf python eval/run_pdf.py --claude-code
    The same prompt and output schema through headless Claude Code (`claude -p`) on the Claude subscription, no API key:
    14 PDFs plus the injected B/L of tests/test_injection.py. Writes eval/pdf-claude-code.json,
    eval/results-pdf-claude-code.md (with latency and cost per document) and tests/fixtures/injection/reply_live.json.
    `--claude-code --cached` rescores it.

Ground truth is the text parser on the .txt originals. For each PDF document it reports which fields the
model read correctly, how many were verified against the PDF's own text (impossible for scans: no text layer),
and whether the final verdict and discrepancies match the text run.
"""
import datetime
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lc_checker import check, findings_for, llm  # noqa: E402
from lc_checker.parse import normalize_fields, parse_document, parse_mt700  # noqa: E402

import json  # noqa: E402

CACHE = ROOT / "eval" / "pdf-extractions.json"
CC_CACHE, CC_RESULTS = ROOT / "eval" / "pdf-claude-code.json", ROOT / "eval" / "results-pdf-claude-code.md"
INJECTION = ROOT / "tests" / "fixtures" / "injection"

CC_MODEL = "claude-sonnet-5-5"  # Claude Code's id for the production model, anthropic/claude-sonnet-5.5
PRICES = {"model": "Claude Sonnet 5.5", "input": 2.00, "output": 10.00,  # USD per million tokens, list price
          "source": "https://platform.claude.com/docs/en/about-claude/pricing", "read": "2026-12-13"}
LAST_CALL: dict = {}  # seconds and tokens of the last claude_code_ask
GUARD_KEYS = {"overrides", "model_reading", "alt_readings", "model_provenance"}  # what page_wins adds; rebuilt on rescore

TXT = ROOT / "examples" / "lead-silver-ore"
SETS = {"text-layer PDF": ROOT / "examples" / "lead-silver-ore-pdf", "scanned PDF": ROOT / "examples" / "lead-silver-ore-scan"}
SKIP = {"raw", "name", "kind", "provenance"}


def claude_code_ask(parts, schema):
    """Stand-in for llm._ask: the same prompt and output schema through headless Claude Code, which bills the Claude
    subscription. Claude Code adds a tool turn (the model calls Read on the PDF, then answers) and a short system prompt,
    so its seconds and tokens overstate one direct gateway request."""
    pdf = next(p[1] for p in parts if isinstance(p, tuple))
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "document.pdf"
        path.write_bytes(pdf)
        cmd = ["claude", "-p", "--model", CC_MODEL, "--output-format", "json", "--tools", "Read", "--allowedTools", "Read",
               "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
               "--system-prompt", "You read one document with the Read tool and answer only with the requested structured output.",
               "--json-schema", json.dumps(llm._models()[0].model_json_schema()),
               f"Read the PDF at {path} with the Read tool. " + parts[-1]]
        out = json.loads(subprocess.run(cmd, cwd=d, capture_output=True, text=True, check=True).stdout)
    if out.get("is_error") or not out.get("structured_output"):
        raise RuntimeError(f"claude -p failed: {out.get('subtype')} {str(out.get('result'))[:200]}")
    usage = [v for k, v in out["modelUsage"].items() if k.startswith(CC_MODEL)]  # may be keyed by a resolved, longer id
    if len(usage) != 1:
        raise RuntimeError(f"expected one {CC_MODEL} entry in modelUsage, got {list(out['modelUsage'])}")
    u = usage[0]
    LAST_CALL.clear()
    LAST_CALL.update(seconds=round(out["duration_ms"] / 1000, 2), output_tokens=u["outputTokens"],
                         input_tokens=u["inputTokens"] + u["cacheReadInputTokens"] + u["cacheCreationInputTokens"])
    return out["structured_output"]


def cost(call):
    """Estimate: every input token at the base input price (no cache discount), every output token at the output price."""
    return (call["input_tokens"] * PRICES["input"] + call["output_tokens"] * PRICES["output"]) / 1e6


def latency_lines(run, calls):
    rows = [(label, name, c) for label, docs in calls.items() for name, c in docs.items()]
    secs = sorted(c["seconds"] for *_, c in rows)
    return ["## Latency and cost per document", "",
            f"Measured on {run['date']} with `{run['model']}` through {run['via']}, one PDF per run. Cost is an estimate: tokens × "
            f"the public API list price for {PRICES['model']} (${PRICES['input']:.2f} input, ${PRICES['output']:.2f} output per "
            f"million tokens, {PRICES['source']}, read {PRICES['read']}), every input token priced as uncached.", "",
            f"Per document ({len(rows)} runs): median **{secs[len(secs) // 2]:.1f} s** (min {secs[0]:.1f}, max {secs[-1]:.1f}); "
            f"mean estimated cost **${sum(cost(c) for *_, c in rows) / len(rows):.4f}**.", "",
            "| set | document | seconds | input tokens | output tokens | estimated USD |", "|---|---|---|---|---|---|",
            *[f"| {label} | {name} | {c['seconds']:.1f} | {c['input_tokens']} | {c['output_tokens']} | {cost(c):.4f} |"
              for label, name, c in rows], ""]


def record_injection():
    """One live run on the injected B/L: keep the model's raw reply for tests/test_injection.py."""
    raw = {}
    real = llm._ask
    llm._ask = lambda parts, schema: raw.setdefault("reply", real(parts, schema))
    try:
        llm.extract(pdf_bytes=(INJECTION / "02_bill_of_lading_injected.pdf").read_bytes())
    finally:
        llm._ask = real
    (INJECTION / "reply_live.json").write_text(json.dumps(
        {"_note": f"Recorded, not edited: {CC_MODEL} through headless Claude Code on {datetime.date.today()}, "
                  "production extraction prompt and schema, on the injected PDF.", "call": dict(LAST_CALL),
         "reply": raw["reply"]}, indent=1) + "\n")
    return dict(LAST_CALL)


def from_cache(saved):
    """The guard as it is now, run on the model's own saved reading (not on the page values the old guard put in)."""
    raw = llm.model_reading(saved)
    doc = normalize_fields({k: v for k, v in raw.items() if k not in GUARD_KEYS})
    return llm.page_wins(doc, saved.get("raw") or "")


def main():
    cached = "--cached" in sys.argv
    via_cc = "--claude-code" in sys.argv
    cache, results = (CC_CACHE, CC_RESULTS) if via_cc else (CACHE, ROOT / "eval" / "results-pdf.md")
    if cached:
        saved = json.loads(cache.read_text())
    elif via_cc:
        llm._ask = claude_code_ask
        saved = {"_run": {"model": CC_MODEL, "via": "headless Claude Code (`claude -p`)", "date": datetime.date.today().isoformat()},
                 "_calls": {}}
    elif not llm.available():
        print("Set AI_GATEWAY_API_KEY (and pip install -e '.[ai]') to run the PDF evaluation, or use --cached.")
        return 2
    else:
        saved = {}
    lc_text = (TXT / "00_mt700.txt").read_text()
    lc = parse_mt700(lc_text)
    text_report = check(lc_text, [(p.name, p.read_text()) for p in sorted(TXT.glob("0[1-9]_*.txt"))], use_llm=False)
    want = sorted((f["rule"], f["document"]) for f in text_report["findings"] if f["severity"] == "discrepancy")
    lines = [] if not via_cc else [
        "# PDF extraction results through Claude Code", "",
        f"Model: `{CC_MODEL}`, the production model (`{llm.MODEL}`), run on {saved['_run']['date']} through "
        f"{saved['_run']['via']} on the Claude subscription, with the production extraction prompt and output schema, one PDF "
        "per run. Ground truth: the text parser on the .txt originals. Rescore: `python eval/run_pdf.py --claude-code --cached`. "
        "The gateway run, with its history, is in [results-pdf.md](results-pdf.md).", "",
        "Seven synthetic documents generated by `scripts/make_pdfs.py`, typed; the scans are rotated and noisy but far cleaner "
        "than real ones. This says the pipeline works, not how a model reads real, messy trade documents.", ""]
    lines += [] if via_cc else ["# PDF extraction results", "",
             f"Model: `{llm.MODEL}` through Vercel AI Gateway, one request per PDF. Ground truth: the text parser on the .txt originals. "
             "Rescore without a key: `python eval/run_pdf.py --cached`.", "",
             "Scans have no text layer, so no value on them can be verified against the page: every scanned value is marked "
             "'no text layer' (check by eye), and rules that look for text on the page (B/L date on the invoice, clausing, on-board "
             "notation) report 'not checked' instead of deciding.", "",
             "Two runs, both published honestly. First run: the scanned invoice got two false discrepancies (contract number and "
             "B/L date 'not on the invoice'), because those rules searched the empty page text of the scan; fixed as above. "
             "Second run (the one below): every field the documents have was read right, but on the scanned invoice the model "
             "returned 'packages: 5' for a field the invoice does not have; its quote, 'Packing: big bags in 5 x 20ft containers', "
             "is real, so the value is the container count put in the wrong field. The cross-document check turned it into a false "
             "discrepancy. Quote verification would not have caught it even on a text-layer PDF: it proves a value is on the page, "
             "not that it belongs to that field. The column 'not on the document' lists values for fields the text parser does not "
             "read; the insurance and cover-letter parties there are right, packages = 5 is the one error.", "",
             "Seven synthetic documents generated by `scripts/make_pdfs.py`, typed; the scans are rotated and noisy but far cleaner than real ones. This says the pipeline works, not how a "
             "model reads real, messy trade documents.", ""]
    for label, folder in SETS.items():
        docs, per, guarded = [], Counter(), []
        rows = []
        for pdf in sorted(folder.glob("*.pdf")):
            truth = parse_document((TXT / f"{pdf.stem}.txt").read_text(), pdf.name)
            if cached:
                got = from_cache(saved[label][pdf.name])
            else:
                got = {**llm.extract(pdf_bytes=pdf.read_bytes()), "name": pdf.name}
                saved.setdefault(label, {})[pdf.name] = got
                if via_cc:
                    saved["_calls"].setdefault(label, {})[pdf.name] = dict(LAST_CALL)
            docs.append(got)  # the rules see the guarded document, as in production
            guarded += [f"{pdf.name} {o[0]}" for o in got.get("overrides") or []]
            seen = llm.model_reading(got)  # the scores below grade what the model read, before the guard replaced anything
            fields = [f for f in truth if f not in SKIP and truth[f] not in (None, "", [])]
            ok = [f for f in fields if llm.same(seen.get(f), truth[f])]
            wrong = [f for f in fields if f in seen and f not in ok]
            missing = [f for f in fields if f not in seen]
            invented = [f for f in llm.FIELD_LABELS if seen.get(f) not in (None, "", []) and f not in fields]  # not on the document
            status = Counter(v["status"] for v in seen.get("provenance", {}).values())
            per.update(fields=len(fields), ok=len(ok), wrong=len(wrong), missing=len(missing), invented=len(invented), verified=status["verified"],
                       kind_ok=int(seen.get("kind") == truth["kind"]), docs=1)
            rows.append(f"| {pdf.name} | {seen.get('kind')} | {len(ok)}/{len(fields)} | {', '.join(wrong) or '–'} | {', '.join(missing) or '–'} | "
                        + (", ".join(f"{f} = {seen[f]}" for f in invented) or "–") + " | "
                        + ", ".join(f"{k} {v}" for k, v in sorted(status.items())) + " |")
        found = sorted((f.rule, f.document) for f in findings_for(lc, docs, False) if f.severity == "discrepancy")
        lines += [f"## {label}", "",
                  f"Fields read correctly: **{per['ok']}/{per['fields']}** ({per['ok'] / max(1, per['fields']):.0%}); "
                  f"values returned for fields the document does not have: {per['invented']}; "
                  f"document type right {per['kind_ok']}/{per['docs']}; fields verified against the PDF text: {per['verified']}.",
                  f"Discrepancies vs the text run: {'identical' if found == want else 'DIFFERENT'} "
                  f"({len(found)} found, {len(want)} expected).", "",
                  "| document | kind | correct | wrong | missing | not on the document | provenance |", "|---|---|---|---|---|---|---|", *rows, ""]
        if found != want:
            lines += [f"Missed: {sorted((Counter(want) - Counter(found)).elements())}",  # counts, as found != want compares
                      f"Extra: {sorted((Counter(found) - Counter(want)).elements())}", ""]
        if via_cc:
            lines += [f"Prompt-injection guard: the AI value differed from the page's labelled line (beyond case and spacing) on "
                      f"{len(guarded)} fields of this set{': ' + ', '.join(guarded) if guarded else ''}. Each one is a review "
                      "finding, so a set with one can never be COMPLIANT. The field scores above grade the model's own reading, "
                      "before the guard; the discrepancies come from the guarded documents, as in production.", ""]
    if via_cc:
        if not cached:
            saved["_calls"]["injected PDF"] = {"02_bill_of_lading_injected.pdf": record_injection()}
        lines += latency_lines(saved["_run"], saved["_calls"])
    if not cached:
        cache.write_text(json.dumps(saved, indent=1, default=str) + "\n")
    results.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
