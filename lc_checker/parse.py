"""Turn an MT700 and plain-text trade documents into flat field dicts.

The rules in rules.py read only these dicts, so a field can come from this
deterministic parser or from the optional LLM extractor (llm.py).
"""
import math
import re
import unicodedata
from datetime import date
from itertools import islice

from .ports import PORTS

PORT_FIELD_MAX = 65  # SWIFT format of 44E and 44F: 65x
LISTED_PORTS = {" ": PORTS, "": frozenset(p.replace(" ", "") for p in PORTS)}  # by what joins the words


def parse_swift_date(s):
    """YYMMDD -> date (SWIFT uses 2-digit years)."""
    s = s.strip()[:6]
    try:
        return date(2000 + int(s[:2]), int(s[2:4]), int(s[4:6]))
    except ValueError:
        raise ValueError(f"bad SWIFT date {s!r}: expected a real date as YYMMDD") from None


def parse_swift_amount(s):
    """'USD300000,00' -> ('USD', 300000.0). SWIFT uses a comma as decimal mark."""
    m = re.match(r"\s*([A-Z]{3})\s*([\d.,]+)", s)
    if not m:
        raise ValueError(f"bad 32B amount: {s!r}")
    amount = float(m.group(2).replace(",", "."))
    if not math.isfinite(amount):
        raise ValueError(f"bad 32B amount: {s[:40]!r}...")
    return m.group(1), amount


def mt700_tags(text):
    """Return {tag: value} for ':TAG:value' blocks, keeping multi-line values."""
    tags, cur = {}, None
    for line in text.splitlines():
        m = re.match(r"^:(\d{2}[A-Z]?):(.*)$", line.strip())
        if m:
            cur = m.group(1)
            tags[cur] = [m.group(2).strip()]
        elif cur and line.strip():
            tags[cur].append(line.strip())
    return {tag: "\n".join(lines) for tag, lines in tags.items()}


def split_items(block):
    """46A/47A list items start with '+' (SWIFT convention)."""
    items = re.split(r"(?m)^\s*\+", "\n" + block)
    return [" ".join(i.split()) for i in items if i.strip()]


DOC_KEYWORDS = [
    ("insurance", ["INSURANCE"]),
    ("bill_of_lading", ["BILL OF LADING", "BILLS OF LADING", "B/L"]),
    ("certificate_of_quality", ["CERTIFICATE OF QUALITY", "QUALITY CERTIFICATE", "CERTIFICATE OF ANALYSIS"]),
    ("certificate_of_weight", ["CERTIFICATE OF WEIGHT", "WEIGHT CERTIFICATE"]),
    ("packing_list", ["PACKING LIST"]),
    ("commercial_invoice", ["COMMERCIAL INVOICE", "INVOICE"]),
]

DOC_NAMES = {
    "commercial_invoice": "Commercial invoice",
    "bill_of_lading": "Bill of lading",
    "certificate_of_quality": "Certificate of quality",
    "certificate_of_weight": "Certificate of weight",
    "packing_list": "Packing list",
    "insurance": "Insurance certificate",
    "cover_letter": "Cover letter",
}

