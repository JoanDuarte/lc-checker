"""Turn an MT700 and plain-text trade documents into flat field dicts.

The rules in rules.py read only these dicts, so a field can come from this
deterministic parser or from the optional LLM extractor (llm.py).
"""
import math
import re
from datetime import date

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


THREE_DECIMALS = {"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"}  # ISO 4217 minor unit 3
SWIFT_AMOUNT = re.compile(r"\s*([A-Z]{3})\s*(\d+)(?:[.,](\d{0,3}))?[^\S\n]*(?:\n(?![\d.,]|(?i:HUNDRED|THOUSAND|MILLION|BILLION))|$)")


def parse_swift_amount(s, tag="32B"):
    """'USD300000,00' -> ('USD', 300000.0). SWIFT uses a comma as decimal mark and has no thousands separator."""
    m = SWIFT_AMOUNT.match(s)
    if m:
        ccy, whole, decimals = m[1], m[2], m[3] or ""
        amount = float(f"{whole}.{decimals or 0}")
        # KWD300,000 is 300 in SWIFT and 300,000 to someone who types a thousands comma.
        unclear = len(decimals) == 3 and (ccy not in THREE_DECIMALS or re.fullmatch(r"[1-9]\d{0,2}", whole))
        if not unclear and math.isfinite(amount):
            return ccy, amount
    raise ValueError(f"bad {tag} amount {s[:40]!r}: expected a three-letter currency code, then digits with "
                     "no thousands separators and a comma as decimal mark, e.g. USD300000,00")


def tag_blocks(text):
    """Every ':TAG:value' block as (tag, value), in order, keeping multi-line values."""
    blocks = []
    for line in text.splitlines():
        m = re.match(r"^:(\d{2}[A-Z]?):(.*)$", line.strip())
        if m:
            blocks.append((m.group(1), [m.group(2).strip()]))
        elif blocks and line.strip():
            blocks[-1][1].append(line.strip())
    return [(tag, "\n".join(lines)) for tag, lines in blocks]


def mt700_tags(text):
    """{tag: value}. The last block wins when a tag appears twice."""
    return dict(tag_blocks(text))


def split_items(block):
    """46A/47A list items start with '+' (SWIFT convention)."""
    items = re.split(r"(?m)^\s*\+", "\n" + block)
    return [" ".join(i.split()) for i in items if i.strip()]


def clauses(text):
    """Every (field, item) of 46A and 47A, from each block when a field appears twice."""
    return [(f, item) for f in ("46A", "47A") for tag, value in tag_blocks(text) if tag == f for item in split_items(value)]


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
    up = text.upper()
    hits = [(up.find(w), i, kind) for i, (kind, words) in enumerate(DOC_KEYWORDS) for w in words if w in up]
    return min(hits)[2] if hits else None


ANOTHER_PAPER = re.compile(r"\b(?:CERTIFICATES?|STATEMENTS?|DECLARATIONS?|LETTERS?|RECEIPTS?|REPORTS?|ADVICES?|NOTES?|FORMS?|SURVEYS?|DRAFTS?|CONTRACTS?|AGREEMENTS?"
                           r"|ORDERS?|AMENDMENTS?|MESSAGES?|COPY OF|STATING|CERTIFYING|CONFIRMING|SHOWING|THAT)\b")


def kinds_named(text):
    """The kinds a clause names, in order. None at all when another paper comes first: it may be that one the clause is about."""
    up = text.upper()
    found = sorted((min(up.find(w) for w in words if w in up), kind) for kind, words in DOC_KEYWORDS if any(w in up for w in words))
    return [] if found and ANOTHER_PAPER.search(up[:found[0][0]]) else [kind for _, kind in found]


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


PARSED_TAGS = ("20", "31C", "31D", "32B", "39A", "43P", "43T", "44C", "44E", "44F", "48")


