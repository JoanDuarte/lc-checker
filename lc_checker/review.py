"""Review a DRAFT letter of credit from the seller's side, before accepting it.

Each check reads the MT700 (and optionally the sales contract) and returns Risk
items with a severity and the amendment text to ask the buyer for. The list,
its thresholds and its wording are documented in docs/soft-clauses.md.
"""
import re
from dataclasses import dataclass, asdict
from datetime import timedelta

from .parse import mt700_tags, parse_mt700, split_items, parse_date, parse_number

AMEND, NEGOTIATE, NOTE = "amend", "negotiate", "note"
DISCLAIMER = ("Review criteria, not legal or banking advice: the bank's examiner and your own counsel decide. "
              "Check every finding against the original documents.")
# Thresholds: review criteria set by the author, based on UCP 600 / ISBP 821 (docs/soft-clauses.md); change them here.
PRESENTATION_NEGOTIATE_BELOW = 14  # B2: field 48 under this many days -> negotiate (UCP 600 Art. 14(c) default is 21)
PRESENTATION_AMEND_BELOW = 7       # B2: under this -> amend
COPY_SET_MIN_BANKING_DAYS = 3      # B6: beneficiary's certificate of sending copies to the applicant
ONE_VESSEL_MAX_MT = 60000          # C10: a cargo above this does not fit one vessel (one figure for all trades; per-commodity if it matters)


@dataclass
class Risk:
    id: str           # e.g. "A1 applicant-document"
    severity: str     # amend | negotiate | note
    field: str        # MT700 field(s) it is about
    title: str        # one line
    found: str        # what the draft says
    why: str          # why it hurts the seller
    amendment: str = ""  # text to request, SWIFT style

    def to_dict(self):
        return asdict(self)


def flat(s):
    return " ".join((s or "").upper().split())


def clauses(t):
    """(field, item text) for every 46A / 47A item, flattened."""
    return [(tag, flat(i)) for tag in ("46A", "47A") for i in split_items(t.get(tag, ""))]


def sentence(s):
    return s[:1].upper() + s[1:] + "."


def quote(s, n=110):
    return s if len(s) <= n else s[: n - 1] + "…"


def find(t, pattern):
    """First 46A/47A item matching pattern -> (field, item, match) or None."""
    for tag, item in clauses(t):
        m = re.search(pattern, item)
        if m:
            return tag, item, m
    return None


# ------------------------------------------------------------------ A. soft clauses

def applicant_document(lc, t):
    out = []
    for tag, item in clauses(t):
        m = re.search(r"\b(SIGNED|COUNTERSIGNED|ISSUED|APPROVED|AUTHENTICATED|ENDORSED)\s+BY\s+(THE\s+)?(APPLICANT|BUYER|OPENER)", item)
        if m:
            doc = re.split(r"\s+(?:TO BE|ISSUED|SIGNED|COUNTERSIGNED|APPROVED|AUTHENTICATED|ENDORSED)\b|,", item)[0]
            out.append(Risk("A1 applicant-document", AMEND, tag, "A document depends on the buyer",
                            quote(item), f"\"{m.group(0).lower()}\": if the buyer does not sign, the credit cannot be drawn.",
                            f"DELETE \"{quote(doc, 60)}\" AS WORDED. REPLACE BY THE SAME DOCUMENT ISSUED BY AN INDEPENDENT INSPECTION COMPANY AT THE LOADING PORT."))
    return out


def applicant_approval(lc, t):
    hit = find(t, r"SUBJECT TO (THE\s+)?(APPLICANT|BUYER)'?S?\s+(APPROVAL|ACCEPTANCE|SATISFACTION|CONFIRMATION)|"
                  r"(APPROVED|ACCEPTED) BY (THE\s+)?(APPLICANT|BUYER) PRIOR TO")
    if not hit:
        return []
    tag, item, m = hit
    return [Risk("A2 applicant-approval", AMEND, tag, "Payment subject to the buyer's approval", quote(item),
                 "The buyer can refuse for any reason; the bank's undertaking becomes conditional.",
                 f"DELETE CLAUSE \"{quote(item, 70)}\" IN ITS ENTIRETY.")]


