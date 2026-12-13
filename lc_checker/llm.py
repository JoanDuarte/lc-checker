"""Optional AI helpers through Vercel AI Gateway (AI SDK for Python). Used only when AI_GATEWAY_API_KEY is set.

The model never decides a date, amount or port check, and its reply has no verdict field. It only:
  1. extracts the same fields as parse.py from PDFs / free text, and for every field returns the exact
     quote and page it read it from, so each value can be traced and checked against the PDF's text layer;
  2. flags goods descriptions on non-invoice documents that conflict with 45A (UCP 600 Art. 14(e)), as "review".
"""
import asyncio
import dataclasses
import os
import re

from .parse import FIELD_LABELS, doc_kind, label_lines, normalize_fields, parse_document
from .rules import DISCREPANCY, Finding, REVIEW, name, run_rules

MODEL = os.environ.get("AI_GATEWAY_MODEL", "anthropic/claude-sonnet-5.5")  # an id from https://ai-gateway.vercel.sh/v1/models
KINDS = ("commercial_invoice", "bill_of_lading", "certificate_of_quality", "certificate_of_weight",
         "packing_list", "insurance", "cover_letter")


def available():
    if not os.environ.get("AI_GATEWAY_API_KEY"):
        return False
    try:
        import ai  # noqa: F401
        return True
    except ImportError:
        return False


def _ask(parts, schema):
    """One structured request through AI Gateway. parts: strings and ("application/pdf", bytes);
    schema: "extraction" or "conflicts". Returns a dict.

    Tests replace this function, so nothing else in the package needs the network, `ai` or pydantic.
    """
    import ai
    output_type = dict(zip(("extraction", "conflicts"), _models()))[schema]

    async def run():
        content = [ai.file_part(p[1], media_type=p[0]) if isinstance(p, tuple) else p for p in parts]
        async with ai.stream(ai.get_model(MODEL), [ai.user_message(*content)], output_type=output_type) as stream:
            async for _ in stream:
                pass
        return stream.output

    return asyncio.run(run()).model_dump()


def _models():
    """Pydantic output types, built lazily so rules-only installs never import pydantic."""
    from typing import Literal, Optional
    from pydantic import BaseModel, Field, create_model

    class Cited(BaseModel):
        value: Optional[str] = Field(description="The value exactly as written on the document, or null if absent.")
        quote: Optional[str] = Field(description="The shortest verbatim span of the document that shows the value (copy it character for character), or null.")
        page: Optional[int] = Field(description="1-based page number of the quote, or null.")

    extraction = create_model("Extraction", kind=(Literal[KINDS], ...), **{f: (Cited, ...) for f in FIELD_LABELS})

    class Conflict(BaseModel):
        document: str
        reason: str
        fix: str

    class Conflicts(BaseModel):
        conflicts: list[Conflict]

    return extraction, Conflicts


EXTRACT_PROMPT = """You extract fields from a trade document presented under a letter of credit.
Return the document kind and, for every field below, the value exactly as written on the document, the verbatim
quote it comes from and its page; use null for all three when the field is absent. Never guess or compute a value.
Dates as written. Numbers as written, with their units. containers / seals: every number, comma-separated.
originals: how many originals this document says were issued (e.g. "3" for a full set 3/3).
Fields: {fields}"""


def text_layer(pdf_bytes):
    """Text embedded in the PDF (empty for a scan). Used to verify the model's quotes."""
    try:
        import io
        from pypdf import PdfReader
        return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf_bytes)).pages)
    except Exception:  # pypdf missing or unreadable file: nothing to verify against
        return ""


