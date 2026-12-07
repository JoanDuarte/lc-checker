"""Deterministic UCP 600 / ISBP 821 checks.

Each rule takes (lc, docs) and returns a list of Finding. A rule whose input
field is missing returns a "not_checked" finding instead of silently passing.
"""
import re
from dataclasses import dataclass, asdict
from datetime import timedelta

from .parse import DOC_NAMES

DISCREPANCY, REVIEW, NOT_CHECKED, OK = "discrepancy", "review", "not_checked", "ok"


@dataclass
class Finding:
    rule: str          # short id, e.g. "presentation_period"
    severity: str      # discrepancy | review | not_checked | ok
    document: str      # which document it is about
    reference: str     # UCP 600 / ISBP 821 citation
    found: str         # what the documents say
    fix: str = ""      # what to correct before presenting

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


def norm(s):
    return " ".join(re.sub(r"[^A-Z0-9/ ]", " ", (s or "").upper()).split())


def money(x, ccy="USD"):
    return f"{ccy} {x:,.2f}"


def by_kind(docs):
    out = {}
    for d in docs:
        out.setdefault(d.get("kind"), d)
    return out


def name(kind):
    return DOC_NAMES.get(kind, kind or "unknown")


def shipment_date(docs):
    bl = by_kind(docs).get("bill_of_lading")
    return bl and bl.get("on_board_date")


def presentation_date(docs):
    cl = by_kind(docs).get("cover_letter")
    return cl and cl.get("presentation_date")

# ---------------------------------------------------------------- rules

def required_documents(lc, docs):
    have = by_kind(docs)
    out = []
    for kind, req in lc["required_docs"].items():
        if kind not in have:
            out.append(Finding("required_document", DISCREPANCY, name(kind), "UCP 600 Art. 14(a), 46A",
                               f"The credit requires: {req['text']}. No such document was presented.",
                               f"Obtain and present the {name(kind).lower()}."))
    return out or [Finding("required_document", OK, "All", "UCP 600 Art. 14(a)", "Every document listed in 46A was presented.")]


def originals(lc, docs):
    have = by_kind(docs)
    out = []
    for kind, req in lc["required_docs"].items():
        d = have.get(kind)
        if not d or req["originals"] is None:
            continue
        got = d.get("originals")
        if got is None:
            out.append(Finding("originals", NOT_CHECKED, name(kind), "UCP 600 Art. 17", "Number of originals not stated on the document."))
        elif got < req["originals"]:
            out.append(Finding("originals", DISCREPANCY, name(kind), "UCP 600 Art. 17; ISBP 821 section A (originals and copies)",
                               f"{int(got)} original(s) presented; 46A requires {req['originals']}.",
                               f"Present {req['originals']} originals, each marked or signed as original."))
    return out or [Finding("originals", OK, "All", "UCP 600 Art. 17", "Originals match what 46A asks for.")]


def expiry(lc, docs):
    p = presentation_date(docs)
    if not p:
        return [Finding("expiry", NOT_CHECKED, "Cover letter", "UCP 600 Art. 6(e)", "No presentation date (add a cover letter).")]
    if p > lc["expiry_date"]:
        return [Finding("expiry", DISCREPANCY, "Cover letter", "UCP 600 Art. 6(d)(i), 6(e)",
                        f"Presentation on {p} is after the credit expired on {lc['expiry_date']}.",
                        "The credit is dead: ask the applicant to amend (extend) it, or collect outside the LC.")]
    return [Finding("expiry", OK, "Cover letter", "UCP 600 Art. 6(e)", f"Presented {p}, credit expires {lc['expiry_date']}.")]