def not_operative(lc, t):
    texts = [(tag, item) for tag, item in clauses(t)] + [(tag, flat(t.get(tag))) for tag in ("40A", "72Z", "78") if t.get(tag)]
    for tag, item in texts:
        m = re.search(r"(NOT OPERATIVE|INOPERATIVE|BECOME OPERATIVE|BECOMES OPERATIVE|WILL BE OPERATIVE)\b.{0,80}", item)
        if m:
            return [Risk("A3 not-operative", AMEND, tag, "Credit not operative until a later event", quote(item),
                         "The credit exists but binds nobody until the buyer triggers it.",
                         f"CREDIT IS OPERATIVE FROM ITS DATE OF ISSUE. DELETE CLAUSE \"{quote(item, 60)}\".")]
    return []


def nomination_by_amendment(lc, t):
    hit = find(t, r"(VESSEL|SHIPPING (COMPANY|LINE)|CARRIER|INSPECTION COMPANY|INSPECTOR|SURVEYOR)\b.{0,60}"
                  r"(NOMINATED|ADVISED|APPROVED|DESIGNATED)\s+BY\s+(THE\s+)?(APPLICANT|BUYER|AMENDMENT)|"
                  r"(DETAILS|NAME OF VESSEL).{0,40}(ADVISED|NOTIFIED)\s+BY\s+(AN\s+)?AMENDMENT")
    if not hit:
        return []
    tag, item, m = hit
    return [Risk("A4 nomination-by-amendment", AMEND, tag, "Buyer must nominate before you can perform", quote(item),
                 "Until the buyer nominates (by amendment), shipment cannot comply.",
                 "VESSEL / INSPECTION COMPANY TO BE NOMINATED BY BENEFICIARY. ANY VESSEL ACCEPTABLE PROVIDED CLASSED 100A1 OR EQUIVALENT.")]


def import_licence(lc, t):
    hit = find(t, r"IMPORT (LICEN[CS]E|PERMIT)")
    if not hit:
        return []
    tag, item, _ = hit
    return [Risk("A5 import-licence", AMEND, tag, "Credit tied to the buyer's import licence", quote(item),
                 "The buyer's regulatory risk is moved onto the seller.",
                 "DELETE ANY REFERENCE TO IMPORT LICENCE. OBTAINING THE IMPORT LICENCE IS APPLICANT'S RESPONSIBILITY.")]


def payment_on_arrival(lc, t):
    texts = clauses(t) + [(tag, flat(t.get(tag))) for tag in ("42C", "42P", "42M", "78") if t.get(tag)]
    for tag, item in texts:
        m = re.search(r"(UPON|AFTER|ON) (ARRIVAL|RECEIPT) OF (THE\s+)?(GOODS|CARGO|VESSEL)|AFTER (CUSTOMS )?CLEARANCE|"
                      r"INSPECTION AT (THE\s+)?(DISCHARGE|DESTINATION|UNLOADING) PORT.{0,40}(PAYMENT|PAYABLE)|"
                      r"(PAYMENT|PAYABLE).{0,60}(ARRIVAL|DISCHARGE) OF (THE\s+)?(GOODS|CARGO)", item)
        if m:
            return [Risk("A6 payment-on-arrival", AMEND, tag, "Payment depends on the goods arriving", quote(item),
                         "Turns a documentary credit into collection against delivery: the seller carries voyage and buyer risk.",
                         "PAYMENT AT SIGHT AGAINST PRESENTATION OF COMPLYING DOCUMENTS.")]
    return []


DOC_WORDS = r"CERTIFICATE|DECLARATION|STATEMENT|EVIDENCING|SHOWING|DOCUMENT|INVOICE|B/L|BILL OF LADING|REPORT|LETTER"
ADMIN_47A = r"CREDIT NUMBER|DISCREPANCY FEE|CHARGES|THIRD PART|LANGUAGE|PRESENTED|REIMBURSE|ACCEPTABLE|TOLERANCE"


def non_documentary(lc, t):
    out = []
    for item in (flat(i) for i in split_items(t.get("47A", ""))):
        if re.search(DOC_WORDS, item) or re.search(ADMIN_47A, item):
            continue
        if re.search(r"\b(MUST|SHALL|TO BE|NOT OLDER|NOT EXCEED|NOT ALLOWED|PROHIBITED)\b", item):
            out.append(Risk("A7 non-documentary", NOTE, "47A", "Condition with no document to prove it", quote(item),
                            "UCP 600 Art. 14(h): the bank disregards it, but any document showing conflicting data is discrepant.",
                            f"ADD: CERTIFICATE FROM CARRIER OR MASTER EVIDENCING THAT {quote(item, 60).rstrip('.')}. OR DELETE THE CONDITION."))
    return out


