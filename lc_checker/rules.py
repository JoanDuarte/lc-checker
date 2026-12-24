"""Deterministic UCP 600 / ISBP 821 checks.

Each rule takes (lc, docs) and returns a list of Finding. A rule whose input
field is missing returns a "not_checked" finding instead of silently passing.
"""
import re
from dataclasses import dataclass, asdict
from datetime import timedelta

from .parse import DOC_NAMES, SIGN_WORD, norm, port_matches, port_misspelled, read_insurance_type, read_signature

DISCREPANCY, REVIEW, NOT_CHECKED, OK = "discrepancy", "review", "not_checked", "ok"


@dataclass
class Finding:
    rule: str
    severity: str
    document: str
    reference: str
    found: str
    fix: str = ""

    def to_dict(self):
        return asdict(self)


CURRENCY_WORDS = {"US DOLLAR": "USD", "EURO": "EUR", "POUND STERLING": "GBP", "SWISS FRANC": "CHF", "YUAN": "CNY", "RENMINBI": "CNY"}


def currency_code(s, prefer=None):
    """'US Dollars (USD)' -> 'USD'. The credit's own code wins when the text names it."""
    up = (s or "").upper()
    codes = re.findall(r"\b[A-Z]{3}\b", up)
    if prefer and prefer in codes:
        return prefer
    words = next((c for w, c in CURRENCY_WORDS.items() if w in up), None)
    return words or (codes[0] if codes else up[:3])


def money(x, ccy="USD"):
    return f"{ccy} {x:,.2f}"


def by_kind(docs):
    out = {}
    for d in docs:
        out.setdefault(d.get("kind"), []).append(d)
    return out


def name(kind):
    return DOC_NAMES.get(kind, kind or "unknown")


def doc_label(d, docs):
    base = name(d.get("kind"))
    if sum(x.get("kind") == d.get("kind") for x in docs) > 1 and d.get("name"):
        return f"{base} ({d['name']})"
    return base


def shipment_dates(docs):
    return [d["on_board_date"] for d in by_kind(docs).get("bill_of_lading", ()) if d.get("on_board_date")]


def presentation_dates(docs):
    return [d["presentation_date"] for d in by_kind(docs).get("cover_letter", ()) if d.get("presentation_date")]


def scanned(d):
    """A document read by the model from an image: there is no page text to search for what is (not) on it."""
    return d.get("text_layer") is False


def signature_rule(kind):
    return kind.removeprefix("commercial_") + "_signature"