def parse_mt700(text):
    """MT700 text -> credit fields. A blank date tag counts as absent."""
    t = {tag: value for tag, value in mt700_tags(text).items() if value or tag not in ("31C", "31D", "44C")}
    missing = [tag for tag in ("20", "31D", "32B", "45A", "46A") if tag not in t]
    if missing:
        raise ValueError(f"not a readable MT700: missing field(s) {', '.join(missing)}")
    seen = {}
    for tag, value in re.findall(r"(?m)^[^\S\n]*:(\d{2}[A-Z]?):(.*)$", text):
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
    qty = parse_quantity(goods, "45A quantity")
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
        "quantity": qty[0] if qty else None,
        "quantity_unit": qty[1] if qty else None,
        "quantity_tol": qty[2] if qty else None,
        "required_docs": required,
        "conditions": split_items(t.get("47A", "")),
        "clauses": clauses(text),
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
MONEY_FIELDS = ("gross_value", "amount", "insured_amount", "price")
DATE_FIELDS = ("date", "on_board_date", "presentation_date")

COVER_NOTE = re.compile(r"\bCOVER[- ]?NOTES?\b")
COVERING_LETTER = re.compile(r"\b(?:ENCLOSE|ENCLOSED|ENCLOSING|ATTACHED|PLEASE FIND|WE PRESENT|DEAR|PRESENTATION DATE)\b|(?m:^[^\S\n]*(?:TO|DOCUMENTS) ?:)")
INSURES = re.compile(r"\b(?:INSURED|INSURERS?|ASSURED|UNDERWRITERS?)\b")
TITLE_KINDS = [("cover_letter", ["COVER LETTER", "PRESENTATION OF DOCUMENTS"])] + DOC_KEYWORDS


def doc_kind(text):
    """Classify a presented document by its first few non-empty lines (its title)."""
    head = "\n".join([l for l in text.splitlines() if l.strip()][:3]).upper()
    hits = [(head.find(w), i, kind) for i, (kind, words) in enumerate(TITLE_KINDS) for w in words if w in head]
    if hits:
        return min(hits)[2]
    if COVER_NOTE.search(head) and INSURES.search(text.upper()) and not COVERING_LETTER.search(text.upper()):
        return "insurance"
    return None


INSURANCE_TYPE = re.compile(rf"{COVER_NOTE.pattern}|\b(?:CERTIFICATES?|POLIC(?:Y|IES)|DECLARATIONS?)\b")
REFERS = r"\b(?:UNDER|REPLAC\w*|SUPERSED\w*|CANCEL\w*|PURSUANT|SUBJECT|PENDING|PER|NOT|LIEU|IS|ARE|WILL|HEREBY)\b"
NOT_A_TITLE = re.compile(rf"{REFERS}|:|\b(?:THIS|WE|THE|IT|IN|NO)\b")
TITLE_LINES = 10


def cover_note(text):
    """(line, is it the title?) of the first "cover note" in an insurance document, or (None, False).
    It is the title when no line above names another type and its own line names no other type and refers to nothing."""
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    for line in lines[:TITLE_LINES]:
        kind = INSURANCE_TYPE.search(line.upper())
        if not kind or NOT_A_TITLE.search(line.upper()[:kind.start()]):
            continue
        rest = re.sub(r"\([^()]*\)", "", line.upper()[kind.end():])
        if COVER_NOTE.match(kind[0]) and not re.search(REFERS, rest) and not INSURANCE_TYPE.search(rest):
            return line, True
        break
    return next((line for line in lines if COVER_NOTE.search(line.upper())), None), False