# ------------------------------------------------------------------ B. dates

def expiry_gap(lc, t):
    if not lc["latest_shipment"]:
        return []
    gap = (lc["expiry_date"] - lc["latest_shipment"]).days
    if gap >= lc["presentation_days"]:
        return []
    return [Risk("B1 expiry-gap", NEGOTIATE, "31D / 44C / 48", "Less time to present than field 48 suggests",
                 f"Latest shipment {lc['latest_shipment']}, expiry {lc['expiry_date']}: {gap} days; field 48 allows {lc['presentation_days']}.",
                 f"Shipping on the last allowed day leaves {gap} days to collect certificates and courier originals.",
                 f"EXTEND EXPIRY DATE TO {lc['latest_shipment'] + timedelta(days=lc['presentation_days']):%y%m%d}.")]


def short_presentation(lc, t):
    days = lc["presentation_days"]
    if days >= PRESENTATION_NEGOTIATE_BELOW:
        return []
    return [Risk("B2 short-presentation", AMEND if days < PRESENTATION_AMEND_BELOW else NEGOTIATE, "48", "Presentation period is short",
                 f"Documents to be presented within {days} days of shipment; the UCP 600 Art. 14(c) default is 21.",
                 f"Independent inspection certificates plus courier of original B/Ls rarely fit in under {PRESENTATION_NEGOTIATE_BELOW} days.",
                 "DOCUMENTS TO BE PRESENTED WITHIN 21 DAYS AFTER THE DATE OF SHIPMENT BUT WITHIN THE VALIDITY OF THE CREDIT.")]


def expiry_abroad(lc, t):
    ben_country = flat(t.get("59", "")).replace(",", " ").split()
    place = flat(lc["expiry_place"])
    avail = flat(t.get("41A", "") or t.get("41D", ""))
    if not place or not ben_country:
        return []
    ben = " ".join(ben_country[-2:])  # e.g. "SOUTH AFRICA"
    if ben_country[-1] in place:
        return []
    with_issuer = "ISSUING BANK" in avail or not avail
    return [Risk("B3 expiry-abroad", NEGOTIATE, "31D / 41a", "Credit expires outside the seller's country",
                 f"Expiry place \"{lc['expiry_place']}\"; beneficiary in {ben.title()}." + (" Available with the issuing bank." if with_issuer else ""),
                 "Originals must physically reach a bank abroad before expiry: courier time eats the presentation period.",
                 f"EXPIRY PLACE: {ben}. CREDIT AVAILABLE WITH ANY BANK IN {ben} BY NEGOTIATION.")]


def docs_after_arrival(lc, t):
    hit = find(t, r"(CERTIFICATE|REPORT)S? OF (WEIGHT|QUALITY|ANALYSIS).{0,80}(DISCHARGE|DESTINATION|UNLOADING) PORT|"
                  r"(DISCHARGE|DESTINATION|UNLOADING) PORT.{0,40}(WEIGHT|QUALITY|ANALYSIS|ASSAY)|"
                  r"\bFINAL (COMMERCIAL\s+)?INVOICE\b|OUTTURN|LANDED (WEIGHT|QUALITY)")
    if not hit:
        return []
    tag, item, m = hit
    balance_days = two_draws(t)
    room = (lc["expiry_date"] - lc["latest_shipment"]).days if lc["latest_shipment"] else None
    if balance_days and (room is None or room >= balance_days):
        return [Risk("B4 docs-after-arrival", NOTE, tag, "Final documents settle a separate balance drawing", quote(item),
                     f"Provisional drawing against loading documents, balance against the final invoice within {balance_days} days: "
                     "the usual concentrate structure. Check the voyage plus destination weight and assay fit before expiry.")]
    late = (f" The balance drawing allows {balance_days} days but the expiry leaves only {room} after the latest shipment date."
            if balance_days else "")
    return [Risk("B4 docs-after-arrival", AMEND, tag, "Required document only exists after the cargo arrives", quote(item),
                 f"Documents issued at the discharge port or after final settlement cannot exist within {lc['presentation_days']} days of shipment: the presentation will be late." + late,
                 "CERTIFICATES OF WEIGHT AND QUALITY ISSUED AT THE LOADING PORT ARE FINAL FOR L/C PURPOSES. FINAL SETTLEMENT OUTSIDE THE CREDIT.")]