def quote(text, n=110):
    """Up to n characters of text, around the signature word when there is one."""
    word = SIGN_WORD.search(text.upper())
    start = max(0, word.start() - n // 2) if word and word.end() > n else 0
    cut = text[start:start + n].rstrip(".")
    return ("…" if start else "") + cut + ("…" if len(text) > start + n else "")


ART_3 = ("UCP 600 Art. 3 counts handwriting, a facsimile or perforated signature, a stamp, a symbol or any mechanical or electronic "
         "authentication as a signature.")
APPLICANT_SIGNS = re.compile(r"\b(?:COUNTER[- ]?)?SIGN(?:ED|ATURE) (?:BY|OF) (?:THE )?(?:APPLICANT|BUYER|OPENER)\b")
WANTS_APPLICANT = re.compile(rf"\bCOUNTER[- ]?SIGNED\b|{APPLICANT_SIGNS.pattern}")
NAMES_SIGNER = re.compile(r"\bSIGNED BY\b|\bSIGNATURE OF\b")


def names_applicant(lc, line):
    applicant = norm(lc["applicant"])
    return bool(applicant and applicant in norm(line)) or bool(re.search(r"\b(APPLICANT|BUYER|OPENER)\b", norm(line)))


def signature(lc, d, docs, clauses):
    """The finding on one document the credit asks to be signed, or None when its text shows the signature."""
    clause = next((c for c in clauses if c["certain"]), clauses[0])
    certain, asks = clause["certain"], quote(clause["text"])
    here = f"\"{d['name']}\"" if doc_label(d, docs) != name(d["kind"]) else "this document"
    state, line = read_signature(d.get("raw") or "", d["kind"],
                                 [d.get("issuer"), lc["beneficiary"] if d["kind"] in ("commercial_invoice", "packing_list") else ""])
    demand = f"{clause['field']} asks for a signature: \"{asks}\"." if certain else (
        f"{clause['field']} mentions a signature, and this check cannot tell for certain whether it asks for one on this document: \"{asks}\".")
    make = lambda severity, found, fix: Finding(signature_rule(d["kind"]), severity, name(d["kind"]),
                                                f"{clause['field']}; UCP 600 Art. 3, 14(a); ISBP 821 section A (signatures)", f"{demand} {found}", fix)
    if state == "absent" and (d.get("from_pdf") or scanned(d)):
        return make(REVIEW, f"The text of {here}, a PDF, shows no signature. A signature can be an image, which this check does not see.", "Confirm by eye that it is signed.")
    if state == "absent":
        shows = f"The text of {here} shows " + (f"\"{quote(line)}\"." if line else "no signature.")
        if certain:
            return make(DISCREPANCY, shows, "Have the party that must sign it sign it, then present the signed document.")
        return make(REVIEW, shows, "Read the clause. If it covers this document, have it signed before presenting.")
    if state == "unclear":
        return make(REVIEW, f"The text of {here} shows \"{quote(line)}\", which may or may not be a signature.", f"Check the original. {ART_3}")
    if any(WANTS_APPLICANT.search(c["text"].upper()) for c in clauses) and not names_applicant(lc, line):
        return make(REVIEW, f"The text of {here} shows \"{quote(line)}\", which does not name the applicant, so this check cannot tell who signed.",
                    "Check on the original that the party the credit names signed it.")
    return None


def signatures(lc, docs):
    """(findings, what the passed line can say about signatures). A mention that no rule can tie to a document is a review, never a pass."""
    clauses, out, asked = lc["signature_clauses"], [], []
    strange = [c for c in clauses if c["kind"] == "other"]
    for kind, presented in by_kind(docs).items():
        mine = [c for c in clauses if c["kind"] in (kind, None)]
        if mine and kind != "cover_letter":
            asked += mine
            out += [f for d in presented if (f := signature(lc, d, docs, mine))]
    if strange:
        texts, fields = list(dict.fromkeys(c["text"] for c in strange)), " and ".join(sorted({c["field"] for c in strange}))
        out.append(Finding("document_signature", REVIEW, "Unrecognised document", f"{fields}; UCP 600 Art. 14(a); ISBP 821 section A (signatures)",
                           f"{fields} mentions a signature, and this check cannot tie it to a document it reads: " + "; ".join(f"\"{quote(t)}\"" for t in texts[:5])
                           + (f" and {len(texts) - 5} more" if len(texts) > 5 else "") + ".",
                           "Read the clause. If it asks for a signed document, confirm by eye that the document is there and signed."))
    signed = ", and signed where the credit asks" if asked and not out else ""
    if signed and any(NAMES_SIGNER.search(c["text"].upper()) for c in asked):
        signed += ". Who signed is not checked"
    return out, signed


def required_documents(lc, docs):
    have = by_kind(docs)
    out = []
    for kind, req in lc["required_docs"].items():
        if kind not in have:
            out.append(Finding("required_document", DISCREPANCY, name(kind), "UCP 600 Art. 14(a), 46A",
                               f"The credit requires: {req['text']}. No such document was presented.",
                               f"Obtain and present the {name(kind).lower()}."))
    unsigned, signed = signatures(lc, docs)
    return out + unsigned or [Finding("required_document", OK, "All", "UCP 600 Art. 14(a)",
                                        f"Every document listed in 46A was presented{signed}.")]


def originals(lc, docs):
    have = by_kind(docs)
    out = []
    for kind, req in lc["required_docs"].items():
        if req["originals"] is None:
            continue
        for d in have.get(kind, ()):
            got = d.get("originals")
            if got is None:
                out.append(Finding("originals", NOT_CHECKED, name(kind), "UCP 600 Art. 17", "Number of originals not stated on the document."))
            elif got < req["originals"]:
                out.append(Finding("originals", DISCREPANCY, name(kind), "UCP 600 Art. 17; ISBP 821 section A (originals and copies)",
                                   f"{int(got)} original(s) presented; 46A requires {req['originals']}.",
                                   f"Present {req['originals']} originals, each marked or signed as original."))
    return out or [Finding("originals", OK, "All", "UCP 600 Art. 17", "Originals match what 46A asks for.")]


def expiry(lc, docs):
    ps = presentation_dates(docs)
    if not ps:
        return [Finding("expiry", NOT_CHECKED, "Cover letter", "UCP 600 Art. 6(e)", "No presentation date (add a cover letter).")]
    out = [Finding("expiry", DISCREPANCY, "Cover letter", "UCP 600 Art. 6(d)(i), 6(e)",
                   f"Presentation on {p} is after the credit expired on {lc['expiry_date']}.",
                   "The credit is dead: ask the applicant to amend (extend) it, or collect outside the LC.")
           for p in ps if p > lc["expiry_date"]]
    return out or [Finding("expiry", OK, "Cover letter", "UCP 600 Art. 6(e)", f"Presented {ps[0]}, credit expires {lc['expiry_date']}.")]


def presentation_period(lc, docs):
    ss, ps = shipment_dates(docs), presentation_dates(docs)
    if not (ss and ps):
        return [Finding("presentation_period", NOT_CHECKED, "Bill of lading", "UCP 600 Art. 14(c)", "Shipment or presentation date missing.")]
    out = []
    for s in ss:
        last = lc["expiry_date"] if (lc["expiry_date"] - s).days <= lc["presentation_days"] else s + timedelta(days=lc["presentation_days"])
        for p in ps:
            if p > last:
                out.append(Finding("presentation_period", DISCREPANCY, "Cover letter", "UCP 600 Art. 14(c); 48",
                                   f"Shipped {s}, presented {p}: {(p - s).days} days after shipment. "
                                   f"The credit allows {lc['presentation_days']} days, so the last day was {last}.",
                                   "Stale documents cannot be fixed by editing: ask the applicant to waive or amend field 48 before presenting."))
    return out or [Finding("presentation_period", OK, "Cover letter", "UCP 600 Art. 14(c)",
                           f"Presented {(ps[0] - ss[0]).days} days after shipment (limit {lc['presentation_days']}).")]


def latest_shipment(lc, docs):
    ss = shipment_dates(docs)
    if not (ss and lc["latest_shipment"]):
        return [Finding("latest_shipment", NOT_CHECKED, "Bill of lading", "UCP 600 Art. 20(a)(ii); 44C", "No on-board date or no 44C.")]
    out = [Finding("latest_shipment", DISCREPANCY, "Bill of lading", "UCP 600 Art. 20(a)(ii); 44C",
                   f"Shipped on board {s}, after the latest shipment date {lc['latest_shipment']}.",
                   "Late shipment cannot be corrected on paper: ask the applicant for an amendment of 44C.")
           for s in ss if s > lc["latest_shipment"]]
    return out or [Finding("latest_shipment", OK, "Bill of lading", "UCP 600 Art. 20(a)(ii)", f"Shipped {ss[0]}, latest allowed {lc['latest_shipment']}.")]


def ports(lc, docs):
    out = []
    for d in docs:
        for field, lc_field, ref in (("port_of_loading", "port_of_loading", "44E"), ("port_of_discharge", "port_of_discharge", "44F")):
            val = d.get(field)
            if not val or not lc[lc_field]:
                continue
            if port_matches(lc[lc_field], val):
                continue
            label = field.replace("_", " ")
            shows = f"{label.capitalize()} shows \"{val}\"; the credit says \"{lc[lc_field]}\"."
            if port_misspelled(lc[lc_field], val):
                out.append(Finding("ports", REVIEW, name(d["kind"]), f"UCP 600 Art. 20(a)(iii); {ref}; ISBP 821 A23",
                                   f"{shows} The names differ by one letter and the document's name is not in this tool's port list, "
                                   "so it looks like a typing error.",
                                   "Check the original: if it names another port, it is a discrepancy. The bank's examiner decides "
                                   "whether a typing error matters. If there is time, ask the issuer to correct it."))
            else:
                out.append(Finding("ports", DISCREPANCY, name(d["kind"]), f"UCP 600 Art. 20(a)(iii); {ref}",
                                   shows, f"Have the issuer correct the {label} to {lc[lc_field]}."))
    return out or [Finding("ports", OK, "All", "UCP 600 Art. 20(a)(iii)", "Ports of loading and discharge match 44E/44F.")]


def transhipment(lc, docs):
    bls = by_kind(docs).get("bill_of_lading", ())
    if not bls:
        return []
    out, any_tranship = [], False
    for bl in bls:
        t = norm(bl.get("transhipment_port"))
        if not t or t in ("NONE", "N/A", "NIL"):
            continue
        any_tranship = True
        if "NOT ALLOWED" in lc["transhipment"] or "PROHIBITED" in lc["transhipment"]:
            if bl.get("containers"):
                out.append(Finding("transhipment", REVIEW, "Bill of lading", "UCP 600 Art. 20(c)(ii)",
                                   f"Transhipment at {bl['transhipment_port']} although 43T says NOT ALLOWED. Goods are in containers on one B/L, "
                                   "so Art. 20(c)(ii) makes this acceptable unless 47A excludes Art. 20(c).",
                                   "Check 47A for an express exclusion of Art. 20(c); if none, no action."))
            else:
                out.append(Finding("transhipment", DISCREPANCY, "Bill of lading", "UCP 600 Art. 20(c); 43T",
                                   f"Transhipment at {bl['transhipment_port']} but 43T says NOT ALLOWED.", "Obtain a direct B/L or an LC amendment."))
    if out:
        return out
    return [Finding("transhipment", OK, "Bill of lading", "UCP 600 Art. 20(c)",
                    "Transhipment allowed by the credit." if any_tranship else "No transhipment shown.")]


def invoice_basics(lc, docs):
    invs = by_kind(docs).get("commercial_invoice", ())
    if not invs:
        return []
    out = []
    for inv in invs:
        if inv.get("currency") and currency_code(inv["currency"], lc["currency"]) != lc["currency"]:
            out.append(Finding("invoice_currency", DISCREPANCY, "Commercial invoice", "UCP 600 Art. 18(a)(iii)",
                               f"Invoice in {inv['currency']}; credit in {lc['currency']}.", f"Re-issue the invoice in {lc['currency']}."))
        if inv.get("made_out_to") and norm(lc["applicant"]) not in norm(inv["made_out_to"]):
            out.append(Finding("invoice_party", DISCREPANCY, "Commercial invoice", "UCP 600 Art. 18(a)(ii)",
                               f"Invoice made out to \"{inv['made_out_to']}\"; the applicant is \"{lc['applicant']}\".",
                               "Re-issue the invoice in the name of the applicant."))
        if inv.get("issuer") and norm(lc["beneficiary"]) not in norm(inv["issuer"]):
            out.append(Finding("invoice_party", DISCREPANCY, "Commercial invoice", "UCP 600 Art. 18(a)(i)",
                               f"Invoice issued by \"{inv['issuer']}\"; the beneficiary is \"{lc['beneficiary']}\".",
                               "The invoice must be issued by the beneficiary."))
    return out or [Finding("invoice_parties", OK, "Commercial invoice", "UCP 600 Art. 18(a)", "Issuer, addressee and currency match the credit.")]


def amount(lc, docs):
    invs = by_kind(docs).get("commercial_invoice", ())
    if not invs:
        return [Finding("amount", NOT_CHECKED, "Commercial invoice", "UCP 600 Art. 18(b)", "No amount claimed found on the invoice.")]
    cap = lc["amount"] * (1 + lc["tolerance"][0])
    out, checked = [], []
    for inv in invs:
        val = inv.get("amount")
        if val is None:
            out.append(Finding("amount", NOT_CHECKED, "Commercial invoice", "UCP 600 Art. 18(b)", "No amount claimed found on the invoice."))
        elif val <= 0:
            out.append(Finding("amount", DISCREPANCY, "Commercial invoice", "UCP 600 Art. 18(b)",
                               f"Amount claimed {money(val, lc['currency'])} is not a positive drawing amount.",
                               "Re-issue the invoice with a positive amount payable within the credit limit."))
        elif val > cap + 0.005:
            out.append(Finding("amount", DISCREPANCY, "Commercial invoice", "UCP 600 Art. 18(b), 30(a); 32B/39A",
                               f"Amount claimed {money(val, lc['currency'])} exceeds the credit amount plus tolerance ({money(cap, lc['currency'])}).",
                               "Reduce the drawing to the credit amount; claim the balance outside the LC."))
        else:
            checked.append(val)
    if len(checked) > 1 and sum(checked) > cap + 0.005:
        out.append(Finding("amount", DISCREPANCY, "Commercial invoice", "UCP 600 Art. 18(b), 30(a); 32B/39A",
                           f"Total amount claimed {money(sum(checked), lc['currency'])} across {len(checked)} invoices exceeds the credit amount plus tolerance ({money(cap, lc['currency'])}).",
                           "Reduce the combined drawings to the credit amount; claim the balance outside the LC."))
    return out or [Finding("amount", OK, "Commercial invoice", "UCP 600 Art. 18(b)",
                           f"Claimed {money(sum(checked), lc['currency'])} within {money(cap, lc['currency'])} (32B + 39A).")]


def quantity(lc, docs):
    if lc["quantity"] is None:
        return []
    unit_field = "quantity_dmt" if lc["quantity_unit"] == "DMT" else "quantity_wmt"
    lo, hi = lc["quantity"] * (1 - lc["quantity_tol"]), lc["quantity"] * (1 + lc["quantity_tol"])
    out = []
    for d in docs:
        q = d.get(unit_field)
        if q is not None and not (lo - 1e-9 <= q <= hi + 1e-9):
            out.append(Finding("quantity", DISCREPANCY, name(d["kind"]), "UCP 600 Art. 30(a)-(b); 45A",
                               f"{q:,.3f} {lc['quantity_unit']} is outside {lo:,.3f}-{hi:,.3f} ({lc['quantity']:,.0f} +/-{lc['quantity_tol']:.0%}).",
                               "Quantity outside tolerance: needs an amendment or a waiver."))
    return out or [Finding("quantity", OK, "All", "UCP 600 Art. 30", f"Quantities within {lc['quantity']:,.0f} {lc['quantity_unit']} +/-{lc['quantity_tol']:.0%}.")]


def invoice_description(lc, docs):
    invs = by_kind(docs).get("commercial_invoice", ())
    if not invs:
        return [Finding("invoice_description", NOT_CHECKED, "Commercial invoice", "UCP 600 Art. 18(c)", "No goods description found on the invoice.")]
    out = []
    for inv in invs:
        if not inv.get("description"):
            out.append(Finding("invoice_description", NOT_CHECKED, "Commercial invoice", "UCP 600 Art. 18(c)", "No goods description found on the invoice."))
        elif norm(lc["goods_core"]) not in norm(inv["description"]):
            out.append(Finding("invoice_description", DISCREPANCY, "Commercial invoice", "UCP 600 Art. 18(c); ISBP 821 section C",
                               f"Invoice describes the goods as \"{inv['description']}\"; 45A says \"{lc['goods_core']}\".",
                               f"Re-issue the invoice using the 45A wording: \"{lc['goods_core']}\"."))
    return out or [Finding("invoice_description", OK, "Commercial invoice", "UCP 600 Art. 18(c)", "Invoice description corresponds to 45A.")]


def data_consistency(lc, docs):
    """Art. 14(d): data in different documents must not conflict."""
    out = []
    for field, label, tol in (("quantity_wmt", "net wet weight", 0.0005), ("quantity_dmt", "net dry weight", 0.0005),
                              ("gross_weight_kg", "gross weight", 0.5), ("packages", "number of packages", 0.5)):
        items = [(d, d[field]) for d in docs if d.get(field) is not None]
        if len(items) > 1 and max(v for _, v in items) - min(v for _, v in items) > tol:
            doc_names = ", ".join(dict.fromkeys(name(d["kind"]) for d, _ in items))
            out.append(Finding("consistency", DISCREPANCY, doc_names, "UCP 600 Art. 14(d); ISBP 821 section A",
                               f"The {label} differs between documents: " + "; ".join(f"{doc_label(d, docs)} {v:,.3f}" for d, v in items) + ".",
                               f"Align the {label} on every document with the certificate of weight."))
    for field, label in (("containers", "Container numbers"), ("seals", "Seal numbers")):
        items = [(d, tuple(d[field])) for d in docs if d.get(field)]
        if len(set(v for _, v in items)) > 1:
            bls = {v for d, v in items if d.get("kind") == "bill_of_lading"}
            base = next(iter(bls)) if len(bls) == 1 else None
            odd = [d for d, v in items if base and v != base] or [d for d, _ in items]
            doc_names = ", ".join(dict.fromkeys(name(d["kind"]) for d in odd))
            out.append(Finding("consistency", DISCREPANCY, doc_names, "UCP 600 Art. 14(d); ISBP 821 section A",
                               f"{label} differ between documents: " + "; ".join(f"{doc_label(d, docs)} {', '.join(v)}" for d, v in items) + ".",
                               f"Use the {label.lower()} from the bill of lading on every document."))
    marks = [(d, d["marks"]) for d in docs if d.get("marks")]
    if len(marks) > 1:
        ref = max((v for _, v in marks), key=len)
        odd = [d for d, v in marks if v not in ref]
        if odd:
            doc_names = ", ".join(dict.fromkeys(name(d["kind"]) for d in odd))
            out.append(Finding("consistency", DISCREPANCY, doc_names, "UCP 600 Art. 14(d); ISBP 821 section A",
                               "Shipping marks conflict: " + "; ".join(f"{doc_label(d, docs)} \"{v}\"" for d, v in marks) + ".",
                               "Marks may be shortened on some documents but must not conflict: copy them from the bill of lading."))
    return out or [Finding("consistency", OK, "All", "UCP 600 Art. 14(d)",
                           "Weights, packages, containers, seals and marks agree across documents.")]


def credit_number(lc, docs):
    """47A 'all documents must show this credit number'."""
    if not any(re.search(r"(SHOW|QUOTE|INDICATE|BEAR|MENTION)\w*\s+(THIS|THE)\s+(CREDIT|L/C|LC)\s+(NUMBER|NO)", norm(c)) for c in lc["conditions"]):
        return []
    want = norm(lc["lc_number"])
    missing = [name(d["kind"]) for d in docs if want not in norm(d.get("lc_number")) and want not in norm(d.get("raw"))]
    if missing:
        return [Finding("credit_number", DISCREPANCY, ", ".join(missing), "47A; UCP 600 Art. 14(a)",
                        f"47A requires every document to show credit number {lc['lc_number']}; not found on: {', '.join(missing)}.",
                        f"Add \"L/C No: {lc['lc_number']}\" to each of these documents.")]
    return [Finding("credit_number", OK, "All", "47A", f"Every document shows credit number {lc['lc_number']}.")]


def invoice_references(lc, docs):
    """46A invoice clause 'showing contract number and B/L date'."""
    invs = by_kind(docs).get("commercial_invoice", ())
    req = norm(lc["required_docs"].get("commercial_invoice", {}).get("text"))
    if not invs or "SHOWING" not in req:
        return []
    out = []
    m = re.search(r"CONTRACT NO\.?\s*([A-Z0-9/-]+)", lc["goods"].upper())
    ss = shipment_dates(docs)
    for inv in invs:
        if scanned(inv):
            out.append(Finding("invoice_references", NOT_CHECKED, "Commercial invoice", "46A",
                               "Scanned invoice: whether it shows the references 46A asks for was not checked. Confirm by eye."))
            continue
        raw = norm(inv.get("raw"))
        if "CONTRACT NUMBER" in req and m and norm(m.group(1)) not in raw:
            out.append(Finding("invoice_references", DISCREPANCY, "Commercial invoice", "46A; UCP 600 Art. 14(a)",
                               f"46A asks the invoice to show the contract number; {m.group(1)} (45A) is not on it.",
                               f"Re-issue the invoice showing contract no. {m.group(1)}."))
        if "B/L DATE" in req and ss and not any(str(s) in (inv.get("raw") or "") or s.strftime("%d %b %Y").upper() in raw for s in ss):
            out.append(Finding("invoice_references", DISCREPANCY, "Commercial invoice", "46A; UCP 600 Art. 14(a)",
                               f"46A asks the invoice to show the B/L date; {ss[0]} is not on it.", f"Re-issue the invoice showing B/L date {ss[0]}."))
    return out or [Finding("invoice_references", OK, "Commercial invoice", "46A", "Invoice shows the references 46A asks for.")]


def notify_party(lc, docs):
    bls = by_kind(docs).get("bill_of_lading", ())
    req = norm(lc["required_docs"].get("bill_of_lading", {}).get("text"))
    if not bls or "NOTIFY" not in req:
        return []
    who = req.split("NOTIFY", 1)[1].strip()
    want = norm(lc["applicant"])[:15] if who.startswith("APPLICANT") else who[:15]
    out = []
    for bl in bls:
        got = norm(bl.get("notify"))
        if not got:
            out.append(Finding("notify_party", NOT_CHECKED, "Bill of lading", "46A", "No notify party found on the bill of lading."))
        elif want not in got:
            out.append(Finding("notify_party", DISCREPANCY, "Bill of lading", "46A; ISBP 821 section E",
                               f"Notify party is \"{bl.get('notify')}\"; 46A says notify {'the applicant, ' + lc['applicant'] if who.startswith('APPLICANT') else who.title()}.",
                               "Ask the carrier to correct the notify party."))
    return out or [Finding("notify_party", OK, "Bill of lading", "46A", "Notify party as 46A requires.")]


def on_board_and_charter(lc, docs):
    """Art. 20(a)(ii): shipped on board (pre-printed or notation); Art. 20(a)(vi): not subject to a charter party."""
    bls = by_kind(docs).get("bill_of_lading", ())
    if not bls:
        return []
    allows_cp = "CHARTER PARTY" in norm(lc["required_docs"].get("bill_of_lading", {}).get("text")) and "NOT ACCEPTABLE" not in norm(
        lc["required_docs"].get("bill_of_lading", {}).get("text"))
    out = []
    for bl in bls:
        if scanned(bl):
            out.append(Finding("on_board", NOT_CHECKED, "Bill of lading", "UCP 600 Art. 20(a)(ii), (vi)",
                               "Scanned B/L: on-board notation and charter party wording were not checked. Confirm by eye."))
            continue
        raw = norm(bl.get("raw"))
        if "RECEIVED FOR SHIPMENT" in raw and not bl.get("on_board_date"):
            out.append(Finding("on_board", DISCREPANCY, "Bill of lading", "UCP 600 Art. 20(a)(ii)",
                               "Received-for-shipment B/L with no dated on-board notation.",
                               "Have the carrier add a dated on-board notation naming the vessel."))
        if "CHARTER PART" in raw and not allows_cp:
            out.append(Finding("charter_party", DISCREPANCY, "Bill of lading", "UCP 600 Art. 20(a)(vi), 22",
                               "B/L says it is subject to a charter party; the credit asks for an ocean B/L (Art. 20).",
                               "Obtain a liner B/L, or ask the applicant to amend 46A to accept a charter party B/L (Art. 22)."))
    cp = "charter party B/L allowed by 46A" if allows_cp else "not subject to a charter party"
    return out or [Finding("on_board", OK, "Bill of lading", "UCP 600 Art. 20(a)(ii), (vi)", f"Shipped on board, {cp}.")]


def concentrate_math(lc, docs):
    """Dry/wet weights and the provisional invoice: DMT = WMT x (1 - moisture); payable = 46A % x price x DMT."""
    out = []
    for d in docs:
        w, m, dry = d.get("quantity_wmt"), d.get("moisture"), d.get("quantity_dmt")
        if None not in (w, m, dry) and abs(w * (1 - m / 100) - dry) > 0.0015 + 1e-9:
            out.append(Finding("dry_weight", REVIEW, name(d["kind"]), "UCP 600 Art. 14(d)",
                               f"{w:,.3f} WMT at {m:.2f}% moisture is {w * (1 - m / 100):,.3f} DMT; the document shows {dry:,.3f} DMT.",
                               "Check the dry weight against the certificate of weight before presenting."))
    invs = by_kind(docs).get("commercial_invoice", ())
    req = norm(lc["required_docs"].get("commercial_invoice", {}).get("text"))
    pct = re.search(r"FOR (\d+) PCT OF THE (PROVISIONAL|GROSS|INVOICE) VALUE", req)
    for inv in invs:
        if pct and inv.get("gross_value") and inv.get("amount"):
            want = inv["gross_value"] * int(pct.group(1)) / 100
            if abs(inv["amount"] - want) > 0.01:
                out.append(Finding("provisional_invoice", DISCREPANCY, "Commercial invoice", "46A; UCP 600 Art. 18(b)",
                                   f"Amount payable {money(inv['amount'], lc['currency'])}; 46A asks for {pct.group(1)}% of the provisional value "
                                   f"{money(inv['gross_value'], lc['currency'])} = {money(want, lc['currency'])}.",
                                   f"Re-issue the invoice claiming {money(want, lc['currency'])}."))
        if inv.get("price") and inv.get("quantity_dmt") and inv.get("gross_value"):
            calc = inv["price"] * inv["quantity_dmt"]
            if abs(calc - inv["gross_value"]) > 0.01 * max(1, inv["quantity_dmt"]):
                out.append(Finding("provisional_invoice", REVIEW, "Commercial invoice", "UCP 600 Art. 18; ISBP 821 section C",
                                   f"{inv['price']:,.2f} × {inv['quantity_dmt']:,.3f} DMT = {money(calc, lc['currency'])}; "
                                   f"the invoice shows a provisional value of {money(inv['gross_value'], lc['currency'])}.",
                                   "Recalculate the provisional value before presenting."))
    return out or ([Finding("provisional_invoice", OK, "Commercial invoice", "46A", "Dry weights and provisional amount add up.")]
                   if invs and pct else [])


def bill_of_lading(lc, docs):
    bls = by_kind(docs).get("bill_of_lading", ())
    if not bls:
        return []
    out, unchecked = [], []
    req = lc["required_docs"].get("bill_of_lading", {}).get("text", "").upper()
    any_unscanned = False
    for bl in bls:
        if "TO THE ORDER OF" in req or "TO ORDER" in req:
            if "ORDER" not in norm(bl.get("consignee")):
                out.append(Finding("bl_consignee", DISCREPANCY, "Bill of lading", "46A; ISBP 821 section E",
                                   f"Consignee is \"{bl.get('consignee')}\"; 46A asks for a B/L made out to order.",
                                   "Ask the carrier to re-issue the B/L consigned as 46A states."))
        if "FREIGHT PREPAID" in req and "PREPAID" not in norm(bl.get("freight")):
            out.append(Finding("bl_freight", DISCREPANCY, "Bill of lading", "46A; ISBP 821 section E",
                               f"Freight shows \"{bl.get('freight')}\"; 46A requires FREIGHT PREPAID (CIF).", "Have the B/L marked FREIGHT PREPAID."))
        if scanned(bl):
            unchecked.append(Finding("bl_clean", NOT_CHECKED, "Bill of lading", "UCP 600 Art. 27",
                                     "Scanned B/L: clauses on the goods' condition were not searched for. Confirm by eye."))
        else:
            any_unscanned = True
            dirty = re.search(r"\b(DAMAGED|TORN|WET DAMAGE|STAINED|LEAKING|BROKEN|INSUFFICIENT PACKING)\b", norm(bl["raw"]))
            if dirty:
                out.append(Finding("bl_clean", DISCREPANCY, "Bill of lading", "UCP 600 Art. 27",
                                   f"B/L carries a clause about the goods' condition (\"{dirty.group(0)}\"): not a clean transport document.",
                                   "Obtain a clean B/L; resolve the cargo condition with the carrier first."))
    checked = (["clean"] if any_unscanned else []) + (["consigned to order"] if "ORDER" in req else []) + (["freight prepaid"] if "FREIGHT PREPAID" in req else [])
    if out or not checked:
        return out + unchecked
    return [Finding("bill_of_lading", OK, "Bill of lading", "UCP 600 Art. 20, 27", ", ".join(checked).capitalize() + ".")] + unchecked


COVER_NOTES_EXCLUDED = re.compile(r"\b(?:NO|NOT|EXCEPT|EXCLUDING|OTHER THAN)\b[^.;]{0,30}\bCOVER[- ]?NOTES?\b"
                                  r"|\bCOVER[- ]?NOTES?\b[^.;]{0,40}\b(?:NOT|UNACCEPTABLE|PROHIBITED|EXCLUDED)\b")


def insurance_type(lc, d, docs):
    """Art. 28(a), (c), (d): a policy, a certificate or a declaration under an open cover, never a cover note."""
    make = lambda severity, reference, found, fix="": [Finding("insurance_document_type", severity, "Insurance certificate", reference, found, fix)]
    if scanned(d):
        return make(NOT_CHECKED, "UCP 600 Art. 28(a), (c)", "Scanned insurance document: whether it is a cover note was not checked. Confirm by eye.")
    types, title = read_insurance_type(d.get("raw") or "")
    here = f"\"{d['name']}\"" if doc_label(d, docs) != name("insurance") else "The insurance document"
    titled = f"{here} is titled \"{quote(title)}\"" if title else f"{here} has no title that says what it is"
    asks = lc["required_docs"].get("insurance", {}).get("text", "").upper()
    if types == {"cover note"}:
        credit = [text for text in [asks, *(c.upper() for c in lc["conditions"])] if re.search(r"\bCOVER[- ]?NOTE", text)]
        if credit and not any(COVER_NOTES_EXCLUDED.search(text) for text in credit):
            return make(REVIEW, "UCP 600 Art. 28(c); 46A", f"{titled}. Art. 28(c) does not accept cover notes, but this credit mentions them.",
                        "Read the credit's wording on cover notes. If it does not clearly accept one, ask the insurer for a policy or a certificate.")
        return make(DISCREPANCY, "UCP 600 Art. 28(c); 46A", f"{titled}. Art. 28(c) does not accept cover notes.",
                    "Ask the insurer to issue a policy, a certificate or a declaration under an open cover.")
    if not types or types & {"cover note", "binder"}:
        return make(REVIEW, "UCP 600 Art. 28(a), (c); 46A", f"{titled}, so this check cannot tell whether it is a type Art. 28 accepts.",
                    "Check the original: Art. 28(a) names a policy, a certificate or a declaration under an open cover. Art. 28(c) excludes cover notes.")
    if "policy" not in types and re.search(r"\bPOLIC(?:Y|IES)\b", asks) and not re.search(r"\bCERTIFICATE|\bDECLARATION", asks):
        return make(REVIEW, "UCP 600 Art. 28(d); 46A", f"{titled}, and 46A asks for a policy. Art. 28(d) accepts a policy in place of a certificate "
                    "or a declaration. It does not say the reverse.", "Ask the insurer for the policy, or ask the applicant to accept this document.")
    return []


def insurance(lc, docs):
    certs = by_kind(docs).get("insurance", ())
    if not certs:
        return []
    out = []
    invs = by_kind(docs).get("commercial_invoice", ())
    gross_sum = sum(i["gross_value"] for i in invs if (i.get("gross_value") or 0) > 0)
    amt_sum = sum(i["amount"] for i in invs if (i.get("amount") or 0) > 0)
    # 28(f)(ii): 110% of the CIF value; only if it cannot be determined, the greater of amount drawn and gross invoice value.
    if gross_sum and lc.get("incoterm") in ("CIF", "CIP"):
        base, base_label = gross_sum, "gross CIF value on the invoice"
    else:
        base, base_label = max(gross_sum, amt_sum), "greater of amount drawn and gross invoice value"
        if amt_sum and amt_sum < gross_sum:
            base_label = "gross invoice value"
    pct = 1.10
    m = re.search(r"(\d{3})\s*(?:PCT|%)", lc["required_docs"].get("insurance", {}).get("text", "").upper())
    if m:
        pct = int(m.group(1)) / 100
    ss = shipment_dates(docs)
    req = lc["required_docs"].get("insurance", {}).get("text", "").upper()
    for ins in certs:
        ccy = currency_code(ins.get("insured_currency") or ins.get("currency") or lc["currency"], lc["currency"])
        if ccy != lc["currency"]:
            out.append(Finding("insurance_currency", DISCREPANCY, "Insurance certificate", "UCP 600 Art. 28(f)(i)",
                               f"Insured in {ccy}; credit in {lc['currency']}.", f"Re-issue the cover in {lc['currency']}."))
        if ins.get("insured_amount") is None or not base:
            out.append(Finding("insurance_amount", NOT_CHECKED, "Insurance certificate", "UCP 600 Art. 28(f)(ii)", "Insured amount or invoice value missing."))
        elif ins["insured_amount"] + 0.005 < base * pct:
            out.append(Finding("insurance_amount", DISCREPANCY, "Insurance certificate", "UCP 600 Art. 28(f)(ii); 46A",
                               f"Insured for {money(ins['insured_amount'], lc['currency'])}; minimum is {pct:.0%} of the {base_label} "
                               f"({money(base, lc['currency'])}) = {money(base * pct, lc['currency'])}.",
                               f"Ask the insurer for an endorsement raising cover to at least {money(base * pct, lc['currency'])}."))
        if ins.get("date") and ss and ins["date"] > min(ss):
            out.append(Finding("insurance_date", DISCREPANCY, "Insurance certificate", "UCP 600 Art. 28(e)",
                               f"Cover dated {ins['date']}, after shipment on {min(ss)}.", "Obtain cover effective from no later than the shipment date."))
        if "ENDORSED IN BLANK" in req or "BLANK ENDORSED" in req:
            if "BLANK" not in norm(ins.get("endorsement")):
                out.append(Finding("insurance_endorsement", DISCREPANCY, "Insurance certificate", "46A; ISBP 821 section K",
                                   f"Endorsement: \"{ins.get('endorsement') or 'none'}\"; 46A asks for the certificate endorsed in blank.",
                                   "Have the assured endorse the certificate in blank on the reverse."))
        if "CLAUSES (A)" in req and "(A)" not in (ins.get("cover") or "").upper():
            out.append(Finding("insurance_cover", DISCREPANCY, "Insurance certificate", "UCP 600 Art. 28(g)-(h); 46A",
                               f"Cover \"{ins.get('cover')}\"; 46A requires Institute Cargo Clauses (A).", "Extend cover to ICC (A)."))
    types = [f for ins in certs for f in insurance_type(lc, ins, docs)]
    unchecked = [f for f in types if f.severity == NOT_CHECKED]
    out += [f for f in types if f.severity != NOT_CHECKED]
    passed = "Currency" if unchecked else "Document type, currency"
    return (out or [Finding("insurance", OK, "Insurance certificate", "UCP 600 Art. 28", f"{passed}, amount, date and endorsement pass.")]) + unchecked


def impossible_dates(lc, docs):
    """A date that no calendar has (31 Feb, month 13, year 0) is not a date the bank can accept."""
    out = [Finding("impossible_date", DISCREPANCY, name(d.get("kind")), "UCP 600 Art. 14(d); ISBP 821 section A (dates)",
                   f"{field.replace('_', ' ').capitalize()} \"{raw}\" is not a real date.", "Re-issue the document with a valid date.")
           for d in docs for field, raw in (d.get("bad_dates") or {}).items()]
    return out or [Finding("impossible_date", OK, "All", "UCP 600 Art. 14(d)", "Every date on the documents is a real calendar date.")]


RULES = [impossible_dates, required_documents, originals, expiry, presentation_period, latest_shipment, ports, transhipment,
         invoice_basics, amount, quantity, invoice_description, data_consistency, bill_of_lading, insurance,
         credit_number, invoice_references, notify_party, on_board_and_charter, concentrate_math]


def run_rules(lc, docs):
    return [f for rule in RULES for f in rule(lc, docs)]