WORD_NUMS = {"ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4, "DUPLICATE": 2, "TRIPLICATE": 3}


def classify(text):
    """Kind whose keyword appears earliest ('INVOICE ... SHOWING B/L DATE' is an invoice)."""
    up = re.sub(r"\b(CERTIFICATE)S(?= OF\b)", r"\1", text.upper().replace("(S)", "S"))
    hits = [(up.find(w), i, kind) for i, (kind, words) in enumerate(DOC_KEYWORDS) for w in words if w in up]
    return min(hits)[2] if hits else None


def originals_required(item):
    """How many originals a 46A item asks for (None if it doesn't say)."""
    up = item.upper()
    m = re.search(r"FULL SET\s*\(?\s*(\d)\s*/\s*(\d)", up)
    if m:
        return int(m.group(2))
    m = re.search(r"\b(\d+|ONE|TWO|THREE|FOUR)\s+ORIGINALS?\b", up)
    if m:
        v = m.group(1)
        return int(v) if v.isdigit() else WORD_NUMS[v]
    m = re.search(r"\bIN (DUPLICATE|TRIPLICATE)\b", up)
    if m:
        return WORD_NUMS[m.group(1)]
    return None


ITEM_MAX, ITEMS_MAX = 100 * 65, 800  # SWIFT format of 46A and 47A: 100*65z, in one MT700 and up to seven MT701
INSURANCE_TYPE = r"(?:POLIC(?:Y|IES)|CERTIFICATES?|DECLARATIONS?)"
INSURANCE_TYPES = rf"{INSURANCE_TYPE}(?:(?: ?/ ?| OR | AND ){INSURANCE_TYPE})*"
DOC_PHRASE = {kind: re.compile("(?:" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")S?\b") for kind, words in DOC_KEYWORDS}
DOC_PHRASE["insurance"] = re.compile(rf"(?:\b{INSURANCE_TYPES} OF )?(?:MARINE )?INSURANCE\b(?: {INSURANCE_TYPES}\b)?")
DOC_NOUN = ("(?:" + "|".join(p.pattern for p in DOC_PHRASE.values()) +
            r"|\b(?:CERTIFICATE|LIST|BILL|CONTRACT|AGREEMENT|STATEMENT|DECLARATION|LETTER|REPORT|RECEIPT|NOTE|ADVICE|MANIFEST|WAYBILL)S?\b|\bPOLIC(?:Y|IES)\b)")

SIGN_WORD = re.compile(r"\b(?:(?:HAND|COUNTER|CO|PRE)[- ]?|UN)?SIGN(?:ED|S|ING|ATURES?|ATOR(?:Y|IES))?\b")
OTHER_PAPER = re.compile(rf"{DOC_NOUN}|\bCHARTER[- ]PART(?:Y|IES)\b|\bSCHEDULES?\b")
NO_SUBJECT = re.compile(r"\W*(?:AND|OR|WHICH|IT|THEY|THESE|BOTH|ALL|EACH|MUST|SHALL|SHOULD|TO|(?:\w+LY )?SIGNED)\b")
AGREEMENTS = r"(?:SALES |PURCHASE |SUPPLY )?(?:CONTRACT|AGREEMENT|ORDER|PRO-? ?FORMA|CHARTER[- ]PARTY(?! B))"
# Words that speak of a signature on something that is not presented under the credit, or of a correction.
NO_DEMAND = re.compile(rf"\b(?:PER|UNDER|OF|TO|WITH|IN|ON|AGAINST|THE|INCORPORATING|SHOWING|QUOTING|MENTIONING|STATING|INDICATING) (?:THE |AN? )?SIGNED {AGREEMENTS}\b"
                       r"|\b(?:CONTRACT|AGREEMENT|ORDER)(?:(?: NO\.?)? \S*\d\S*)?(?: WAS| IS)? SIGNED (?=ON |BETWEEN )"
                       r"|\b(?:CORRECTION|ALTERATION)S?\b(?:, IF ANY,)?(?:(?!\b(?:NOT|EVERY|EACH|ALL)\b)[^.;,]){0,80}?\b(?:SIGNED|SIGNATURES?)\b"
                       r"|\bAGAINST SIGNATURES?\b(?! OF)|\bPHOTOCOP(?:Y|IES) OF SIGNED \w+ (?:IS |ARE |WILL )?NOT\b"
                       r"|\bSCHEDULES?(?: (?!INVOICE|LIST|BILL|CERTIFICATE|POLICY|DOCUMENT)\w+){0,4} SIGNED\b")
UNCONDITIONAL = r"(?:(?!\b(?:NOT|ONLY|IF|UNLESS|EXCEPT|BUT|MUST|SHALL|SHOULD|REQUIRED)\b)[^,.;])"
ALLOWED = r"(?:ACCEPTABLE|ACCEPTED|ALLOWED|PERMITTED)\b(?! (?:ONLY|IF|UNLESS|EXCEPT|PROVIDED)\b)"
PERMISSION = re.compile(rf"(?<!\bNO )\b(?:FACSIMILE|STAMPED|ELECTRONIC|DIGITAL|SCANNED|PRE-?PRINTED|PRINTED) SIGNATURES?\b{UNCONDITIONAL}{{0,60}} {ALLOWED}"
                        rf"|\bSIGNATURES?(?: ON (?:THE |ALL )?\w+)? (?:MAY|CAN) BE\b{UNCONDITIONAL}{{0,80}}(?=[.;,]|$)"
                        rf"|\bAGAINST (?:AN? )?SIGNED (?:TRUST )?RECEIPT\b|\bSIGNED (?:TRUST RECEIPT|WAIVER)\b|\bSIGNED BY (?:RUBBER )?STAMP (?:IS |ARE )?{ALLOWED}")
WAIVER = re.compile(r"\b(?:NEED NOT(?: TO)?|NOT NEED TO|NOT REQUIRED TO) BE (?:\w+ )?SIGNED\b"
                    r"|\bSIGNATURES? (?:IS |ARE )?NOT (?:REQUIRED|NECESSARY|NEEDED)\b|\bNO SIGNATURES? (?:IS |ARE )?(?:REQUIRED|NECESSARY|NEEDED)\b"
                    r"|(?<!\bNO )\bUNSIGNED\b(?:(?!NOT\b)[^.;]){0,60}? (?:ACCEPTABLE|ACCEPTED|ALLOWED|PERMITTED)\b")
OTHER_SUBJECT = re.compile(rf"{DOC_NOUN}|\b(?:THAT|STATING|CERTIFYING|CONFIRMING|COP(?:Y|IES) OF)\b")
NEGATION = re.compile(r"\b(?:NOT|UNLESS|EXCEPT|IF|UNSIGNED)\b"
                      r"|(?<!CONTRACT )(?<!CREDIT )(?<!L/C )(?<!LC )(?<!B/L )(?<!ORDER )(?<!# )\bNO (?!(?:AND|OR|OF|ON)\b|\S*\d)(?=[A-Z])")
EXCEPTION = re.compile(r"\b(?:UNLESS|EXCEPT|IF)\b")
SIGNS_ANOTHER = re.compile(rf"(?: AND \w+ED\b)?(?: (?!(?:BY|FOR|IN|ON|AT|AND|OR|AS|WITH|TO|BUT|PLUS|\w+ING)\b)[^ ,.;#]+){{0,3}} {DOC_NOUN}")
SENTENCE_END = re.compile(r"(?<!\bNO)(?<!\bNOS)[.;](?:\s|$)")
MODAL = re.compile(r"\b(?:MUST|SHALL|SHOULD|(?:(?:IS|ARE|HAS|HAVE) )?TO)(?: ALL| BOTH| EACH)? (?:BE|BEAR|CARRY)\b")
MUST_SIGN = re.compile(r"\W*(?:THE )?(?:BENEFICIARY|SELLER|SHIPPER|ISSUER)S? (?:MUST|SHALL|SHOULD|HAS TO|IS TO|TO) (?:\w+LY )?SIGN\b(?: AND (?:STAMP|DATE)\b)?")
EVERY, DOCUMENTS = re.compile(r"\b(?:ALL|EACH|EVERY)\b"), re.compile(r"\bDOCUMENTS?\b")
CONTENT_OF_ANOTHER = re.compile(r"\b(?:CERTIFICATE|STATEMENT|DECLARATION|LETTER)S?\b[^.;]{0,80}?\b(?:STATING|CERTIFYING|CONFIRMING|THAT)\b")
SUBJECT_FILLER = re.compile(r"\b(?:ALL|EACH|EVERY|BOTH|OF|THE|AND|INCLUDING|REQUIRED|PRESENTED|SHIPPING|ORIGINALS?|DOCUMENTS?)\b|[ ,&/]")
DOCUMENT_FILLER = re.compile(r"\b(?:BENEFICIARY'S|SELLER'S|PROVISIONAL|FINAL|OCEAN|CLEAN|POLICY|CERTIFICATE)\b")
JOINED = re.compile(r",? ?(?:(?:AND/OR|AND|&|/|PLUS|AS WELL AS) ?|, ?)(?:[A-Z']+ ){0,3}")
CERTIFIES = r"(?:QUALITY|WEIGHT|ANALYSIS|ASSAY|QUANTITY|ORIGIN|INSPECTION|INSURANCE|MOISTURE|SAMPLING|FUMIGATION)"
JOIN = r"(?: ?, ?AND |, ?| AND/OR | AND | OR | ?& ?| ?/ ?)"
CERTIFICATE_LIST = re.compile(rf"\bCERTIFICATES? OF {CERTIFIES}\b(?:{JOIN}(?:OF )?{CERTIFIES}\b(?! CERT))*|\b{CERTIFIES}(?:{JOIN}{CERTIFIES})+ CERTIFICATES?\b")
MENTIONS = re.compile(r"\b(?:SHOWING|BASED ON|STATING|INDICATING|EVIDENCING|MENTIONING|QUOTING|BEARING|REFERRING|AS PER|CERTIFYING|CONFIRMING|THAT)\b")
ANY_CERTIFICATE = re.compile(rf"\bCERTIFICATES\b(?! OF {CERTIFIES})|\b(?:THE|EACH|EVERY|ANY) CERTIFICATE\b(?! OF)")


def one_name_each(text):
    """"CERTIFICATES OF QUALITY AND WEIGHT" -> "CERTIFICATE OF QUALITY", and the kinds that name stands for."""
    stands_for = {}

    def first(m):
        named = [(head, classify(f"CERTIFICATE OF {head}")) for head in re.findall(CERTIFIES, m.group(0))]
        head, kind = next(((h, k) for h, k in named if k), named[0])
        if kind:
            stands_for.setdefault(kind, set()).update(k or "other" for _, k in named)
        return f"CERTIFICATE OF {head}"
    text = re.sub(r"\bPACKING ?(?:AND|&|/) ?WEIGHT LIST|\bWEIGHT ?(?:AND|&|/) ?PACKING LIST", "PACKING LIST", text.replace("(S)", "S"))
    return CERTIFICATE_LIST.sub(first, text), stands_for


def kinds_named(text):
    """The documents a text names -> kinds; None when it speaks of the documents in general."""
    kinds = {k for k, phrase in DOC_PHRASE.items() if phrase.search(text)}
    if ANY_CERTIFICATE.search(DOC_PHRASE["insurance"].sub(" ", text)):
        kinds |= {"certificate_of_quality", "certificate_of_weight", "insurance"}
    return kinds | ({None} if DOCUMENTS.search(text) else set())


def asked_in_46a(text):
    """The kinds whose own signature a 46A item clearly asks for: not the ones it only mentions."""
    found = sorted((m.start(), -m.end(), k) for k, phrase in DOC_PHRASE.items() for m in phrase.finditer(text))
    if not found:
        return set()
    lead = text[:found[0][0]]
    if OTHER_SUBJECT.search(lead.replace("COPIES OF", "") if "ORIGINAL" in lead else lead):
        return set()
    listed, end = [found[0]], -found[0][1]
    for start, stop, kind in found[1:]:
        if start >= end:
            if not JOINED.fullmatch(text, end, start):
                break
            listed.append((start, stop, kind))
            end = -stop
    masked = text[:found[0][0]] + "".join(c if not any(s <= n < -e for s, e, _ in listed) else "#" for n, c in enumerate(text[found[0][0]:end], found[0][0])) + text[end:]
    other = OTHER_SUBJECT.search(masked, end)
    sure = set()
    for sign in SIGN_WORD.finditer(masked, 0, other.start() if other else len(masked)):
        before = re.split(r"[,.;]", masked[max(0, sign.start() - 150):sign.start()])[-1]
        after = masked[sign.end():sign.end() + 150]
        if (NEGATION.search(before + sign.group(0) + re.split(r"[,.;]", after)[0]) or EXCEPTION.search(re.split(r"[.;]", after)[0])
                or SIGNS_ANOTHER.match(masked, sign.end())):
            continue
        sure |= {k for _, _, k in listed} if sign.start() >= end else {next(k for s, _, k in listed if s >= sign.start())}
    return sure


def names_every_document(text):
    every = EVERY.search(text)
    return bool(every and DOCUMENTS.search(text, every.end())) or not SUBJECT_FILLER.sub("", text) and bool(DOCUMENTS.search(text))


def asked_in_47a(sentence):
    """The kinds whose signature a 47A sentence clearly asks for; None for every document."""
    act = MUST_SIGN.match(sentence)
    modal = MODAL.search(sentence)
    if act:
        subject, rest = sentence[act.end():], ""
    elif modal:
        subject, rest = sentence[:modal.start()], sentence[modal.end():]
    else:
        return set()
    sign = SIGN_WORD.search(rest)
    every = names_every_document(subject)
    kinds = kinds_named(subject)
    left = re.sub(DOC_NOUN, "", subject)
    left = SUBJECT_FILLER.sub("", left if every else DOCUMENT_FILLER.sub("", left)).strip(". ")
    if not (every or kinds and None not in kinds) or left or NEGATION.search(sentence):
        return set()
    if not act and (not sign or re.search(rf"{DOC_NOUN}|\b(?:BY|WITH|THAT|OF)\b", rest[:sign.start()]) or SIGNS_ANOTHER.match(rest, sign.end())
                    or re.match(r" (?:OF|FROM)\b", rest[sign.end():]) and "SIGNATURE" in sign.group(0)):
        return set()
    if every:
        return {None}
    return kinds - ({"insurance"} if not DOC_PHRASE["insurance"].search(subject) else set())


def may_ask_in_46a(text):
    """Every document whose signature a 46A item may ask for: those it lists, not those it only mentions ("SHOWING B/L DATE"), and any next to "signed"."""
    cut = MENTIONS.search(text)
    kinds = kinds_named(text[:cut.start()] if cut else text) - {None}
    kinds |= {k for k, phrase in DOC_PHRASE.items() if re.search(rf"\bSIGNED (?:[^ ,.;]+ ){{0,3}}{phrase.pattern}", text)}
    return kinds or {"other"}


def may_cover(sentence, item):
    """Every document a sentence with a signature word may mean. "other": something this tool does not know as a document it checks."""
    content = CONTENT_OF_ANOTHER.search(sentence)
    kinds = kinds_named(sentence[:content.end()] if content else sentence)
    if kinds:
        return kinds
    # A sentence that names none may go on about the ones its item named, and has to when it has no subject of its own (cut at "LTD.").
    earlier = kinds_named(item.replace(sentence, " "))
    return earlier | (set() if NO_SUBJECT.match(sentence) and earlier else {"other"})


def signature_clauses(tags):
    """Every mention of a signature in 46A and 47A that may be a demand -> the kind it covers and whether it clearly asks.
    kind None: every document. kind "other": something this tool does not know as a document it checks."""
    out, waived = [], set()
    for field in ("46A", "47A"):
        for item in split_items(tags.get(field, ""))[:ITEMS_MAX]:
            whole, stands_for = one_name_each(item.upper()[:ITEM_MAX])
            for sentence in [whole] if field == "46A" else SENTENCE_END.split(whole):
                text = sentence if field == "46A" and not kinds_named(whole) else PERMISSION.sub(" ", NO_DEMAND.sub(" ", sentence))
                asked = WAIVER.sub(" ", text)
                if asked != text:
                    waived |= {classify(whole)} if field == "46A" else kinds_named(sentence.replace("OTHER DOCUMENTS", ""))
                if not SIGN_WORD.search(asked):
                    continue
                if field == "46A":
                    sure = asked_in_46a(asked)
                    maybe = may_ask_in_46a(asked) if len(SIGN_WORD.findall(asked)) > 1 or not sure else listed_with(asked, sure)
                else:
                    sure = asked_in_47a(asked)
                    maybe = may_cover(asked, whole)
                adds_nothing = not sure and not OTHER_PAPER.search(asked) and not kinds_named(asked) and any(c["text"] == item for c in out)
                if None in sure or adds_nothing or sure and maybe == {"other"}:
                    maybe = set()
                for kinds, certain in ((sure, True), (maybe - sure, False)):
                    for kind in sorted({k for named in kinds for k in stands_for.get(named, {named})}, key=str):
                        out.append({"field": field, "kind": kind, "certain": certain, "text": item})
    for clause in out:
        if clause["kind"] in waived or (waived and (None in waived or clause["kind"] is None)):
            clause["certain"] = False
    return out


def listed_with(text, sure):
    """The documents that stand in one list with those a 46A item asks to be signed: "SIGNED INVOICE AND PACKING LIST"."""
    found = sorted((m.start(), m.end(), k) for k, phrase in DOC_PHRASE.items() for m in phrase.finditer(text))
    out = set()
    for (_, end, one), (start, _, other) in zip(found, found[1:]):
        if (one in sure or one in out) and JOINED.fullmatch(text, end, start):
            out.add(other)
    return out - sure


PARSED_TAGS = ("20", "31C", "31D", "32B", "39A", "43P", "43T", "44C", "44E", "44F", "48")


def parse_mt700(text):
    """MT700 text -> credit fields. A blank date tag counts as absent."""
    t = {tag: value for tag, value in mt700_tags(text).items() if value or tag not in ("31C", "31D", "44C")}
    missing = [tag for tag in ("20", "31D", "32B", "45A", "46A") if tag not in t]
    if missing:
        raise ValueError(f"not a readable MT700: missing field(s) {', '.join(missing)}")
    seen = {}
    for tag, value in re.findall(r"(?m)^\s*:(\d{2}[A-Z]?):(.*)$", text):
        seen.setdefault(tag, set()).add(value.strip())
    dups = sorted(tag for tag in PARSED_TAGS if len(seen.get(tag, ())) > 1)
    if dups:
        raise ValueError(f"not a readable MT700: field(s) {', '.join(dups)} appear more than once")
    currency, amount = parse_swift_amount(t["32B"])
    tol = (0.0, 0.0)
    if "39A" in t:
        m = re.fullmatch(r"\s*(\d{1,2})\s*/\s*(\d{1,2})\s*", t["39A"])  # SWIFT 39A is n2/n2
        if not m:
            raise ValueError(f"bad 39A tolerance {t['39A']!r}: expected plus/minus percent, e.g. 10/10")
        tol = (float(m.group(1)) / 100, float(m.group(2)) / 100)
    expiry = t["31D"].split() or [""]
    required = {}
    for item in split_items(t.get("46A", "")):
        kind = classify(item)
        if kind:
            required[kind] = {"text": item, "originals": originals_required(item)}
    goods = t.get("45A", "")
    goods_lines = [l.strip() for l in goods.splitlines() if l.strip()]
    period = re.search(r"(\d+)\s*DAYS", t.get("48", "").upper())
    presentation_days = int(period.group(1)) if period else 21  # UCP 14(c) default
    if presentation_days > 999:  # SWIFT 48 is 3n
        raise ValueError(f"bad 48 presentation period {t['48'][:40]!r}: expected at most 999 days")
    qty = re.search(r"([\d.,]+)\s*(WMT|DMT|MT)\b.*?(\d+)\s*(?:PCT|%)", goods.upper().replace("\n", " "))
    qty_val = parse_number(qty.group(1)) if qty else None
    return {
        "lc_number": t.get("20", "").strip(),
        "issue_date": parse_swift_date(t["31C"]) if "31C" in t else None,
        "rules": t.get("40E", "").strip(),
        "expiry_date": parse_swift_date(expiry[0]),
        "expiry_place": " ".join(expiry[1:]),
        "applicant": t.get("50", "").splitlines()[0] if t.get("50") else "",
        "beneficiary": t.get("59", "").splitlines()[0] if t.get("59") else "",
        "currency": currency,
        "amount": amount,
        "tolerance": tol,
        "partial_shipments": t.get("43P", "").strip().upper(),
        "transhipment": t.get("43T", "").strip().upper(),
        "port_of_loading": t.get("44E", "").strip(),
        "port_of_discharge": t.get("44F", "").strip(),
        "latest_shipment": parse_swift_date(t["44C"]) if "44C" in t else None,
        "goods": goods,
        "goods_core": goods_lines[0].lstrip("+").strip() if goods_lines else "",
        "incoterm": next((w for w in ("CIF", "CIP", "FOB", "CFR", "FCA") if re.search(rf"\b{w}\b", goods.upper())), None),
        "quantity": qty_val,
        "quantity_unit": qty.group(2) if qty_val is not None and qty else None,
        "quantity_tol": float(qty.group(3)) / 100 if qty_val is not None and qty else None,
        "required_docs": required,
        "conditions": split_items(t.get("47A", "")),
        "signature_clauses": signature_clauses(t),
        "presentation_days": presentation_days,
    }

FIELD_LABELS = {
    "number": ["invoice no", "b/l no", "bill of lading no", "certificate no", "policy no", "packing list no", "reference"],
    "date": ["date", "date of issue", "issue date", "invoice date"],
    "issuer": ["issuer", "issued by", "seller", "shipper", "carrier", "insurer", "inspection company"],
    "made_out_to": ["buyer", "made out to", "invoicee", "bill to"],
    "lc_number": ["l/c no", "lc no", "documentary credit no", "credit number"],
    "description": ["description of goods", "description", "commodity", "goods"],
    "currency": ["currency"],
    "gross_value": ["gross provisional value", "gross value", "total value"],
    "amount": ["amount payable", "amount claimed", "amount due", "invoice amount"],
    "quantity_wmt": ["net wet weight", "quantity (wmt)", "quantity"],
    "quantity_dmt": ["net dry weight", "quantity (dmt)", "dry metric tonnes"],
    "gross_weight_kg": ["gross weight (kg)", "gross weight"],
    "incoterm": ["incoterm", "delivery terms", "terms of delivery"],
    "on_board_date": ["shipped on board date", "on board date", "laden on board"],
    "port_of_loading": ["port of loading"],
    "port_of_discharge": ["port of discharge"],
    "transhipment_port": ["port of transhipment", "transhipment"],
    "vessel": ["vessel", "ocean vessel"],
    "consignee": ["consignee"],
    "freight": ["freight"],
    "containers": ["container nos", "container numbers", "containers"],
    "originals": ["originals", "number of originals", "no. of original b/l"],
    "insured_amount": ["insured amount", "sum insured", "amount insured"],
    "insured_currency": ["insured currency"],
    "endorsement": ["endorsement", "endorsed"],
    "cover": ["conditions", "clauses", "cover"],
    "presentation_date": ["presentation date", "date of presentation"],
    "seals": ["seal nos", "seal numbers", "seal no", "seals"],
    "marks": ["marks", "shipping marks", "marks and numbers"],
    "packages": ["number of packages", "total packages", "total bags", "bags", "packages"],
    "notify": ["notify party", "notify"],
    "moisture": ["moisture", "moisture content"],
    "price": ["provisional price", "unit price", "price"],
    "contract_number": ["contract no", "contract number"],
}

NUMBER_FIELDS = ("gross_value", "amount", "quantity_wmt", "quantity_dmt", "gross_weight_kg", "insured_amount",
                 "originals", "packages", "moisture", "price")
DATE_FIELDS = ("date", "on_board_date", "presentation_date")

TITLE_KINDS = [("cover_letter", ["COVER LETTER", "PRESENTATION OF DOCUMENTS"])] + DOC_KEYWORDS
COVER_NOTE = re.compile(r"\bCOVER[- ]?NOTES?\b")
COVERING_LETTER = re.compile(r"\b(?:ENCLOSE|ENCLOSED|ENCLOSING|WE PRESENT|DEAR|PRESENTATION DATE)\b")


def doc_kind(text):
    """Classify a presented document by its first few non-empty lines (its title)."""
    head = "\n".join([l for l in text.splitlines() if l.strip()][:3]).upper()
    hits = [(head.find(w), i, kind) for i, (kind, words) in enumerate(TITLE_KINDS) for w in words if w in head]
    if hits:
        return min(hits)[2]
    if COVER_NOTE.search(head) and re.search(r"INSUR|ASSURED|UNDERWRIT", text.upper()) and not COVERING_LETTER.search(text.upper()):
        return "insurance"
    return None


TITLE_TYPES = {"cover note": COVER_NOTE, "policy": re.compile(r"\bPOLIC(?:Y|IES)\b"), "certificate": re.compile(r"\bCERTIFICATES?\b"),
               "declaration": re.compile(r"\bDECLARATIONS?\b"), "binder": re.compile(r"\bBINDERS?\b")}
TITLE_LINES, TITLE_WORDS = 10, 15
REFERS_ELSEWHERE = re.compile(r"\b(?:UNDER|REPLAC\w*|SUPERSED\w*|PURSUANT|SUBJECT|PENDING|PER|NOT|LIEU)\b")
PROSE = re.compile(r"^(?:THIS|WE|THE|IT|IN)\b|\b(?:IS|ARE|HAS|HAVE|WILL|HEREBY)\b")


def upright(line):
    """One line with single spaces and no typographic ligatures (PDF text writes "Certi\ufb01cate")."""
    return " ".join(unicodedata.normalize("NFKC", line).split())


def read_insurance_type(text):
    """The types of insurance document the title names, and the title. Labels, prose and references to other documents do not count."""
    lines = [line for line in map(upright, text.splitlines()) if line][:TITLE_LINES]
    titles = [line for line in lines if ":" not in line and len(line.split()) <= TITLE_WORDS and not PROSE.search(line.upper())]
    labelled = [line for line in lines if ":" in line and re.search(r"INSURANCE|MARINE", line.upper())]
    for candidates in (titles, labelled):
        named = " ".join(REFERS_ELSEWHERE.split(line.upper())[0] for line in candidates)
        types = {t for t, pattern in TITLE_TYPES.items() if pattern.search(named)}
        if types:
            return types, next((line for line in candidates if any(TITLE_TYPES[t].search(line.upper()) for t in types)), " ".join(candidates))
    title = next((line for line in titles if re.search(r"INSUR|MARINE", line.upper())), "")
    if not title and (numbered := next((line for line in lines[:3] if COVER_NOTE.match(line.upper())), "")):
        return {"cover note"}, numbered
    return set(), title


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
SIGN_MARKS_MAX = 2000
SIGN_MARK = re.compile(r"\b(UNSIGNED|(?:(?:COUNTER|HAND)[- ]?)?SIGNED|SGD\b\.?|SIGNATURES?|SIGNATORY|STAMP(?:ED)?)(?!\w)(?! DUT)")
SURELY_SIGNED = re.compile(r"\b(?:DIGITALLY|ELECTRONICALLY) SIGNED BY\W{0,5}[^\W_]|\bDOCUSIGNED BY|\( ?(?:SIGNED|SGD\.?) ?\)|(?:^| )/S/ ?[^\W_]")
SIGNED_ANOTHER_WAY = re.compile(r"\b(?:NO|WITHOUT(?: A)?) SIGNATURE\b|\bSIGNATURES? (?:IS |ARE )?NOT (?:REQUIRED|NECESSARY|NEEDED)\b"
                                r"|\bELECTRONICALLY (?:AUTHENTICATED|GENERATED|ISSUED)\b")
CONDITION = re.compile(r"\b(?:(?:UNLESS|UNTIL|IF|WHEN)|(?:TO|MUST|SHALL|SHOULD|MAY|CAN|WILL)(?: NOT)? BE)(?: [^ .:;,]+){0,3} $")
AGREEMENT = r"(?:CONTRACT|AGREEMENT|ORDER|PRO-? ?FORMA|CHARTER[- ]PARTY)"
SIGNED_AGREEMENT = re.compile(rf"\b{AGREEMENT}\b[^:;]{{0,50}}$")
SIGNS_AGREEMENT = re.compile(rf"(?: [^ :]+){{0,2}} {AGREEMENT}\b")
SIGNS_PAPER = re.compile(r" OFF\b|(?: AND \w+ED\b)?(?: (?!(?:BY|FOR|ON|AT|IN|AND|THIS)\b)[^ :]+){0,3} (?:INVOICE|CERTIFICATE|ORIGINAL|COPY|COPIES|BILL|LIST|DOCUMENT|SET|POLICY)S?\b| IN (?:[^ ]+ )?(?:ORIGINALS?|COPIES|DUPLICATE|TRIPLICATE)\b")
OTHER_PARTY = r"(?:BUYER|APPLICANT|CONSIGNEE|RECEIVER|IMPORTER|OPENER|ASSURED|INSURED)"
OTHER_PARTY_BEFORE = re.compile(rf"\b{OTHER_PARTY}(?:'?S)? $")
OTHER_PARTY_AFTER = re.compile(rf" (?:BY|FOR|OF)(?: AND ON BEHALF OF)?:?(?: THE)? {OTHER_PARTY}\b")
STATES_SIGNING = re.compile(r"(?:^|[:|/,;)-] ?|\b(?:IS|WAS|BEEN|DULY|MANUALLY|AND) )$")
HOW_SIGNED = re.compile(r"(?:\b(?:IS|WAS|HAS|HAVE|ARE|BEEN|DULY|\w+LY|AND|HAND) )+$")
SIGNER_LEAD = re.compile(r"(?: AND (?:STAMPED|DATED|SEALED)\b)?(?:[ :,]*\b(FOR AND ON BEHALF OF|ON BEHALF OF|FOR|BY|AT|ON|IN|THIS)\b){0,3}[ :,]*")
SIGNATURE_LABEL = re.compile(r"[^:_.]{0,60}:")
RULE, RULED_LINE = re.compile(r"[_.\-= ]{3,}"), re.compile(r"[_. ]{5,}")
WRITTEN_DATE = re.compile(rf"\b\d{{1,2}} (?:{'|'.join(MONTHS).upper()})[A-Z]*\b")
NEXT_LABEL = re.compile(r"\b(DATED?|NAME|TITLE|PLACE|POSITION|DESIGNATION|STAMP|SEAL|CAPACITY) ?:")
CAPTION = re.compile(r"\b(?:AUTHORI[SZ]ED (?:SIGNATOR(?:Y|IES)|SIGNATURE|OFFICER|REPRESENTATIVE)|SIGNATORY|SIGNATURE)\b")
NOTHING = re.compile(r"(?:(?:NONE|N/A|NOT|NO|MISSING|PENDING|AWAITING|ABSENT|UNSIGNED|TO BE|TO FOLLOW|TB[AC])\b|(?:NIL|BLANK)\W*$)")
NOT_SETTLED = re.compile(r"(?:(?:COMPANY |OFFICIAL )?(?:STAMP|SEAL)|YES)\W*$|(?:SEE|ON FILE|AS PER)\b")
FOOT_LINES = 8
SIGNER_LABEL = re.compile(r"(?:BY|NAME|AUTHORI[SZ]ED BY|(?:[^\W\d_]+ )?(?:DIRECTOR|MANAGER)) ?: ?[^\W\d_]")
NAME_FILLER = {"&", "-", "/", "van", "der", "den", "de", "da", "do", "dos", "di", "du", "del", "la", "von", "bin", "al", "y", "e"}
SIGNS_FOR = r"(?:(?:FOR|AND|ON BEHALF OF|P P|PP|PER PRO|PER|BY) )+"
JOB = re.compile(r"\b(?:DIRECTOR|MANAGER|OFFICER|SECRETARY|PRESIDENT|EXECUTIVE|REPRESENTATIVE|NAME|TITLE)\b")
NOT_IN_A_NAME = set("""A ABOVE AGENT AN AND APPLICANT AS AT ATTACHED AUTHORISED AUTHORIZED BE BEEN BELOW BENEFICIARY BY BUYER CAPACITY CARRIER COMPANY COPY DATE DATED
    DIRECTOR DOCUMENT DUE DULY ELECTRONICALLY EXECUTIVE EXPORT FILE FOLLOW FOR FROM HAND HAS HERE IF IN IS IT LATER MANAGER MANAGING MANUALLY MASTER MISSING NAME NO NOT
    OF OFFICE OFFICER ON OR ORIGINAL ORIGINALS PAGE PARTY PENDING PLACE PLEASE POSITION PRESIDENT REFER REPRESENTATIVE REQUIRED SALES SEAL SECRETARY SEE SELLER SHIPPER
    SIGN SIGNATORY SIGNATURE SIGNATURES SIGNED SIGNING STAMP STAMPED THE THIS TITLE TO UNSIGNED WAS WILL WITH WITHOUT YES YET""".split()) | {m.upper() for m in MONTHS}
SEAL = re.compile(r"[\[(] ?(?:L\.? ?S\.?|SEAL) ?[\])]|\b(?:COMPANY|CORPORATE|OFFICIAL|COMMON) SEAL\b|\bSEAL OF\b")
OTHER_LANGUAGE = re.compile(r"\b(?:FIRMA(?:DO|DA|TO)?|ASSINA\w+|SIGNÉE?|SIGNATAIRE|UNTERSCHRIFT|GEZEICHNET|GETEKEND)\b|[签簽署]")
OWN_WORDS = {kind: {w for phrase in phrases for w in re.findall(r"[A-Z/]+", phrase)} for kind, phrases in DOC_KEYWORDS}
OWN_WORDS["insurance"] |= {"POLICY", "POLICIE", "CERTIFICATE", "DECLARATION"}
NOT_A_NAME = re.compile(r"\b(?:SIGN\w*|PAGE|END|COPY|COPIES|ORIGINALS?|DATED?|STAMP|SEAL|UNSIGNED)\b|:|[_=]{3}")


def is_name(line):
    return bool(re.match(r"[^\W\d_]", line)) and len(re.findall(r"[^\W\d_]", line)) > 1 and len(line.split()) <= 8 and not NOT_A_NAME.search(CAPTION.sub(":", line))


def names_someone(line):
    """Whether a line holds only the name of a person or a company, or a label with one."""
    words = line.split()
    named = 2 <= len(words) <= 8 and all(w.lstrip("(&")[:1].isupper() or w in NAME_FILLER for w in words[1:]) and (
        words[0].lstrip("(")[:1].isupper() or words[0] in ("for", "by"))
    return bool(named and re.search(r"[^\W\d_]{2}", line) and is_name(line.upper()) or SIGNER_LABEL.match(line.upper()))


def holds_a_name(text):
    """Whether a text holds what looks like the name of a person or a company: two capitalised words in a row that are no title or
    instruction, or one after "by" or "for". A place or a date after "signed" counts too."""
    if re.search(r"\bSIGNED (?:AT|ON|IN|THIS)\b.*\d", text.upper()):
        return True
    run, said_by = 0, False
    for word in re.findall(r"[^\s,;:/|()\[\]]+", text):
        if word in NAME_FILLER and run:
            continue
        known = word.upper() if re.fullmatch(r"\w\.", word) else word.upper().strip(".")
        run = run + 1 if word[:1].isupper() and known not in NOT_IN_A_NAME else 0
        if run > 1 or run and (said_by or re.match(r"[A-Z]\.\s?[A-Z][^\W\d_]+", word)):
            return True
        said_by = known in ("BY", "FOR")
    return False


def signs_for(line, parties, lower_half):
    """Whether a line is where someone signs for the party that issues the document: "For X", "J. Smith, for X", or X alone low on the page."""
    said = norm(line)
    if re.match(r"FOR (?:AND )?ON BEHALF OF\b", said):
        return True
    lead = re.match(SIGNS_FOR, said)
    who = said[lead.end():] if lead else said
    for party in parties:
        if who == party and (lead or lower_half) or f" FOR {party}" in said:
            return True
        if lead and (who.startswith(party) or party.startswith(who) and len(who.split()) > 1):
            return True
    return False


def signs_what(before, kind):
    """What the words before "signed" say was signed: "this" document (or nothing is said), "another" one, or "unclear"."""
    sentence = re.split(r"(?<!\bNO)[.;|] ", before)[-1]
    subject = HOW_SIGNED.sub("", sentence)
    nouns = list(re.finditer(DOC_NOUN, sentence))
    if nouns:
        last = nouns[-1]
        noun, words = last.group(0), {w.rstrip("S") for w in re.findall(r"[A-Z/]+", last.group(0))}
        own = (re.search(r"\bTHIS (?:\S+ )?$", sentence[:last.start()]) or kind in DOC_PHRASE and DOC_PHRASE[kind].search(noun)
               or classify(noun) is None and words <= OWN_WORDS.get(kind, set()))
        if not own:
            return "another" if re.fullmatch(r"(?: [^ ,:]+){0,4} ", sentence[last.end():]) else "unclear"
        return "this"
    return "this" if not subject or not re.search(r"\w $", subject) or re.search(r"\b(?:THIS|DOCUMENT|CERTIFIED|STAMPED|SEALED|DATED|ISSUED|EXECUTED|PREPARED|APPROVED|AUTHORI[SZ]ED|CORRECT|TRUE)\b[^,:]*$", subject) else "unclear"


def signature_value(value, below, lead="", ruled=False):
    """What stands where the signature goes: "signed", "blank" or "unclear"."""
    text = re.sub(r"^[\W_]+", "", value)
    on_a_rule = bool(RULE.match(value.strip()))
    ruled = ruled or on_a_rule
    label = NEXT_LABEL.search(text)
    named = bool(label and label.group(1) == "NAME" and re.search(r"[^\W_]", text[label.end():]))
    head = text[:label.start()] if label else text
    if NOTHING.match(head):
        return "blank"
    written = WRITTEN_DATE.sub("0", CAPTION.sub("", head))
    if re.search(r"[^\W\d_]", written):
        return "unclear" if on_a_rule or NOT_SETTLED.match(written) else "signed"
    if re.search(r"\d", written):
        return "signed" if lead in ("AT", "ON", "IN", "THIS") else "unclear"
    if is_name(below) and lead and not ruled:
        return "signed"
    if named or is_name(below) or re.match(r"NAME ?: ?[^\W_]", below) or (head and not ruled) or re.search(r"[^\w\s.,:;()\[\]/|*=…–—-]", value):
        return "unclear"
    return "blank"


def signature_mark(up, mark, below, ruled_above, ruled_below, kind=None, above=""):
    """One mention of a signature or stamp -> "signed", "blank", "unclear", "hint" (weaker than a blank line) or None (no evidence)."""
    word = mark.group(1)
    before, rest = up[max(0, mark.start() - 80):mark.start()], up[mark.end():mark.end() + 200]
    before = before or above
    if CONDITION.search(before):
        return None
    if word == "UNSIGNED" or re.search(r"\bNOT (?:YET )?(?:BEEN )?(?:YET )?$", before):
        return None if word.startswith("STAMP") or re.match(r" (?:[^ ]+ ){1,3}(?:NOT|INVALID|VOID)\b", rest) else "blank"
    if word == "SIGNATORY":
        return "hint"
    if word.startswith("STAMP"):
        if word == "STAMPED":
            return "unclear"
        return ("unclear" if signature_value(rest.split(":", 1)[1], "") == "signed" else None) if rest.lstrip().startswith(":") else "hint"
    other_party = OTHER_PARTY_BEFORE.search(before) or OTHER_PARTY_AFTER.match(rest)
    if word.startswith("SIGNATURE"):
        label = SIGNATURE_LABEL.match(rest)
        if label:
            value = signature_value(rest[label.end():], below, ruled=ruled_below)
        elif RULE.match(rest):
            value = signature_value(rest, below)
        elif ruled_above or ruled_below:
            value = signature_value("", below, ruled=True)
        else:
            return "hint"
        if value == "signed" and re.search(r"\bPLACE\b", before):
            value = "unclear"
    else:
        if SIGNED_AGREEMENT.search(before) or SIGNS_AGREEMENT.match(rest):
            return None
        if SIGNS_PAPER.match(rest):
            return "hint"
        what = "this" if rest.lstrip().startswith(":") else signs_what(before, kind)
        if what == "another":
            return None
        lead = SIGNER_LEAD.match(rest)
        assert lead
        if up in ("SIGNED", "SGD", "SGD.") and not (ruled_above or ruled_below) and names_someone(below.title()) and not JOB.search(below):
            return "signed"
        if not (lead.group(1) or ":" in lead.group(0) or STATES_SIGNING.search(before)):
            return "hint"
        if not (rest.strip() or ruled_above or ruled_below):
            return "hint"
        value = signature_value(rest[lead.end():], below, lead.group(1) or "", ruled_below)
        if what == "unclear" and value == "signed":
            return "hint"
    if other_party:
        return "hint" if value == "signed" else None
    return value


def read_signature(text, kind=None, issuers=()):
    """What a document's text shows: "signed", "absent" or "unclear", and the lines that say so. issuers: the names of the party that issues it."""
    parties = [p for p in (norm(name.split(",", 1)[0]) for name in issuers if name) if len(p) > 3]
    lines = [line for line in map(upright, text.splitlines()) if line]
    seen, left = {}, SIGN_MARKS_MAX
    for i, line in enumerate(lines):
        up, ruled_above = line.upper(), i > 0 and bool(RULED_LINE.fullmatch(lines[i - 1]))
        ruled_below = i + 1 < len(lines) and bool(RULED_LINE.fullmatch(lines[i + 1]))
        below = next(iter(lines[i + 1 + ruled_below:i + 2 + ruled_below]), "")
        if SURELY_SIGNED.search(up):
            marks = {"signed"}
        elif SIGNED_ANOTHER_WAY.search(up):
            marks = {"unclear"}
        else:
            above = lines[i - 1].upper()[-80:] + " " if i and line[0].islower() else ""  # a sentence that runs on
            mentions = list(islice(SIGN_MARK.finditer(up), left))
            left -= len(mentions)
            marks = {signature_mark(up, m, below.upper(), ruled_above, ruled_below, kind, above) for m in mentions}
            if "signed" in marks and not holds_a_name(f"{line} {next(iter(lines[i + 1:i + 2]), '')} {lines[i - 1] if i and up.strip('().: ') in ('SIGNED', 'SGD') else ''}"):
                marks = marks - {"signed"} | {"unclear"}
            if (OTHER_LANGUAGE.search(up) or SEAL.search(up) or signs_for(line, parties, i * 2 >= len(lines)) or (RULED_LINE.fullmatch(up) and is_name(below.upper()))
                    or (i >= len(lines) - FOOT_LINES and names_someone(line))):
                marks.add("hint")
        shown = f"{line} {below}" if "signed" in marks and re.search(r"\b(?:OF|FOR|BY):?$", up) else line
        for mark in marks - {None}:
            seen.setdefault(mark, []).append(shown)
    for state, marks in (("unclear", ("signed", "blank")), ("signed", ("signed",)), ("unclear", ("unclear",)), ("absent", ("blank",)), ("unclear", ("hint",))):
        if all(m in seen for m in marks):
            extra = seen.get("hint", []) if state == "signed" else []
            return state, " / ".join(dict.fromkeys([shown for m in marks for shown in seen[m]] + extra))
    return "absent", ""


def parse_number(s):
    if s is None:
        return None
    m = re.search(r"-?[\d,]*\.?\d+", s.replace(" ", ""))
    x = float(m.group(0).replace(",", "")) if m else None
    return x if x is None or math.isfinite(x) else None


def parse_date(s):
    """'2026-10-22' or '22 Oct 2026' -> date; None if no date; ValueError for an impossible one (31 Feb, year 0)."""
    if not s:
        return None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    n = re.search(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?\s+(\d{4})", s)
    if not (m or n):
        return None
    try:
        if m:
            return date(*map(int, m.groups()))
        return date(int(n.group(3)), MONTHS.index(n.group(2).lower()) + 1, int(n.group(1)))
    except ValueError:
        raise ValueError(f"impossible date {s.strip()[:40]!r}") from None


def norm(s):
    return " ".join(re.sub(r"[^A-Z0-9/ ]", " ", (s or "").upper()).split())


def port_name(s):
    """'Port of Shanghai, China' -> 'SHANGHAI'."""
    return re.sub(r"\s+PORT$", "", re.sub(r"^PORT OF\s+", "", norm((s or "").split(",", 1)[0]))).strip()


def port_matches(expected, actual):
    """True when the full port name before the comma appears as a whole phrase in actual."""
    key = port_name(expected)
    if not key:
        return True
    return bool(re.search(rf"(?<![A-Z0-9]){re.escape(key)}(?![A-Z0-9])", norm(actual)))


def one_edit_apart(a, b):
    """One character wrong, missing or extra, or two neighbours swapped."""
    if a == b:
        return False
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    a, b = a[i:], b[i:]
    return a[1:] == b[1:] or a[1:] == b or a == b[1:] or (a[:2] == b[1::-1] and a[2:] == b[2:])


def phrases(name, joiner):
    words = name.split()
    return {joiner.join(words[i:j]) for i in range(len(words)) for j in range(i + 1, len(words) + 1)}


def port_misspelled(expected, actual):
    """True when actual looks like expected with one typing error, and not like another port."""
    if len(expected) > PORT_FIELD_MAX:
        return False
    expected, actual = expected.replace("/", " "), actual.replace("/", " ")
    names = [port_name(expected), port_name(actual)]
    places = [norm(s.partition(",")[2]) for s in (expected, actual)]
    if all(places):
        a, b = (set(p.split()) for p in places)
        if not (a <= b or b <= a):
            return False
    for i, place in enumerate(reversed(places)):
        if place and not places[i]:
            names[i] = names[i].removesuffix(f" {place}")
    want, got = names
    if not any(places):
        while " " in want and " " in got and want.rsplit(" ", 1)[1] == got.rsplit(" ", 1)[1]:
            want, got = want.rsplit(" ", 1)[0], got.rsplit(" ", 1)[0]
    if len(want) < 5 or re.findall(r"\d+", want) != re.findall(r"\d+", got) or not one_edit_apart(want, got):
        return False
    if any(len(a) == len(b) <= 2 and a != b for a, b in zip(want.split(), got.split())):  # Terminal A or B, Richmond CA or VA
        return False
    # Both spellings: "Huang Zhou" is HUANGZHOU, but Basse-Terre is not BASSETERRE.
    return not any((phrases(names[1], joiner) - phrases(names[0], joiner)) & listed for joiner, listed in LISTED_PORTS.items())


def parse_document(text, name=""):
    """Plain text -> {kind, fields..., raw}. Labels are matched case-insensitively."""
    kv = {}
    for line in text.splitlines():
        m = re.match(r"^\s*([A-Za-z][A-Za-z0-9 ./()'-]{1,40}?)\s*:\s*(.+)$", line)
        if m:
            kv.setdefault(m.group(1).strip().lower(), (m.group(2).strip(), line.strip()))
    doc = {"kind": doc_kind(text), "name": name, "raw": text, "provenance": {}}
    for field, labels in FIELD_LABELS.items():
        for label in labels:
            if label in kv:
                doc[field], quote = kv[label]
                doc["provenance"][field] = {"value": doc[field], "quote": quote, "page": None, "status": "parsed"}
                break
    return normalize_fields(doc)


def normalize_fields(doc):
    """Turn raw string values into numbers, dates and sets (shared by the text parser and the LLM extractor)."""
    for f in NUMBER_FIELDS:
        if isinstance(doc.get(f), str):
            doc[f] = parse_number(doc[f])
    for f in DATE_FIELDS:
        if isinstance(doc.get(f), str):
            try:
                doc[f] = parse_date(doc[f])
            except ValueError:
                doc.setdefault("bad_dates", {})[f] = doc[f]
                doc[f] = None
    if isinstance(doc.get("containers"), str):
        doc["containers"] = sorted(set(re.findall(r"[A-Z]{4}\d{7}", doc["containers"].upper())))
    if isinstance(doc.get("seals"), str):
        doc["seals"] = sorted(set(re.findall(r"[A-Z]{0,6}\d{4,}", doc["seals"].upper().replace(" ", ""))))
    if isinstance(doc.get("marks"), str):
        doc["marks"] = " ".join(re.sub(r"[^A-Z0-9/-]", " ", doc["marks"].upper()).split())
    return doc