def two_draws(t):
    """Provisional drawing of 90-95% plus a balance / final-invoice drawing with its own presentation period -> its days, else 0."""
    text = flat(" ".join(t.get(k, "") for k in ("45A", "46A", "47A", "48")))
    partial = re.search(r"\b9[0-5](\.\d+)?\s*(PCT|%|PERCENT)", text)
    balance = re.search(r"(BALANCE|FINAL INVOICE|REMAINING \d+\s*(PCT|%)).{0,160}WITHIN (\d+) (CALENDAR |BANKING |WORKING )?DAYS", text)
    return int(balance.group(3)) if partial and balance else 0


def copy_set_deadline(lc, t):
    hit = find(t, r"(NON[- ]NEGOTIABLE|COPY|COPIES).{0,120}(SENT|DISPATCHED|COURIERED|FAXED|E-?MAILED|FORWARDED).{0,80}"
                  r"(APPLICANT|BUYER).{0,60}WITHIN (\d+) ?(HOURS|(BANKING |WORKING |BUSINESS |CALENDAR )?DAYS)")
    if not hit:
        return []
    tag, item, m = hit
    n, unit = int(m.group(4)), m.group(5)
    # 3 banking days can span a weekend: hours and calendar (or plain) days need 2 more to give the same time
    banking = re.match(r"(BANKING|WORKING|BUSINESS)", unit)
    days = n / 24 if unit == "HOURS" else n
    if days >= COPY_SET_MIN_BANKING_DAYS + (0 if banking else 2):
        return []
    return [Risk("B6 copy-set-deadline", NEGOTIATE, tag, "Copies to the buyer on a very short deadline", quote(item),
                 f"{n} {unit.lower()} to send the non-negotiable set leaves no margin for a late carrier or inspector; "
                 "a missed day makes the beneficiary's certificate untrue and the presentation discrepant.",
                 f"NON-NEGOTIABLE DOCUMENTS TO BE SENT TO THE APPLICANT WITHIN {max(5, COPY_SET_MIN_BANKING_DAYS)} BANKING DAYS AFTER SHIPMENT.")]


def sanctions_discretion(lc, t):
    hit = find(t, r"SANCTION.{0,200}(DISCRETION|RESERVES? THE RIGHT|MAY (REFUSE|DECLINE|DELAY|WITHHOLD)|INTERNAL POLIC|NOT BE LIABLE)|"
                  r"(DISCRETION|RESERVES? THE RIGHT|MAY (REFUSE|DECLINE|DELAY|WITHHOLD)|INTERNAL POLIC).{0,200}SANCTION")
    if not hit:
        return []
    tag, item, _ = hit
    return [Risk("A8 sanctions-discretion", NOTE, tag, "Sanctions clause lets the bank refuse at its discretion", quote(item),
                 "Worded around the bank's own policy, the clause turns the undertaking into an option. Common, and rarely removed; ask to narrow it.",
                 "SANCTIONS CLAUSE TO APPLY ONLY TO SANCTIONS LAWS AND REGULATIONS BINDING ON THE ISSUING BANK. DELETE REFERENCES TO INTERNAL POLICY OR DISCRETION.")]


# ------------------------------------------------------------------ C. internal consistency

def containerised(lc):
    return bool(re.search(r"CONTAINERS?\b|\b\d+\s*X\s*(20|40)\s*(FT|')", flat(lc["goods"]) + " " +
                          flat(lc["required_docs"].get("bill_of_lading", {}).get("text", ""))))