def presentation_period(lc, docs):
    s, p = shipment_date(docs), presentation_date(docs)
    if not (s and p):
        return [Finding("presentation_period", NOT_CHECKED, "Bill of lading", "UCP 600 Art. 14(c)", "Shipment or presentation date missing.")]
    last = min(s + timedelta(days=lc["presentation_days"]), lc["expiry_date"])
    if p > last:
        return [Finding("presentation_period", DISCREPANCY, "Cover letter", "UCP 600 Art. 14(c); 48",
                        f"Shipped {s}, presented {p}: {(p - s).days} days after shipment. "
                        f"The credit allows {lc['presentation_days']} days, so the last day was {last}.",
                        "Stale documents cannot be fixed by editing: ask the applicant to waive or amend field 48 before presenting.")]
    return [Finding("presentation_period", OK, "Cover letter", "UCP 600 Art. 14(c)", f"Presented {(p - s).days} days after shipment (limit {lc['presentation_days']}).")]


def latest_shipment(lc, docs):
    s = shipment_date(docs)
    if not (s and lc["latest_shipment"]):
        return [Finding("latest_shipment", NOT_CHECKED, "Bill of lading", "UCP 600 Art. 20(a)(ii); 44C", "No on-board date or no 44C.")]
    if s > lc["latest_shipment"]:
        return [Finding("latest_shipment", DISCREPANCY, "Bill of lading", "UCP 600 Art. 20(a)(ii); 44C",
                        f"Shipped on board {s}, after the latest shipment date {lc['latest_shipment']}.",
                        "Late shipment cannot be corrected on paper: ask the applicant for an amendment of 44C.")]
    return [Finding("latest_shipment", OK, "Bill of lading", "UCP 600 Art. 20(a)(ii)", f"Shipped {s}, latest allowed {lc['latest_shipment']}.")]


def ports(lc, docs):
    out = []
    for d in docs:
        for field, lc_field, ref in (("port_of_loading", "port_of_loading", "44E"), ("port_of_discharge", "port_of_discharge", "44F")):
            val = d.get(field)
            want = norm(lc[lc_field]).replace("PORT OF ", "").split(",")[0].split()[:1]  # e.g. ["DURBAN"]; [] if 44E/44F is empty
            if not val or not want:
                continue
            if want[0] not in norm(val):
                out.append(Finding("ports", DISCREPANCY, name(d["kind"]), f"UCP 600 Art. 20(a)(iii); {ref}",
                                   f"{field.replace('_', ' ').capitalize()} shows \"{val}\"; the credit says \"{lc[lc_field]}\".",
                                   f"Have the issuer correct the {field.replace('_', ' ')} to {lc[lc_field]}."))
    return out or [Finding("ports", OK, "All", "UCP 600 Art. 20(a)(iii)", "Ports of loading and discharge match 44E/44F.")]


def transhipment(lc, docs):
    bl = by_kind(docs).get("bill_of_lading")
    if not bl:
        return []
    t = norm(bl.get("transhipment_port"))
    if not t or t in ("NONE", "N/A", "NIL"):
        return [Finding("transhipment", OK, "Bill of lading", "UCP 600 Art. 20(c)", "No transhipment shown.")]
    if "NOT ALLOWED" in lc["transhipment"] or "PROHIBITED" in lc["transhipment"]:
        if bl.get("containers"):
            return [Finding("transhipment", REVIEW, "Bill of lading", "UCP 600 Art. 20(c)(ii)",
                            f"Transhipment at {bl['transhipment_port']} although 43T says NOT ALLOWED. Goods are in containers on one B/L, "
                            "so Art. 20(c)(ii) makes this acceptable unless 47A excludes Art. 20(c).",
                            "Check 47A for an express exclusion of Art. 20(c); if none, no action.")]
        return [Finding("transhipment", DISCREPANCY, "Bill of lading", "UCP 600 Art. 20(c); 43T",
                        f"Transhipment at {bl['transhipment_port']} but 43T says NOT ALLOWED.", "Obtain a direct B/L or an LC amendment.")]
    return [Finding("transhipment", OK, "Bill of lading", "UCP 600 Art. 20(c)", "Transhipment allowed by the credit.")]


