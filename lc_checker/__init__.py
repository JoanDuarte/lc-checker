"""lc-checker: review shipping documents against a letter of credit before the bank does."""
from . import llm
from .parse import parse_mt700, parse_document
from .rules import run_rules, DISCREPANCY, REVIEW, NOT_CHECKED, OK


def check(lc_text, files, use_llm=None):
    """files: list of (filename, str | bytes). Returns a JSON-serialisable report."""
    use_llm = llm.available() if use_llm is None else use_llm
    lc = parse_mt700(lc_text)
    docs, notes = [], []
    for fname, content in files:
        if isinstance(content, bytes):
            if not fname.lower().endswith(".pdf"):
                content = content.decode("utf-8", "replace")
            elif use_llm:
                docs.append({**llm.extract(pdf_bytes=content), "name": fname})
                continue
            else:
                notes.append(f"{fname}: PDF skipped. Set ANTHROPIC_API_KEY to extract fields from PDFs, or supply text.")
                continue
        doc = parse_document(content, fname)
        if not doc["kind"] and use_llm:
            doc = {**llm.extract(text=content), "name": fname}
        if not doc["kind"]:
            notes.append(f"{fname}: could not tell what document this is; ignored.")
            continue
        docs.append(doc)

    findings = run_rules(lc, docs)
    if use_llm:
        findings += llm.compare_descriptions(lc, docs)
    else:
        notes.append("Rules-only mode: goods descriptions on non-invoice documents (UCP 600 Art. 14(e)) were not compared. Set ANTHROPIC_API_KEY to enable.")

    order = {DISCREPANCY: 0, REVIEW: 1, NOT_CHECKED: 2, OK: 3}
    findings.sort(key=lambda f: order[f.severity])
    counts = {s: sum(f.severity == s for f in findings) for s in order}
    return {
        "lc": {k: str(lc[k]) for k in ("lc_number", "beneficiary", "applicant", "currency", "amount",
                                       "expiry_date", "latest_shipment", "port_of_loading", "port_of_discharge")},
        "documents": [{"name": d["name"], "kind": d["kind"]} for d in docs],
        "findings": [f.to_dict() for f in findings],
        "counts": counts,
        "verdict": "DISCREPANT" if counts[DISCREPANCY] else ("REVIEW" if counts[REVIEW] else "COMPLIANT"),
        "mode": "rules + Claude" if use_llm else "rules only",
        "notes": notes,
    }