def partial_shipment(lc, t):
    if "NOT ALLOWED" not in flat(t.get("43P", "")) and "PROHIBITED" not in flat(t.get("43P", "")):
        return []
    goods = flat(lc["goods"])
    qty, unit = lc.get("quantity"), (lc.get("quantity_unit") or "").upper()
    big = qty and unit in ("MT", "WMT", "DMT") and qty > ONE_VESSEL_MAX_MT
    several = re.search(r"\b([2-9]|\d{2,})\s*X\s*(20|40)|CONTAINERS\b|VESSELS\b|SEVERAL (SHIPMENTS|LOTS)", goods)
    if not (big or several):
        return []
    why = (f"{qty:,.0f} {unit} does not fit one vessel" if big else "The cargo moves in several containers or vessels")
    return [Risk("C10 partial-shipment", NEGOTIATE, "43P / 45A", "Partial shipments prohibited for a cargo that moves in parts",
                 f"43P: {t['43P'].strip()}; 45A: {quote(goods, 90)}",
                 why + ": a split loading (different vessel or date) would be a discrepancy. Several containers on one vessel and voyage "
                 "are not a partial shipment (UCP 600 Art. 31(b)), but the bank's reading is the risk.",
                 "43P: ALLOWED.")]


def transhipment_containers(lc, t):
    if "NOT ALLOWED" not in flat(t.get("43T", "")) and "PROHIBITED" not in flat(t.get("43T", "")):
        return []
    if not containerised(lc):
        return []
    return [Risk("C11 transhipment-containers", NEGOTIATE, "43T", "Transhipment prohibited for containerised cargo",
                 f"43T: {t['43T'].strip()}; the goods move in containers.",
                 "UCP 600 Art. 20(c)(ii) accepts a B/L showing transhipment of containers when one B/L covers the whole voyage, "
                 "but the prohibition invites a dispute over a feeder vessel. Ask for it to be deleted.",
                 "43T: ALLOWED.")]


def origin_issuer(lc, t):
    loading = flat(lc["port_of_loading"]).replace(",", " ").split()
    for tag, item in clauses(t):
        m = re.search(r"CERTIFICATE OF ORIGIN.{0,80}ISSUED BY (.{3,80}?)(\.|,| IN \d| SHOWING| STATING|$)", item)
        if not m or not loading:
            continue
        issuer, country = m.group(1), loading[-1]
        origin = re.search(r"(?m)^\s*(?:COUNTRY OF )?ORIGIN:?\s+(.+?)\s*$", t.get("45A", "").upper())
        origin_words = origin.group(1).replace(",", " ").split() if origin else []
        if (country in issuer or "BENEFICIARY" in issuer or "INDEPENDENT" in issuer
                or (origin_words and origin_words[-1] in issuer)):  # issued in the 45A origin country (cargo in transit): normal
            continue
        return [Risk("C12 origin-issuer", NOTE, tag, "Certificate of origin from a body outside the loading and origin countries", quote(item),
                     f"Issuer \"{issuer.title()}\" names neither {' '.join(loading[-2:]).title()}, the loading country, nor the origin in 45A. "
                     "Confirm the body exists and issues certificates there before accepting.",
                     "CERTIFICATE OF ORIGIN ISSUED BY A CHAMBER OF COMMERCE OR COMPETENT AUTHORITY IN THE COUNTRY OF ORIGIN OR OF LOADING.")]
    return []


def tolerance_mismatch(lc, t):
    q = lc["quantity_tol"]
    plus = lc["tolerance"][0]
    if q is None or q <= plus + 1e-9:
        return []
    return [Risk("C1 tolerance-mismatch", NEGOTIATE, "45A / 39A", "Quantity tolerance wider than amount tolerance",
                 f"45A allows {lc['quantity']:,.0f} {lc['quantity_unit']} +/-{q:.0%}; 39A allows the amount +{plus:.0%}.",
                 f"Loading the top of the quantity range ({q:.0%} over) leaves the excess unpaid under the credit (UCP 600 Art. 30).",
                 f"39A: {round(q * 100)}/{round(q * 100)}.")]


def insurance_incoterm(lc, t):
    term = lc["incoterm"]
    if term in ("FOB", "CFR", "FCA") and "insurance" in lc["required_docs"]:
        return [Risk("C2 insurance-incoterm", NEGOTIATE, "45A / 46A", f"Insurance required on a {term} sale",
                     f"{term} in 45A, but 46A asks for an insurance document.",
                     f"Under {term} the buyer insures; this is a cost the price does not include.",
                     "DELETE INSURANCE DOCUMENT FROM 46A. INSURANCE TO BE COVERED BY APPLICANT.")]
    if term in ("CIF", "CIP") and "insurance" not in lc["required_docs"]:
        return [Risk("C2 insurance-incoterm", NOTE, "45A / 46A", f"{term} sale with no insurance document required",
                     f"{term} in 45A; 46A does not ask for insurance.", "Not a risk for payment; check the contract still obliges you to insure.")]
    return []