def squash(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def verify(value, quote, layer):
    """'verified' when the quote is in the document's own text and contains the value; else why not."""
    if value in (None, ""):
        return "absent"
    if not squash(layer):
        return "no text layer"
    if not quote or squash(quote) not in squash(layer):
        return "quote not found"
    # a number must match whole: "1,000" is not in "11,000", nor "100" in "2100"
    whole = re.search(r"(?<!\d)" + re.escape(squash(value)) + r"(?!\d)", squash(quote))
    digits = re.sub(r"\D", "", value)
    found = re.findall(r"\d[\d,.']*\d|\d", quote)
    numbers = {re.sub(r"\D", "", m) for n in found for m in (n, re.sub(r"[.,]\d\d?$", "", n))}  # 11,000.00 also as 11000
    if whole or (digits and digits in numbers):
        return "verified"
    return "value not in quote"


def extract(text=None, pdf_bytes=None):
    """Document text or PDF bytes -> field dict shaped like parse.parse_document, plus per-field provenance."""
    parts = [("application/pdf", pdf_bytes)] if pdf_bytes else []
    if text:
        parts.append("Document:\n" + text)
    parts.append(EXTRACT_PROMPT.format(fields=", ".join(FIELD_LABELS)))
    raw = _ask(parts, "extraction")
    layer = text if text else text_layer(pdf_bytes)
    doc, provenance = {}, {}
    for f in FIELD_LABELS:
        cell = raw.get(f) or {}
        value = cell.get("value")
        if value in (None, ""):
            continue
        doc[f] = value
        provenance[f] = {"value": value, "quote": cell.get("quote"), "page": cell.get("page"),
                         "status": verify(value, cell.get("quote"), layer)}
    doc = normalize_fields(doc)
    doc["kind"] = raw.get("kind") or (text and doc_kind(text))
    doc["raw"] = layer or ""
    doc["text_layer"] = bool(squash(layer))  # False for a scan: rules that look for text on the page cannot decide
    doc["provenance"] = provenance
    doc["ai_read"] = True  # the verdict can never be COMPLIANT (cap_finding)
    return page_wins(doc, layer)


def same(a, b):
    """Two field values mean the same: numbers within 1e-6, lists as sets, text ignoring case and punctuation."""
    if isinstance(a, float) or isinstance(b, float):
        try:
            return abs(float(a) - float(b)) < 1e-6
        except (TypeError, ValueError):
            return False
    if isinstance(a, list) or isinstance(b, list):
        return sorted(a or []) == sorted(b or [])
    sa, sb = squash(str(a)), squash(str(b))
    return sa == sb or (len(sa) > 6 and (sa in sb or sb in sa))


ABSENT = {"", "NONE", "N/A", "NIL"}


def plain(value):
    """The guard's only normalisation: case and spacing. None and NONE / N/A / NIL mean no value."""
    v = " ".join(str(value).split()).upper() if value is not None else ""
    return "" if v in ABSENT else v


MAX_ALTS = 3  # other page values per field that get their own run of the rules: hidden lines cannot flood the report


def page_wins(doc, layer):
    """Prompt-injection guard, for documents with a text layer. Text in a PDF, hidden or not, can tell the model to
    misread a field or to call the presentation compliant, and hidden text can fool the text parser as well.

    For every field the page has on a "Label: value" line, the rules use the page's value. The field is a mismatch
    (doc["overrides"], one review finding that names it) when the model's value differs from it in
    anything but case and spacing, or when the page has more than one value for that label. For each mismatch the rules
    also run on the model's value and on up to MAX_ALTS other page values (doc["alt_readings"]), and every discrepancy any
    reading finds is kept: the AI value can never clear a discrepancy the page value raises. Whatever this guard misses,
    the set is still never COMPLIANT (cap_finding).

    Not covered: fields with no labelled line on the page keep the model's value, and scans have no text layer."""
    if not squash(layer):
        return doc
    page = parse_document(layer)
    lines = label_lines(layer)
    overrides, seen, alts, prov = [], {}, [], {}
    if page["kind"] and page["kind"] != doc["kind"]:
        overrides.append(("kind", doc["kind"] or "", [page["kind"]]))
        seen["kind"] = doc["kind"]
        doc["kind"] = page["kind"]
    for f in FIELD_LABELS:
        if f not in page["provenance"]:
            continue
        label = page["provenance"][f]["quote"].split(":", 1)[0].strip().lower()
        values = list(dict.fromkeys(v for lab, v, _ in lines if lab == label))  # raw page values, first one first
        model = (doc["provenance"].get(f) or {}).get("value")
        if len({plain(v) for v in values}) == 1 and plain(model) == plain(values[0]):
            continue
        overrides.append((f, model or "", values))
        seen[f] = doc.get(f)
        bad = (doc.get("bad_dates") or {}).pop(f, None)  # the model's impossible date belongs to the model's reading
        alts.append({f: doc.get(f), **({"bad_dates": {f: bad}} if bad else {})})
        alts += [normalize_fields({f: v}) for v in values[1:1 + MAX_ALTS]]  # may carry bad_dates for an impossible date
        doc[f] = page[f]
        if f in (page.get("bad_dates") or {}):  # the page's impossible date stays a discrepancy
            doc.setdefault("bad_dates", {})[f] = page["bad_dates"][f]
        prov[f] = doc["provenance"].get(f)
        doc["provenance"][f] = {**page["provenance"][f], "status": "page value used: the AI read " + (f'"{model}"' if model else "nothing")}
    doc["overrides"], doc["model_reading"], doc["alt_readings"], doc["model_provenance"] = overrides, seen, alts, prov
    return doc


def model_reading(doc):
    """The document as the model read it, before page_wins replaced any value (eval/run_pdf.py scores this)."""
    out = {**doc, **doc.get("model_reading", {})}
    prov = {**doc.get("provenance", {}), **doc.get("model_provenance", {})}
    out["provenance"] = {f: c for f, c in prov.items() if c is not None}
    return {k: v for k, v in out.items() if v is not None}


def readings(d):
    """Every other way to read an AI-read document with a text layer: each alternative value of a mismatched field, and
    the page alone (the text parser on the text layer, exactly what a text-only check would see)."""
    if "overrides" not in d:  # not read by the model, or no text layer
        return []
    out = [{**d, **alt, "bad_dates": {**(d.get("bad_dates") or {}), **(alt.get("bad_dates") or {})}} for alt in d.get("alt_readings", [])]
    page = parse_document(d.get("raw") or "", d.get("name", ""))
    alone = {**d, "bad_dates": dict(page.get("bad_dates") or {})}
    for f in FIELD_LABELS:
        if f in page["provenance"]:
            alone[f] = page.get(f)
        elif (d["provenance"].get(f) or {}).get("status") != "verified":
            alone[f] = None  # the page does not show the AI's value: a check without AI would find nothing there
        elif f in (d.get("bad_dates") or {}):
            alone["bad_dates"][f] = d["bad_dates"][f]  # no labelled line, but the page shows it: the AI value stands
    return out + [alone]


ANOTHER_READING = " (From another reading of this PDF: see the AI reading check.)"


def both_readings(lc, docs, findings):
    """Run the rules again on every other reading of each AI-read document (see readings) and add every discrepancy that
    is not already there: no discrepancy the page alone raises can be lost, and the AI value can never clear one.
    Two discrepancies are the same only when rule, document and text are all the same."""
    have = {(f.rule, f.document, f.found) for f in findings if f.severity == DISCREPANCY}
    out = []
    for i, d in enumerate(docs):
        for other in readings(d):
            for f in run_rules(lc, docs[:i] + [other] + docs[i + 1:]):
                if f.severity == DISCREPANCY and (f.rule, f.document, f.found) not in have:
                    have.add((f.rule, f.document, f.found))
                    out.append(dataclasses.replace(f, found=f.found + ANOTHER_READING))
    return out


def said(f, model, values):
    """One mismatch as the examiner reads it: the document's own label and names, no internal ids."""
    show = (lambda v: name(v)) if f == "kind" else (lambda v: v)
    label = "Document type" if f == "kind" else FIELD_LABELS[f][0].capitalize()
    more = len(values) - 1 - MAX_ALTS
    page = " and ".join(f'"{show(v)}"' for v in values[:1 + MAX_ALTS]) + (f" and {more} more" if more > 0 else "")
    return f"{label}: the AI read " + (f'"{show(model)}"' if model else "nothing") + ", the page says " + page


def cap_finding(docs):
    """Whenever a field was read by the AI, a person must confirm: the set can be REVIEW or DISCREPANT, never COMPLIANT."""
    read = [d.get("name", "?") for d in docs if d.get("ai_read")]
    if not read:
        return []
    return [Finding("ai_read", REVIEW, ", ".join(read), "AI reading",
                    "Read with AI: a person must confirm. " + ", ".join(read) + " were read by an AI model, which can misread "
                    "a field or follow text hidden in a PDF, so this set is never reported as compliant.",
                    "Check the AI-read fields against the documents by eye before presenting.")]


def override_findings(docs):
    """One review finding per document where the AI reading and the page text did not match exactly (see page_wins)."""
    out = []
    for d in docs:
        if d.get("overrides"):
            what = "; ".join(said(f, m, vals) for f, m, vals in d["overrides"])
            out.append(Finding("ai_page_mismatch", REVIEW, name(d["kind"]) if d["kind"] else d.get("name", "?"), "AI reading check",
                               f"The AI reading of {d.get('name', 'this document')} does not match the document's own text, so "
                               f"the rules used the text and kept every discrepancy any reading raises. {what}. The PDF may "
                               "carry hidden or injected text, or a line the text layer wrapped.",
                               "Open the PDF and check these fields by eye before presenting."))
    return out


def compare_descriptions(lc, docs):
    """UCP 600 Art. 14(e): non-invoice documents may describe goods in general terms, but must not conflict."""
    others = {name(d["kind"]): d["description"] for d in docs
              if d.get("description") and d["kind"] not in ("commercial_invoice", "cover_letter")}
    if not others:
        return []
    prompt = (
        "A documentary credit (field 45A) describes the goods as:\n" + lc["goods"] +
        "\n\nUnder UCP 600 Art. 14(e) these other documents may use general terms but must not conflict "
        "(different commodity, grade, origin, packing). List only real conflicts, not mere generality.\n" +
        "\n".join(f"{k}: {v}" for k, v in others.items())
    )
    out = _ask([prompt], "conflicts")
    return [Finding("description_conflict", REVIEW, c["document"], "UCP 600 Art. 14(e) (AI review)", c["reason"], c["fix"])
            for c in out["conflicts"]]