DINARS = re.compile(rf"(?<![A-Z])(?:{'|'.join(sorted(THREE_DECIMALS))}|KD|BD|DINARS?|RIALS? OMANI|OMANI RIALS?)(?![A-Z])")
SCALE = r"(?:(?:HUNDRED|THOUSAND|MILLIONS?|BILLIONS?|MILLON(?:ES)?|LAKHS?|LACS?|CRORES?|MIO|MLN|MIL|MM|MN|BN)(?![\w/])|[KMB](?![\w/]|\.\w|\.?\s*T(?:ON|ONS|ONNES?)?\b))"
ONE_GROUP = re.compile(r"[1-9]\d{0,2}[.,]\d{3}")  # 300,000 or 300.000: thousands to one writer, three decimals to another
MARKS = str.maketrans("\uff0c\uff0e\u2019\u00a0\u2007\u2009\u202f", ",.'    ")
# Every digit from the first to the last that only spaces and separators join, so no digit is dropped unseen.
# A line break ends it, unless a separator stands beside the break.
RUN = re.compile(r"(?:\.(?=\d)|(?<!\S),(?=\d)|(?<!\S)\.\s+)?\d(?:(?:[^\S\n]|[.,'])*\d|\s*[.,']\s*\d)*")
# Each way to write a number that has one reading, with its decimal mark.
NOTATIONS = [(re.compile(r"\d+(?:\.\d+)?|\.\d+"), "."),  # 300000.00
             (re.compile(r"[1-9]\d{0,2}(?:,\d{2,3})*,\d{3}(?:\.\d+)?"), "."),  # 300,000.00 and 3,00,000.00
             (re.compile(r"[1-9]\d{0,2}(?:'\d{3})+(?:\.\d+)?|[1-9]\d{0,2}(?: \d{3})+(?:\.\d+)?"), "."),  # 300'000.00 and 300 000.00
             (re.compile(r"\d+,\d{1,2}|0,\d+|[1-9]\d{0,2}(?: \d{3})+,\d+"), ","),  # 300000,00 and 300 000,00
             (re.compile(r"[1-9]\d{0,2}(?:\.\d{3})+,\d+|[1-9]\d{0,2}(?:\.\d{3}){2,}"), ",")]  # 300.000,00 and 1.300.000
SPACED_MARK = re.compile(r"(?<!\s)\s+[.,']\s*|[.,']\s+")
WITH_CENTS = re.compile(r"(?:\.|[. ]\d{3},|\d{4},)\d{1,2}$")  # nothing can follow the decimals, so the next digits are another number
# After 281,830. 68 these show that 68 is the decimals and not the start of something else, as in 300,000. 90 days.
NUMBER_ENDS = re.compile(r"\s*(?:[.,]\s*)?(?:$|;|/\s*[A-Z]|\(\s*=?\s*\d+\s*(?:%|PCT)|(?:PER|WMT|DMT|KGS?|M[./]?\s?T|TONS?|TONNES?|USD|EUR|GBP|CHF|CNY)\b)", re.I)
# What follows a number that is not all of the amount: a scale, or more digits after an odd separator.
CUT_SHORT = re.compile(rf"\s*{SCALE}|[^\w\s/()%+:;-]\d|[_\u00bc-\u00be]", re.I)


def notation(digits):
    """The decimal mark of a number written in a way that has one reading, else None."""
    return next((mark for pattern, mark in NOTATIONS if pattern.fullmatch(digits)), None)


def joined(run):
    """'281 , 830.68' -> '281,830.68'."""
    return re.sub(r"\s*([.,'])\s*", r"\1", " ".join(run.split()))


def one_reading(run, ends=False):
    """The digits of the first number in a run, or None if they can be read in more than one way.
    A separator with a space beside it may join two halves or part two numbers. ends: the text after the run settles it."""
    digits = joined(run)
    if notation(digits):
        spaced = SPACED_MARK.search(run)
        return digits if not spaced or (ends and not re.search(r"\d,\s", run)) else None
    first = SPACED_MARK.split(run)[0]  # 344,459.72, 110%
    return first if notation(first) and WITH_CENTS.search(first) else None


def to_float(digits, what, quoted):
    mark = digits and notation(digits)
    x = float(re.sub(rf"[^\d{mark}]", "", digits).replace(",", ".")) if mark else math.inf
    if not math.isfinite(x):
        raise ValueError(f"bad {what} {quoted.strip()[:80]!r}: expected digits with one clear reading, e.g. 300,000.00")
    return x


def after_a_word(text, run):
    """True for the .50 of USD.50: the dot may end an abbreviation."""
    return run[0].startswith(".") and re.search(r"[^\W\d_]$|[$\u20ac\u00a3]$", text[max(0, run.start() - 1):run.start()])