def bl_to_applicant(lc, t):
    out = []
    bl = flat(lc["required_docs"].get("bill_of_lading", {}).get("text", ""))
    app = flat(lc["applicant"]).split(",")[0]
    m = re.search(r"(CONSIGNED|MADE OUT) TO (?!(THE )?ORDER)(.{0,60})", bl)
    if bl and m and ("APPLICANT" in m.group(3) or (app and app[:15] in m.group(3))):
        out.append(Risk("C3 bl-to-applicant", AMEND, "46A", "Bill of lading consigned straight to the buyer", quote(bl),
                        "A straight B/L to the buyer hands over the cargo before you are paid.",
                        "B/L MADE OUT TO ORDER OF ISSUING BANK, NOTIFY APPLICANT. FULL SET TO BE PRESENTED TO THE BANK."))
    hit = find(t, r"(1/3|ONE|ONE THIRD).{0,30}ORIGINAL.{0,60}(SENT|DISPATCHED|COURIERED|FORWARDED).{0,30}(DIRECTLY )?TO (THE\s+)?(APPLICANT|BUYER)")
    if hit:
        tag, item, _ = hit
        out.append(Risk("C3 bl-to-applicant", AMEND, tag, "An original B/L goes straight to the buyer", quote(item),
                        "One original is enough to take delivery: the buyer can collect the cargo without paying.",
                        "DELETE CLAUSE. FULL SET OF ORIGINAL B/LS TO BE PRESENTED TO THE BANK."))
    return out


def charter_party(lc, t):
    goods = flat(lc["goods"])
    hit = find(t, r"CHARTER PARTY (BILLS? OF LADING|B/LS?) (ARE |IS )?NOT (ACCEPTABLE|ALLOWED)")
    if hit and re.search(r"\bBULK\b", goods) and not containerised(lc):  # containers move on liner B/Ls: never flagged
        tag, item, _ = hit
        return [Risk("C4 charter-party", AMEND, tag, "Bulk cargo, but charter party B/Ls refused", quote(item),
                     "Bulk cargo usually moves under a charter party B/L: the document you will hold does not comply.",
                     "CHARTER PARTY BILLS OF LADING ACCEPTABLE.")]
    return []


def third_party_docs(lc, t):
    hit = find(t, r"THIRD PART(Y|IES)'? DOCUMENTS? (ARE |IS )?NOT ACCEPTABLE")
    inspected = any(re.search(r"INSPECTION COMPANY|SURVEYOR|INDEPENDENT", flat(d["text"])) for d in lc["required_docs"].values())
    if hit and inspected:
        tag, item, _ = hit
        return [Risk("C5 third-party-docs", AMEND, tag, "Third-party documents refused, yet inspection certificates required", quote(item),
                     "The inspection certificates in 46A are issued by a third party: the credit contradicts itself.",
                     "THIRD PARTY DOCUMENTS ACCEPTABLE EXCEPT INVOICE.")]
    return []


def draft_on_applicant(lc, t):
    drawee = flat(t.get("42A", "") or t.get("42D", ""))
    app = flat(lc["applicant"]).split(",")[0]
    if drawee and ("APPLICANT" in drawee or (app and app[:15] in drawee)):
        return [Risk("C6 draft-on-applicant", AMEND, "42a", "Drafts drawn on the buyer", f"Drawee: {t.get('42A') or t.get('42D')}",
                     "UCP 600 Art. 6(c): a credit must not be available by a draft drawn on the applicant; payment would depend on the buyer.",
                     "DRAFTS DRAWN ON ISSUING BANK.")]
    return []


def not_irrevocable_or_ucp(lc, t):
    form, rules = flat(t.get("40A", "")), flat(t.get("40E", ""))
    problems = []
    if form and "IRREVOCABLE" not in form:
        problems.append(f"form \"{t['40A'].strip()}\"")
    if "UCP" not in rules:
        problems.append(f"applicable rules \"{t.get('40E', '').strip() or 'not stated'}\"")
    if not problems:
        return []
    return [Risk("C7 not-irrevocable-or-ucp", AMEND, "40A / 40E", "Credit form or rules are not standard", sentence("; ".join(problems)),
                 "Without an irrevocable credit subject to UCP 600, none of the protections the other checks rely on apply.",
                 "FORM OF DOCUMENTARY CREDIT: IRREVOCABLE. APPLICABLE RULES: UCP LATEST VERSION.")]


