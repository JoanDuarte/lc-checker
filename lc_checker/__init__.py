"""lc-checker: review shipping documents against a letter of credit before the bank does."""
from . import llm
from .parse import parse_mt700, parse_document
from .rules import run_rules, unreadable_numbers, DISCREPANCY, REVIEW, NOT_CHECKED, OK

ORDER = {DISCREPANCY: 0, REVIEW: 1, NOT_CHECKED: 2, OK: 3}


def read_documents(files, use_llm, currency=""):
    """files: list of (filename, str | bytes) -> (parsed docs, notes)."""
    docs, notes = [], []
    for fname, content in files:
        if isinstance(content, bytes):
            if not fname.lower().endswith(".pdf"):
                content = content.decode("utf-8", "replace")
            elif use_llm:
                docs.append({**llm.extract(pdf_bytes=content, currency=currency), "name": fname})
                continue
            else:
                notes.append(f"{fname}: PDF skipped. Set AI_GATEWAY_API_KEY to extract fields from PDFs, or supply text.")
                continue
        doc = parse_document(content, fname, currency)
        if not doc["kind"] and use_llm:
            doc = {**llm.extract(text=content, currency=currency), "name": fname}
        if not doc["kind"]:
            notes.append(f"{fname}: could not tell what document this is; ignored.")
            continue
        docs.append(doc)
    return docs, notes


def findings_for(lc, docs, use_llm, typed_by_ai=False):
    findings = llm.check_ai_read(docs, typed_by_ai) + unreadable_numbers(docs) + run_rules(lc, docs)
    if use_llm:
        findings += llm.check_provenance(docs)
        findings += llm.compare_descriptions(lc, docs)
    findings.sort(key=lambda f: ORDER[f.severity])
    return findings


def summary(findings):
    counts = {s: sum(f.severity == s for f in findings) for s in ORDER}
    verdict = "DISCREPANT" if counts[DISCREPANCY] else ("REVIEW" if counts[REVIEW] else "COMPLIANT")
    return counts, verdict


def check(lc_text, files, use_llm=None, amendments=None, costs=None, typed_by_ai=False):
    """files: list of (filename, str | bytes); amendments: MT707 texts; costs: overrides for remedy.DEFAULT_COSTS;
    typed_by_ai: the caller is an AI that typed the texts.
    Returns a JSON-serialisable report."""
    from .parse import mt700_tags
    from .remedy import estimate
    from .review import discrepancy_fee, DISCLAIMER
    use_llm = llm.available() if use_llm is None else use_llm
    amend = None
    original_text = lc_text
    if amendments:
        from .amend import apply_amendments, unread_clauses
        amend = {**apply_amendments(lc_text, amendments), "unread": unread_clauses(lc_text, amendments)}
        lc_text = amend["in_force"]
    lc = parse_mt700(lc_text)
    lc["unread"] = amend["unread"][0] if amend else []
    lc["compared"] = {}  # words the signature rule has compared: one cap for the whole request
    docs, notes = read_documents(files, use_llm, lc["currency"])
    findings = findings_for(lc, docs, use_llm, typed_by_ai)
    if not use_llm:
        notes.append("Rules-only mode: goods descriptions on non-invoice documents (UCP 600 Art. 14(e)) were not compared. Set AI_GATEWAY_API_KEY to enable.")
    elif llm.descriptions_to_compare(docs):
        notes.append("The comparison of goods descriptions on non-invoice documents (UCP 600 Art. 14(e)) was made by AI. "
                     "A person should confirm it.")
    counts, verdict = summary(findings)
    finding_dicts = [f.to_dict() for f in findings]
    fee = discrepancy_fee(mt700_tags(lc_text))
    cost = estimate(lc, docs, finding_dicts, fee[1] if fee else None, costs)
    report = {
        "lc": {k: str(lc[k]) for k in ("lc_number", "beneficiary", "applicant", "currency", "amount",
                                       "expiry_date", "latest_shipment", "port_of_loading", "port_of_discharge")},
        "documents": [{"name": d["name"], "kind": d["kind"], "text": d.get("raw") or "", "provenance": d.get("provenance") or {}}
                      for d in docs],
        "findings": finding_dicts,
        "cost": cost,
        "counts": counts,
        "verdict": verdict,
        "mode": f"rules + AI ({llm.MODEL})" if use_llm else "rules only",
        "notes": notes,
        "disclaimer": DISCLAIMER,
    }
    if amend:
        report["amendments"] = amendment_report(original_text, amend, findings, docs, use_llm, typed_by_ai, lc["compared"])
    return report


def amendment_report(original_text, amend, findings, docs, use_llm, typed_by_ai, compared):
    """Log, Art. 10 warnings, what accepting the pending amendments would change, and risks amendments add."""
    from .review import review, AMEND, NEGOTIATE
    out = {"log": amend["log"], "warnings": amend["warnings"]}

    def key(f):
        return (f.rule, f.document)
    if amend["has_pending"]:
        alt = findings_for({**parse_mt700(amend["with_pending"]), "unread": amend["unread"][1], "compared": compared}, docs, use_llm, typed_by_ai)
        now_bad = {key(f): f for f in findings if f.severity == DISCREPANCY}
        alt_bad = {key(f): f for f in alt if f.severity == DISCREPANCY}
        counts, verdict = summary(alt)
        out["if_pending_accepted"] = {
            "verdict": verdict, "counts": counts,
            "resolved": [f.to_dict() for k, f in now_bad.items() if k not in alt_bad],
            "introduced": [f.to_dict() for k, f in alt_bad.items() if k not in now_bad],
        }

    def risks(text):
        return {(r["id"], r["found"]): r for r in review(text)["risks"] if r["severity"] in (AMEND, NEGOTIATE)}
    before, in_force, pending = risks(original_text), risks(amend["in_force"]), risks(amend["with_pending"])
    out["new_risks"] = ([{**r, "source": "accepted amendments"} for k, r in in_force.items() if k not in before]
                        + [{**r, "source": "pending amendments"} for k, r in pending.items() if k not in before and k not in in_force])
    return out
