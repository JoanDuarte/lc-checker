"""Evaluate AI extraction on the PDF versions of the sample; write eval/results-pdf.md.

AI_GATEWAY_API_KEY=... python eval/run_pdf.py      (one gateway request per PDF: 14 requests)

Ground truth is the text parser on the .txt originals. For each PDF document it reports which fields the
model read correctly, how many were verified against the PDF's own text (impossible for scans: no text layer),
and whether the final verdict and discrepancies match the text run.
"""
import os
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lc_checker import check, findings_for, llm  # noqa: E402
from lc_checker.parse import parse_document, parse_mt700  # noqa: E402

TXT = ROOT / "examples" / "lead-silver-ore"
SETS = {"text-layer PDF": ROOT / "examples" / "lead-silver-ore-pdf", "scanned PDF": ROOT / "examples" / "lead-silver-ore-scan"}
SKIP = {"raw", "name", "kind", "provenance"}


def same(a, b):
    if isinstance(a, float) or isinstance(b, float):
        try:
            return abs(float(a) - float(b)) < 1e-6
        except (TypeError, ValueError):
            return False
    if isinstance(a, list) or isinstance(b, list):
        return sorted(a or []) == sorted(b or [])
    sa, sb = re.sub(r"[^A-Z0-9]", "", str(a).upper()), re.sub(r"[^A-Z0-9]", "", str(b).upper())
    return sa == sb or (len(sa) > 6 and (sa in sb or sb in sa))


def main():
    if not llm.available():
        print("Set AI_GATEWAY_API_KEY (and pip install -e '.[ai]') to run the PDF evaluation.")
        return 2
    lc_text = (TXT / "00_mt700.txt").read_text()
    lc = parse_mt700(lc_text)
    text_report = check(lc_text, [(p.name, p.read_text()) for p in sorted(TXT.glob("0[1-9]_*.txt"))], use_llm=False)
    want = sorted((f["rule"], f["document"]) for f in text_report["findings"] if f["severity"] == "discrepancy")
    lines = ["# PDF extraction results", "", f"Model: `{llm.MODEL}` through Vercel AI Gateway. Ground truth: the text parser on the .txt originals.", ""]
    for label, folder in SETS.items():
        docs, per = [], Counter()
        rows = []
        for pdf in sorted(folder.glob("*.pdf")):
            truth = parse_document((TXT / f"{pdf.stem}.txt").read_text(), pdf.name)
            got = {**llm.extract(pdf_bytes=pdf.read_bytes()), "name": pdf.name}
            docs.append(got)
            fields = [f for f in truth if f not in SKIP and truth[f] not in (None, "", [])]
            ok = [f for f in fields if same(got.get(f), truth[f])]
            wrong = [f for f in fields if f in got and f not in ok]
            missing = [f for f in fields if f not in got]
            status = Counter(v["status"] for v in got.get("provenance", {}).values())
            per.update(fields=len(fields), ok=len(ok), wrong=len(wrong), missing=len(missing), verified=status["verified"],
                       kind_ok=int(got.get("kind") == truth["kind"]), docs=1)
            rows.append(f"| {pdf.name} | {got.get('kind')} | {len(ok)}/{len(fields)} | {', '.join(wrong) or '–'} | {', '.join(missing) or '–'} | "
                        + ", ".join(f"{k} {v}" for k, v in sorted(status.items())) + " |")
        found = sorted((f.rule, f.document) for f in findings_for(lc, docs, False) if f.severity == "discrepancy")
        lines += [f"## {label}", "",
                  f"Fields read correctly: **{per['ok']}/{per['fields']}** ({per['ok'] / max(1, per['fields']):.0%}); "
                  f"document type right {per['kind_ok']}/{per['docs']}; fields verified against the PDF text: {per['verified']}.",
                  f"Discrepancies vs the text run: {'identical' if found == want else 'DIFFERENT'} "
                  f"({len(found)} found, {len(want)} expected).", "",
                  "| document | kind | correct | wrong | missing | provenance |", "|---|---|---|---|---|---|", *rows, ""]
        if found != want:
            lines += [f"Missed: {sorted(set(want) - set(found))}", f"Extra: {sorted(set(found) - set(want))}", ""]
    (ROOT / "eval" / "results-pdf.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