def discrepancy_fee(t):
    for item in (flat(i) for i in split_items(t.get("47A", ""))):
        m = re.search(r"DISCREPANCY FEE OF ([A-Z]{3})\s*([\d,.]+)", item)
        if m:
            return m.group(1), parse_number(m.group(2))
    return None


def fees_and_charges(lc, t):
    parts = []
    fee = discrepancy_fee(t)
    if fee:
        parts.append(f"discrepancy fee {fee[0]} {fee[1]:,.2f} per discrepant presentation (47A)")
    charges = flat(t.get("71D", ""))
    if "BENEFICIARY" in charges:
        parts.append(f"charges: {t['71D'].strip()}")
    if not parts:
        return []
    return [Risk("C8 fees-and-charges", NOTE, "47A / 71D", "Fees the seller pays", sentence("; ".join(parts)),
                 "Every discrepant presentation costs this fee plus the days until the buyer waives; see the cost estimate on the presentation check.")]


def no_confirmation(lc, t):
    if flat(t.get("49", "")) != "WITHOUT":
        return []
    return [Risk("C9 no-confirmation", NOTE, "49", "Credit is not confirmed", "Confirmation instructions: WITHOUT.",
                 "Issuing-bank and country risk stay with the seller. Whether that matters depends on the bank, not on the text.",
                 "ADVISING BANK REQUESTED TO ADD ITS CONFIRMATION (or arrange silent confirmation).")]


# ------------------------------------------------------------------ D. against the sales contract

def parse_contract(text):
    """'Label: value' lines -> dict of contract terms used by the D checks."""
    kv = {}
    for line in (text or "").splitlines():
        m = re.match(r"^\s*([A-Za-z][A-Za-z ./()-]{1,40}?)\s*:\s*(.+)$", line)
        if m:
            kv[m.group(1).strip().lower()] = m.group(2).strip()
    c = {"raw": kv}
    if "incoterm" in kv:
        c["incoterm"] = next((w for w in ("CIF", "CIP", "FOB", "CFR", "FCA") if w in kv["incoterm"].upper()), None)
    for k in ("port of loading", "port of discharge"):
        if k in kv:
            c[k.replace(" ", "_")] = kv[k]
    if "quantity" in kv:
        m = re.search(r"([\d.,]+)\s*(WMT|DMT|MT)\b.*?(\d+)\s*(?:PCT|%)", kv["quantity"].upper())
        if m:
            c["quantity"], c["quantity_unit"], c["quantity_tol"] = float(m.group(1).replace(",", "")), m.group(2), float(m.group(3)) / 100
    if "laycan" in kv:
        dates = re.findall(r"\d{4}-\d{2}-\d{2}", kv["laycan"])
        if len(dates) == 2:
            c["laycan"] = (parse_date(dates[0]), parse_date(dates[1]))
    if "provisional price" in kv:
        c["price"] = parse_number(kv["provisional price"])
    if "provisional payment" in kv:
        c["provisional_pct"] = parse_number(kv["provisional payment"]) / 100
    return c


def swift_amount(ccy, x):
    return f"{ccy}{x:.2f}".replace(".", ",")


def port_key(s):
    return flat(s).replace("PORT OF ", "").replace(",", " ").split()[0] if s and s.split() else ""


