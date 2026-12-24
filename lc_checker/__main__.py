"""CLI.

lc-checker examples/lead-silver-ore                  check a presentation against the credit
lc-checker review DRAFT_MT700 [--contract FILE]       review a draft credit before accepting it
"""
import argparse
import json
import os
import sys
from pathlib import Path

from . import check

COLORS = {"discrepancy": "31", "review": "33", "not_checked": "90", "ok": "32"}
LABEL = {"discrepancy": "DISCREPANCY", "review": "REVIEW", "not_checked": "NOT CHECKED", "ok": "OK"}


def plural(n, word):
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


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
        if f.get("remedy"):
            r = f["remedy"]
            out.append(paint(f"   Action: {r['action']} · {r['who']} · ~{plural(r['days'], 'day')}" + (f" · {lc['currency']} {r['cost']:,.0f}" if r["cost"] else ""), "90", color))
        out.append("")
    c = report["counts"]
    out.append(paint(f"Verdict: {report['verdict']}", {"DISCREPANT": "31", "REVIEW": "33", "COMPLIANT": "32"}[report["verdict"]] + ";1", color)
               + f"  {c['discrepancy']} discrepancies, {c['review']} to review, {c['not_checked']} not checked, {c['ok']} checks passed")
    out += render_cost(report)
    for note in report["notes"]:
        out.append(paint(f"Note: {note}", "90", color))
    if report.get("amendments"):
        out += render_amendments(report["amendments"], color)
    out.append(paint(report["disclaimer"], "90", color))
    return "\n".join(out)


def render_cost(report):
    c, ccy = report.get("cost"), report["lc"]["currency"]
    if not c or not c.get("as_is"):
        return []
    a, f = c["as_is"], c["fix_first"]
    out = ["", f"Cost of presenting as is: ~{ccy} {a['total']:,.0f} (fee {a['fees']:,.0f} + {a['days_late']} days of funding {a['funding']:,.0f}), "
               f"{plural(a['discrepancies'], 'discrepancy').replace('ys', 'ies')} for the buyer to waive.",
           f"Fix first, then present: ~{ccy} {f['total']:,.0f} ({f['days_late']} days), {plural(f['still_discrepant'], 'discrepancy').replace('ys', 'ies')} left.",
           f"Market exposure if the buyer refuses: {ccy} {c['exposure_per_pct']:,.0f} per 1% price fall on {ccy} {c['payable']:,.2f}.",
           f"Last day for presentation: {c['last_day']}" + (f"; planned {c['planned_presentation']}." if c.get("planned_presentation") else "."),
           "Assumptions (override with --costs FILE.json): " + ", ".join(f"{k} {v}" for k, v in c["assumptions"].items()) + "."]
    return out


STATUS_COLOR = {"accepted": "32", "pending": "33", "rejected": "90"}


def render_amendments(a, color):
    out = ["", paint("Amendments (MT707), applied in order", "1", color)]
    for x in a["log"]:
        out.append(paint(f"  #{x['number']} {x['date']} {x['status'].upper()}", STATUS_COLOR.get(x["status"], "0"), color)
                   + "  " + "; ".join(x["changes"]))
    for w in a["warnings"]:
        out.append(paint(f"  Warning: {w}", "33", color))
    p = a.get("if_pending_accepted")
    if p:
        out.append(f"  If you accept the pending amendments: {p['verdict']}, {p['counts']['discrepancy']} discrepancies.")
        for f in p["resolved"]:
            out.append(paint(f"    clears: {f['document']}: {f['found']}", "32", color))
        for f in p["introduced"]:
            out.append(paint(f"    adds: {f['document']}: {f['found']}", "31", color))
        out.append(paint("    Presenting documents that only comply with the amended credit counts as accepting it (UCP 600 Art. 10(c)); "
                         "an amendment is accepted whole or not at all (Art. 10(e)).", "90", color))
    for r in a["new_risks"]:
        out.append(paint(f"  Risk added by {r['source']}: [{r['severity'].upper()}] {r['title']}: {r['found']}", "31", color))
        if r.get("amendment"):
            out.append(paint(f"    Ask for: {r['amendment']}", "36", color))
    return out


SEV = {"amend": ("AMEND", "31"), "negotiate": ("NEGOTIATE", "33"), "note": ("NOTE", "90")}
VERDICT_COLOR = {"DO NOT ACCEPT AS DRAFTED": "31", "NEGOTIATE": "33", "ACCEPTABLE": "32"}


