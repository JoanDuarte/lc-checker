"""CLI: python -m lc_checker LC.txt DOC... | python -m lc_checker examples/lead-silver-ore"""
import argparse
import json
import os
import sys
from pathlib import Path

from . import check

COLORS = {"discrepancy": "31", "review": "33", "not_checked": "90", "ok": "32"}
LABEL = {"discrepancy": "DISCREPANCY", "review": "REVIEW", "not_checked": "NOT CHECKED", "ok": "OK"}


def paint(text, code, on):
    return f"\033[{code}m{text}\033[0m" if on else text


def render(report, color=True, show_ok=False):
    lc = report["lc"]
    out = [
        paint(f"LC {lc['lc_number']}", "1", color) + f"  {lc['currency']} {float(lc['amount']):,.2f}  "
        f"expires {lc['expiry_date']}  {lc['port_of_loading']} -> {lc['port_of_discharge']}",
        f"Beneficiary: {lc['beneficiary']}   Applicant: {lc['applicant']}",
        f"Documents: {', '.join(d['name'] for d in report['documents'])}   ({report['mode']})",
        "",
    ]
    n = 0
    for f in report["findings"]:
        if f["severity"] == "ok" and not show_ok:
            continue
        n += 1
        out.append(paint(f"{n}. [{LABEL[f['severity']]}] {f['document']}", COLORS[f["severity"]] + ";1", color)
                   + paint(f"  {f['reference']}", "90", color))
        out.append(f"   {f['found']}")
        if f["fix"]:
            out.append(paint(f"   Fix: {f['fix']}", "36", color))
        out.append("")
    c = report["counts"]
    out.append(paint(f"Verdict: {report['verdict']}", {"DISCREPANT": "31", "REVIEW": "33", "COMPLIANT": "32"}[report["verdict"]] + ";1", color)
               + f"  {c['discrepancy']} discrepancies, {c['review']} to review, {c['not_checked']} not checked, {c['ok']} checks passed")
    for note in report["notes"]:
        out.append(paint(f"Note: {note}", "90", color))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lc-checker", description="Check shipping documents against an MT700 letter of credit (UCP 600 / ISBP 821).")
    ap.add_argument("paths", nargs="+", help="a folder containing mt700.txt + documents, or MT700 file followed by document files")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    ap.add_argument("--all", action="store_true", help="also list checks that passed")
    ap.add_argument("--no-llm", action="store_true", help="rules only, even if ANTHROPIC_API_KEY is set")
    a = ap.parse_args(argv)

    paths = [Path(p) for p in a.paths]
    if len(paths) == 1 and paths[0].is_dir():
        folder = paths[0]
        lc_path = next((p for p in sorted(folder.iterdir()) if "mt700" in p.name.lower()), None)
        if not lc_path:
            ap.error(f"no file with 'mt700' in its name in {folder}")
        paths = [lc_path] + [p for p in sorted(folder.iterdir()) if p != lc_path and p.suffix.lower() in (".txt", ".pdf")]
    lc_text = paths[0].read_text()
    files = [(p.name, p.read_bytes() if p.suffix.lower() == ".pdf" else p.read_text()) for p in paths[1:]]

    report = check(lc_text, files, use_llm=False if a.no_llm else None)
    if a.json:
        print(json.dumps(report, indent=2))
    else:
        print(render(report, color=sys.stdout.isatty() and not os.environ.get("NO_COLOR"), show_ok=a.all))
    return 1 if report["verdict"] == "DISCREPANT" else 0


if __name__ == "__main__":
    sys.exit(main())