def against_contract(lc, c):
    out = []
    if c.get("incoterm") and lc["incoterm"] and c["incoterm"] != lc["incoterm"]:
        out.append(Risk("D1 contract-incoterm", AMEND, "45A", "Incoterm differs from the contract",
                        f"Credit: {lc['incoterm']}; contract: {c['raw']['incoterm']}.", "Documents, insurance and freight obligations follow the Incoterm.",
                        f"45A: AMEND DELIVERY TERMS TO {c['raw']['incoterm'].upper()}."))
    for k, field in (("port_of_loading", "44E"), ("port_of_discharge", "44F")):
        if c.get(k) and lc[k] and port_key(c[k]) not in flat(lc[k]):
            out.append(Risk("D2 contract-ports", AMEND, field, f"{field} differs from the contract",
                            f"Credit: {lc[k]}; contract: {c[k]}.", "The B/L will show the contract port and be discrepant.",
                            f"{field}: {c[k].upper()}."))
    if c.get("quantity") and lc["quantity"] and (abs(c["quantity"] - lc["quantity"]) > 1e-6 or c["quantity_tol"] != lc["quantity_tol"]):
        out.append(Risk("D3 contract-quantity", AMEND, "45A", "Quantity or tolerance differs from the contract",
                        f"Credit: {lc['quantity']:,.0f} {lc['quantity_unit']} +/-{lc['quantity_tol']:.0%}; contract: {c['raw']['quantity']}.",
                        "Loading what the contract allows can fall outside the credit (UCP 600 Art. 30).",
                        f"45A: QUANTITY {c['raw']['quantity'].upper()}."))
    if c.get("price") and c.get("quantity"):
        pct = c.get("provisional_pct", 1.0)
        need = c["price"] * c["quantity"] * (1 + c["quantity_tol"]) * pct
        have = lc["amount"] * (1 + lc["tolerance"][0])
        if have + 0.005 < need:
            out.append(Risk("D4 contract-amount", AMEND, "32B / 39A", "Credit amount does not cover the contract",
                            f"Max drawable {lc['currency']} {have:,.2f}; contract needs up to {lc['currency']} {need:,.2f} "
                            f"({pct:.0%} × {c['price']:,.2f} × {c['quantity'] * (1 + c['quantity_tol']):,.3f} {c['quantity_unit']}).",
                            "Part of a contract-compliant shipment would be unpaid under the credit.",
                            f"32B: INCREASE TO {swift_amount(lc['currency'], need / (1 + lc['tolerance'][0]))}."))
    if c.get("laycan") and lc["latest_shipment"] and lc["latest_shipment"] < c["laycan"][1]:
        out.append(Risk("D5 contract-laycan", AMEND, "44C", "Latest shipment falls inside the laycan",
                        f"44C {lc['latest_shipment']}; contract laycan {c['laycan'][0]} to {c['laycan'][1]}.",
                        "A vessel arriving late in the laycan, which the contract allows, would ship after 44C.",
                        f"44C: {c['laycan'][1]:%y%m%d}."))
    return out


CHECKS = [applicant_document, applicant_approval, not_operative, nomination_by_amendment, import_licence,
          payment_on_arrival, non_documentary, sanctions_discretion, expiry_gap, short_presentation, expiry_abroad,
          docs_after_arrival, copy_set_deadline, tolerance_mismatch, insurance_incoterm, bl_to_applicant, charter_party,
          third_party_docs, draft_on_applicant, not_irrevocable_or_ucp, fees_and_charges, no_confirmation,
          partial_shipment, transhipment_containers, origin_issuer]


def review(lc_text, contract_text=None):
    """Draft MT700 (+ optional contract terms) -> JSON-serialisable review report."""
    t = mt700_tags(lc_text)
    lc = parse_mt700(lc_text)
    risks = [r for check in CHECKS for r in check(lc, t)]
    # a clause already flagged by a specific check is not repeated as a generic A7 note
    specific = {r.found for r in risks if not r.id.startswith("A7")}
    risks = [r for r in risks if not (r.id.startswith("A7") and r.found in specific)]
    if contract_text:
        risks += against_contract(lc, parse_contract(contract_text))
    order = {AMEND: 0, NEGOTIATE: 1, NOTE: 2}
    risks.sort(key=lambda r: order[r.severity])
    counts = {s: sum(r.severity == s for r in risks) for s in order}
    verdict = "DO NOT ACCEPT AS DRAFTED" if counts[AMEND] else ("NEGOTIATE" if counts[NEGOTIATE] else "ACCEPTABLE")
    return {
        "lc": {k: str(lc[k]) for k in ("lc_number", "beneficiary", "applicant", "currency", "amount",
                                       "expiry_date", "latest_shipment", "port_of_loading", "port_of_discharge")},
        "risks": [r.to_dict() for r in risks],
        "counts": counts,
        "verdict": verdict,
        "contract": bool(contract_text),
        "disclaimer": DISCLAIMER,
    }