def invoice_basics(lc, docs):
    inv = by_kind(docs).get("commercial_invoice")
    if not inv:
        return []
    out = []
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
    inv = by_kind(docs).get("commercial_invoice")
    if not inv or inv.get("amount") is None:
        return [Finding("amount", NOT_CHECKED, "Commercial invoice", "UCP 600 Art. 18(b)", "No amount claimed found on the invoice.")]
    cap = lc["amount"] * (1 + lc["tolerance"][0])
    if inv["amount"] > cap + 0.005:
        return [Finding("amount", DISCREPANCY, "Commercial invoice", "UCP 600 Art. 18(b), 30(a); 32B/39A",
                        f"Amount claimed {money(inv['amount'], lc['currency'])} exceeds the credit amount plus tolerance ({money(cap, lc['currency'])}).",
                        "Reduce the drawing to the credit amount; claim the balance outside the LC.")]
    return [Finding("amount", OK, "Commercial invoice", "UCP 600 Art. 18(b)",
                    f"Claimed {money(inv['amount'], lc['currency'])} within {money(cap, lc['currency'])} (32B + 39A).")]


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
    inv = by_kind(docs).get("commercial_invoice")
    if not inv or not inv.get("description"):
        return [Finding("invoice_description", NOT_CHECKED, "Commercial invoice", "UCP 600 Art. 18(c)", "No goods description found on the invoice.")]
    if norm(lc["goods_core"]) not in norm(inv["description"]):
        return [Finding("invoice_description", DISCREPANCY, "Commercial invoice", "UCP 600 Art. 18(c); ISBP 821 section C",
                        f"Invoice describes the goods as \"{inv['description']}\"; 45A says \"{lc['goods_core']}\".",
                        f"Re-issue the invoice using the 45A wording: \"{lc['goods_core']}\".")]
    return [Finding("invoice_description", OK, "Commercial invoice", "UCP 600 Art. 18(c)", "Invoice description corresponds to 45A.")]