def parse_number(s, what="number", money=False, currency=""):
    """The first number in a text, None if there is none, ValueError if it has no single reading.
    300,000 is thousands and 124.650 is decimals, as English documents write them. Money in 300.000 form is refused,
    and so is 300,000 in a currency with three decimals."""
    text = (s or "").translate(MARKS)
    run = RUN.search(text)
    if not run:
        return None
    digits = one_reading(run[0], NUMBER_ENDS.match(text, run.end()))
    if digits and money and ONE_GROUP.fullmatch(digits) and ("." in digits or DINARS.search(f"{currency} {text}".upper())):
        digits = None
    if after_a_word(text, run) or CUT_SHORT.match(text, run.end()):
        digits = None
    x = to_float(digits, what, s)
    return -x if text[:run.start()].endswith("-") else x


UNIT = re.compile(r"[\s.,']*(WMT|DMT|MT)\b")
PERCENT = re.compile(r"PCT|%|PER ?CENT")
PLUS_MINUS = re.compile(r"\+\s*(?:/\s*)?-|\u00b1")


def parse_tolerance(text, start, what):
    """'+/- 10 PCT AT SELLER'S OPTION' -> 0.1, from the first percentage after start; None if there is none."""
    percent = PERCENT.search(text, start)
    if not percent:
        return None
    before = re.sub(r"\([A-Z\s-]*\)$", "", text[:percent.start()].rstrip()).rstrip(" \t\n).,")  # 10 (TEN) PCT and TEN (10) PCT
    run = next((r for r in RUN.finditer(before, start) if r.end() == len(before)), None)
    sign = PLUS_MINUS.search(before, start)
    quoted = text[sign.start() if sign else max(start, percent.start() - 20):percent.end()]
    if not run or after_a_word(before, run) or (sign and re.search(r"\d", before[sign.end():run.start()])):  # +/- 5 MT, PB 60 PCT
        raise ValueError(f"bad {what} tolerance {quoted.strip()[:80]!r}: expected a percentage, e.g. +/- 10 PCT")
    return to_float(one_reading(run[0]), f"{what} tolerance", quoted) / 100


def parse_quantity(text, what):
    """'10,000 WMT +/- 10 PCT' -> (10000.0, 'WMT', 0.1); None if the text has no quantity with a tolerance."""
    text = text.upper().translate(MARKS)
    run, unit = next(((r, u) for r in RUN.finditer(text) if (u := UNIT.match(text, r.end()))), (None, None))
    tolerance = parse_tolerance(text, unit.end(), what) if unit else None
    if not run or not unit or tolerance is None:
        return None
    digits = one_reading(run[0])
    words = text[:run.start()].rpartition("\n")[2].strip()
    if words and not words.endswith((":", "+")):  # the run may start with a number that belongs to those words
        if notation(joined(run[0])):
            digits = None if re.search(r"\s", run[0]) else digits  # LOT 2 125 WMT: 125 or 2,125
        else:
            two_numbers = re.fullmatch(r"\S+[.,]\s+(\S+)", run[0])  # HS CODE 2607, 125 WMT
            digits = two_numbers[1] if two_numbers else digits
    if after_a_word(text, run) or re.match(r"0\d", digits or ""):
        digits = None
    return to_float(digits, what, run[0]), unit[1], tolerance


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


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


def parse_document(text, name="", currency=""):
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
    return normalize_fields(doc, currency)


def normalize_fields(doc, currency=""):
    """Turn raw string values into numbers, dates and sets (shared by the text parser and the LLM extractor).
    currency is the credit's: it matters when the document names none."""
    currency = f"{currency} {doc.get('currency') or ''} {doc.get('insured_currency') or ''}"
    for f in NUMBER_FIELDS:
        if isinstance(doc.get(f), str):
            try:
                doc[f] = parse_number(doc[f], money=f in MONEY_FIELDS, currency=currency)
            except ValueError:
                doc.setdefault("bad_numbers", {})[f] = doc[f]
                doc[f] = None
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