def render_review(report, color=True):
    lc = report["lc"]
    out = [paint(f"Draft review: LC {lc['lc_number']}", "1", color) + f"  {lc['currency']} {float(lc['amount']):,.2f}  "
           f"expires {lc['expiry_date']}  latest shipment {lc['latest_shipment']}",
           f"Beneficiary: {lc['beneficiary']}   Applicant: {lc['applicant']}"
           + ("   (checked against the sales contract)" if report["contract"] else ""), ""]
    for n, r in enumerate(report["risks"], 1):
        label, code = SEV[r["severity"]]
        out.append(paint(f"{n}. [{label}] {r['title']}", code + ";1", color) + paint(f"  {r['field']} · {r['id']}", "90", color))
        out.append(f"   Draft: {r['found']}")
        out.append(f"   Why: {r['why']}")
        if r["amendment"]:
            out.append(paint(f"   Ask for: {r['amendment']}", "36", color))
        out.append("")
    c = report["counts"]
    out.append(paint(f"Verdict: {report['verdict']}", VERDICT_COLOR[report["verdict"]] + ";1", color)
               + f"  {c['amend']} to amend, {c['negotiate']} to negotiate, {c['note']} notes")
    out.append(paint(report["disclaimer"], "90", color))
    return "\n".join(out)


def main_review(argv):
    from .review import review
    ap = argparse.ArgumentParser(prog="lc-checker review", description="Review a draft MT700 from the seller's side before accepting it.")
    ap.add_argument("draft", help="draft MT700 text file, or a folder holding one (name contains 'mt700') and optionally contract.txt")
    ap.add_argument("--contract", help="sales contract key terms ('Label: value' lines)")
    ap.add_argument("--json", action="store_true", help="print the review as JSON")
    a = ap.parse_args(argv)
    draft, contract = Path(a.draft), Path(a.contract) if a.contract else None
    if draft.is_dir():
        contract = contract or (draft / "contract.txt" if (draft / "contract.txt").exists() else None)
        draft = next((p for p in sorted(draft.iterdir()) if "mt700" in p.name.lower()), None) or ap.error(f"no MT700 in {a.draft}")
    draft_text, contract_text = draft.read_text(), contract.read_text() if contract else None
    try:
        report = review(draft_text, contract_text)
    except ValueError as e:
        ap.exit(2, f"{ap.prog}: error: {e}\n")
    if a.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_review(report, color=sys.stdout.isatty() and not os.environ.get("NO_COLOR")))
    return 1 if report["verdict"] != "ACCEPTABLE" else 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "review":
        return main_review(argv[1:])
    ap = argparse.ArgumentParser(prog="lc-checker", description="Check shipping documents against an MT700 letter of credit (UCP 600 / ISBP 821).")
    ap.add_argument("paths", nargs="+", help="a folder containing mt700.txt + documents, or MT700 file followed by document files")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    ap.add_argument("--all", action="store_true", help="also list checks that passed")
    ap.add_argument("--no-llm", action="store_true", help="rules only, even if AI_GATEWAY_API_KEY is set")
    ap.add_argument("--costs", metavar="FILE.json", help="override cost assumptions (fees, cost_of_funds, waiver_days...)")
    ap.add_argument("--amend", nargs="+", metavar="MT707", help="MT707 amendment files, or a folder of them (applied in 26E order)")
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

    amendments = None
    if a.amend:
        mt707 = [q for p in map(Path, a.amend) for q in (sorted(p.glob("*.txt")) if p.is_dir() else [p])]
        amendments = [q.read_text() for q in mt707]
    costs = json.loads(Path(a.costs).read_text()) if a.costs else None
    try:
        report = check(lc_text, files, use_llm=False if a.no_llm else None, amendments=amendments, costs=costs)
    except ValueError as e:
        ap.exit(2, f"{ap.prog}: error: {e}\n")
    if a.json:
        print(json.dumps(report, indent=2))
    else:
        print(render(report, color=sys.stdout.isatty() and not os.environ.get("NO_COLOR"), show_ok=a.all))
    return 1 if report["verdict"] == "DISCREPANT" else 0


if __name__ == "__main__":
    sys.exit(main())