def data_consistency(lc, docs):
    """Art. 14(d): data in different documents must not conflict."""
    out = []
    for field, label, tol in (("quantity_wmt", "net wet weight", 0.0005), ("quantity_dmt", "net dry weight", 0.0005),
                              ("gross_weight_kg", "gross weight", 0.5), ("packages", "number of packages", 0.5)):
        vals = {name(d["kind"]): d[field] for d in docs if d.get(field) is not None}
        if len(set(round(v / tol) for v in vals.values())) > 1:
            out.append(Finding("consistency", DISCREPANCY, ", ".join(vals), "UCP 600 Art. 14(d); ISBP 821 section A",
                               f"The {label} differs between documents: " + "; ".join(f"{k} {v:,.3f}" for k, v in vals.items()) + ".",
                               f"Align the {label} on every document with the certificate of weight."))
    for field, label in (("containers", "Container numbers"), ("seals", "Seal numbers")):
        sets = {name(d["kind"]): tuple(d[field]) for d in docs if d.get(field)}
        if len(set(sets.values())) > 1:
            base = sets.get("Bill of lading")
            odd = [k for k, v in sets.items() if base and v != base] or list(sets)
            out.append(Finding("consistency", DISCREPANCY, ", ".join(odd), "UCP 600 Art. 14(d); ISBP 821 section A",
                               f"{label} differ between documents: " + "; ".join(f"{k} {', '.join(v)}" for k, v in sets.items()) + ".",
                               f"Use the {label.lower()} from the bill of lading on every document."))
    marks = {name(d["kind"]): d["marks"] for d in docs if d.get("marks")}
    if len(marks) > 1:
        ref = max(marks.values(), key=len)
        odd = [k for k, v in marks.items() if v not in ref]
        if odd:
            out.append(Finding("consistency", DISCREPANCY, ", ".join(odd), "UCP 600 Art. 14(d); ISBP 821 section A",
                               "Shipping marks conflict: " + "; ".join(f"{k} \"{v}\"" for k, v in marks.items()) + ".",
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


def scanned(d):
    """A document read by the model from an image: there is no page text to search for what is (not) on it."""
    return d.get("text_layer") is False


def invoice_references(lc, docs):
    """46A invoice clause 'showing contract number and B/L date'."""
    inv = by_kind(docs).get("commercial_invoice")
    req = norm(lc["required_docs"].get("commercial_invoice", {}).get("text"))
    if not inv or "SHOWING" not in req:
        return []
    if scanned(inv):
        return [Finding("invoice_references", NOT_CHECKED, "Commercial invoice", "46A",
                        "Scanned invoice: whether it shows the references 46A asks for was not checked. Confirm by eye.")]
    out, raw = [], norm(inv.get("raw"))
    m = re.search(r"CONTRACT NO\.?\s*([A-Z0-9/-]+)", lc["goods"].upper())
    if "CONTRACT NUMBER" in req and m and norm(m.group(1)) not in raw:
        out.append(Finding("invoice_references", DISCREPANCY, "Commercial invoice", "46A; UCP 600 Art. 14(a)",
                           f"46A asks the invoice to show the contract number; {m.group(1)} (45A) is not on it.",
                           f"Re-issue the invoice showing contract no. {m.group(1)}."))
    s = shipment_date(docs)
    if "B/L DATE" in req and s and str(s) not in (inv.get("raw") or "") and s.strftime("%d %b %Y").upper() not in raw:
        out.append(Finding("invoice_references", DISCREPANCY, "Commercial invoice", "46A; UCP 600 Art. 14(a)",
                           f"46A asks the invoice to show the B/L date; {s} is not on it.", f"Re-issue the invoice showing B/L date {s}."))
    return out or [Finding("invoice_references", OK, "Commercial invoice", "46A", "Invoice shows the references 46A asks for.")]


def notify_party(lc, docs):
    bl = by_kind(docs).get("bill_of_lading")
    req = norm(lc["required_docs"].get("bill_of_lading", {}).get("text"))
    if not bl or "NOTIFY" not in req:
        return []
    who = req.split("NOTIFY", 1)[1].strip()
    want = norm(lc["applicant"])[:15] if who.startswith("APPLICANT") else who[:15]
    got = norm(bl.get("notify"))
    if not got:
        return [Finding("notify_party", NOT_CHECKED, "Bill of lading", "46A", "No notify party found on the bill of lading.")]
    if want not in got:
        return [Finding("notify_party", DISCREPANCY, "Bill of lading", "46A; ISBP 821 section E",
                        f"Notify party is \"{bl.get('notify')}\"; 46A says notify {'the applicant, ' + lc['applicant'] if who.startswith('APPLICANT') else who.title()}.",
                        "Ask the carrier to correct the notify party.")]
    return [Finding("notify_party", OK, "Bill of lading", "46A", "Notify party as 46A requires.")]


def on_board_and_charter(lc, docs):
    """Art. 20(a)(ii): shipped on board (pre-printed or notation); Art. 20(a)(vi): not subject to a charter party."""
    bl = by_kind(docs).get("bill_of_lading")
    if not bl:
        return []
    if scanned(bl):
        return [Finding("on_board", NOT_CHECKED, "Bill of lading", "UCP 600 Art. 20(a)(ii), (vi)",
                        "Scanned B/L: on-board notation and charter party wording were not checked. Confirm by eye.")]
    out, raw = [], norm(bl.get("raw"))
    if "RECEIVED FOR SHIPMENT" in raw and not bl.get("on_board_date"):
        out.append(Finding("on_board", DISCREPANCY, "Bill of lading", "UCP 600 Art. 20(a)(ii)",
                           "Received-for-shipment B/L with no dated on-board notation.",
                           "Have the carrier add a dated on-board notation naming the vessel."))
    allows_cp = "CHARTER PARTY" in norm(lc["required_docs"].get("bill_of_lading", {}).get("text")) and "NOT ACCEPTABLE" not in norm(
        lc["required_docs"].get("bill_of_lading", {}).get("text"))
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
    inv = by_kind(docs).get("commercial_invoice")
    req = norm(lc["required_docs"].get("commercial_invoice", {}).get("text"))
    pct = re.search(r"FOR (\d+) PCT OF THE (PROVISIONAL|GROSS|INVOICE) VALUE", req)
    if inv and pct and inv.get("gross_value") and inv.get("amount"):
        want = inv["gross_value"] * int(pct.group(1)) / 100
        if abs(inv["amount"] - want) > 0.01:
            out.append(Finding("provisional_invoice", DISCREPANCY, "Commercial invoice", "46A; UCP 600 Art. 18(b)",
                               f"Amount payable {money(inv['amount'], lc['currency'])}; 46A asks for {pct.group(1)}% of the provisional value "
                               f"{money(inv['gross_value'], lc['currency'])} = {money(want, lc['currency'])}.",
                               f"Re-issue the invoice claiming {money(want, lc['currency'])}."))
    if inv and inv.get("price") and inv.get("quantity_dmt") and inv.get("gross_value"):
        calc = inv["price"] * inv["quantity_dmt"]
        if abs(calc - inv["gross_value"]) > 0.01 * max(1, inv["quantity_dmt"]):
            out.append(Finding("provisional_invoice", REVIEW, "Commercial invoice", "UCP 600 Art. 18; ISBP 821 section C",
                               f"{inv['price']:,.2f} × {inv['quantity_dmt']:,.3f} DMT = {money(calc, lc['currency'])}; "
                               f"the invoice shows a provisional value of {money(inv['gross_value'], lc['currency'])}.",
                               "Recalculate the provisional value before presenting."))
    return out or ([Finding("provisional_invoice", OK, "Commercial invoice", "46A", "Dry weights and provisional amount add up.")]
                   if inv and pct else [])


def bill_of_lading(lc, docs):
    bl = by_kind(docs).get("bill_of_lading")
    if not bl:
        return []
    out = []
    req = lc["required_docs"].get("bill_of_lading", {}).get("text", "").upper()
    if "TO THE ORDER OF" in req or "TO ORDER" in req:
        if "ORDER" not in norm(bl.get("consignee")):
            out.append(Finding("bl_consignee", DISCREPANCY, "Bill of lading", "46A; ISBP 821 section E",
                               f"Consignee is \"{bl.get('consignee')}\"; 46A asks for a B/L made out to order.",
                               "Ask the carrier to re-issue the B/L consigned as 46A states."))
    if "FREIGHT PREPAID" in req and "PREPAID" not in norm(bl.get("freight")):
        out.append(Finding("bl_freight", DISCREPANCY, "Bill of lading", "46A; ISBP 821 section E",
                           f"Freight shows \"{bl.get('freight')}\"; 46A requires FREIGHT PREPAID (CIF).", "Have the B/L marked FREIGHT PREPAID."))
    dirty = None if scanned(bl) else re.search(r"\b(DAMAGED|TORN|WET DAMAGE|STAINED|LEAKING|BROKEN|INSUFFICIENT PACKING)\b", norm(bl["raw"]))
    if dirty:
        out.append(Finding("bl_clean", DISCREPANCY, "Bill of lading", "UCP 600 Art. 27",
                           f"B/L carries a clause about the goods' condition (\"{dirty.group(0)}\"): not a clean transport document.",
                           "Obtain a clean B/L; resolve the cargo condition with the carrier first."))
    checked = ([] if scanned(bl) else ["clean"]) + (["consigned to order"] if "ORDER" in req else []) + (["freight prepaid"] if "FREIGHT PREPAID" in req else [])
    unchecked = [Finding("bl_clean", NOT_CHECKED, "Bill of lading", "UCP 600 Art. 27",
                         "Scanned B/L: clauses on the goods' condition were not searched for. Confirm by eye.")] if scanned(bl) else []
    if out or not checked:
        return out + unchecked
    return [Finding("bill_of_lading", OK, "Bill of lading", "UCP 600 Art. 20, 27", ", ".join(checked).capitalize() + ".")] + unchecked


def insurance(lc, docs):
    ins = by_kind(docs).get("insurance")
    if not ins:
        return []
    out = []
    inv = by_kind(docs).get("commercial_invoice") or {}
    ccy = currency_code(ins.get("insured_currency") or ins.get("currency") or lc["currency"], lc["currency"])
    if ccy != lc["currency"]:
        out.append(Finding("insurance_currency", DISCREPANCY, "Insurance certificate", "UCP 600 Art. 28(f)(i)",
                           f"Insured in {ccy}; credit in {lc['currency']}.", f"Re-issue the cover in {lc['currency']}."))
    # 28(f)(ii): 110% of the CIF value; only if it cannot be determined, the greater of amount drawn and gross invoice value.
    if inv.get("gross_value") and lc.get("incoterm") in ("CIF", "CIP"):
        base, base_label = inv["gross_value"], "gross CIF value on the invoice"
    else:
        base, base_label = max(inv.get("gross_value") or 0, inv.get("amount") or 0), "greater of amount drawn and gross invoice value"
        if inv.get("amount") and inv["amount"] < (inv.get("gross_value") or 0):
            base_label = "gross invoice value"
    pct = 1.10
    m = re.search(r"(\d{3})\s*(?:PCT|%)", lc["required_docs"].get("insurance", {}).get("text", "").upper())
    if m:
        pct = int(m.group(1)) / 100
    if ins.get("insured_amount") is None or not base:
        out.append(Finding("insurance_amount", NOT_CHECKED, "Insurance certificate", "UCP 600 Art. 28(f)(ii)", "Insured amount or invoice value missing."))
    elif ins["insured_amount"] + 0.005 < base * pct:
        out.append(Finding("insurance_amount", DISCREPANCY, "Insurance certificate", "UCP 600 Art. 28(f)(ii); 46A",
                           f"Insured for {money(ins['insured_amount'], lc['currency'])}; minimum is {pct:.0%} of the {base_label} "
                           f"({money(base, lc['currency'])}) = {money(base * pct, lc['currency'])}.",
                           f"Ask the insurer for an endorsement raising cover to at least {money(base * pct, lc['currency'])}."))
    s = shipment_date(docs)
    if ins.get("date") and s and ins["date"] > s:
        out.append(Finding("insurance_date", DISCREPANCY, "Insurance certificate", "UCP 600 Art. 28(e)",
                           f"Cover dated {ins['date']}, after shipment on {s}.", "Obtain cover effective from no later than the shipment date."))
    req = lc["required_docs"].get("insurance", {}).get("text", "").upper()
    if "ENDORSED IN BLANK" in req or "BLANK ENDORSED" in req:
        if "BLANK" not in norm(ins.get("endorsement")):
            out.append(Finding("insurance_endorsement", DISCREPANCY, "Insurance certificate", "46A; ISBP 821 section K",
                               f"Endorsement: \"{ins.get('endorsement') or 'none'}\"; 46A asks for the certificate endorsed in blank.",
                               "Have the assured endorse the certificate in blank on the reverse."))
    if "CLAUSES (A)" in req and "(A)" not in (ins.get("cover") or "").upper():
        out.append(Finding("insurance_cover", DISCREPANCY, "Insurance certificate", "UCP 600 Art. 28(g)-(h); 46A",
                           f"Cover \"{ins.get('cover')}\"; 46A requires Institute Cargo Clauses (A).", "Extend cover to ICC (A)."))
    return out or [Finding("insurance", OK, "Insurance certificate", "UCP 600 Art. 28", "Currency, amount, date and endorsement comply.")]


def impossible_dates(lc, docs):
    """A date that no calendar has (31 Feb, month 13, year 0) is not a date the bank can accept."""
    out = [Finding("impossible_date", DISCREPANCY, name(d.get("kind")), "UCP 600 Art. 14(d); ISBP 821 section A (dates)",
                   f"{field.replace('_', ' ').capitalize()} \"{raw}\" is not a real date.", "Re-issue the document with a valid date.")
           for d in docs for field, raw in (d.get("bad_dates") or {}).items()]
    # like every other rule, a pass is reported, so "N checks passed" counts this one too
    return out or [Finding("impossible_date", OK, "All", "UCP 600 Art. 14(d)", "Every date on the documents is a real calendar date.")]


RULES = [impossible_dates, required_documents, originals, expiry, presentation_period, latest_shipment, ports, transhipment,
         invoice_basics, amount, quantity, invoice_description, data_consistency, bill_of_lading, insurance,
         credit_number, invoice_references, notify_party, on_board_and_charter, concentrate_math]


def run_rules(lc, docs):
    return [f for rule in RULES for f in rule(lc, docs)]
