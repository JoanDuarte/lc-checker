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

from .parse import FIELD_LABELS, doc_kind, normalize_fields, parse_document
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


def agrees(model, page):
    """The model's value is the page's value or a shorter part of it ('Durban' for 'Durban, South Africa'). Anything
    longer or different is a conflict, even when it contains the page's value ('Tianjin Xingang, China (Shanghai)')."""
    if model in (None, "", []):
        return False
    if isinstance(model, float) or isinstance(page, float):
        return same(model, page)
    if isinstance(model, list) or isinstance(page, list):
        return set(model if isinstance(model, list) else [model]) <= set(page if isinstance(page, list) else [page])
    sm = squash(str(model))
    return bool(sm) and sm in squash(str(page))


def page_wins(doc, layer):
    """Prompt-injection guard. Text in a PDF (hidden or not) can tell the model to misread a field or to call the
    presentation compliant. Where the deterministic parser reads a field from the page's own "Label: value" lines, the
    rules use the page's value. doc["model_reading"] keeps what the model read for each replaced field (eval/run_pdf.py
    scores that). Each field where the model said something else, or nothing, is kept in doc["overrides"], becomes a
    review finding, and is also checked as the model read it (both_readings), because hidden text can fool the parser
    too. Scans have no text layer: nothing to compare, the values stay unverified."""
    if not squash(layer):
        return doc
    page = parse_document(layer)
    overrides, seen = [], {}
    if page["kind"] and page["kind"] != doc["kind"]:
        overrides.append(("kind", doc["kind"], page["kind"]))
        seen["kind"] = doc["kind"]
        doc["kind"] = page["kind"]
    for f in FIELD_LABELS:
        want, got = page.get(f), doc.get(f)
        if want in (None, "", []) or got == want:
            continue
        seen[f] = got
        doc[f] = want
        if agrees(got, want):
            continue
        overrides.append((f, got, want))
        doc["provenance"][f] = {**page["provenance"][f], "status": "page value used: the model read "
                                + (repr(str(got)) if got not in (None, "", []) else "nothing")}
    doc["overrides"], doc["model_reading"] = overrides, seen
    return doc


def model_reading(doc):
    """The document as the model read it, before page_wins replaced any value."""
    out = {**doc, **doc.get("model_reading", {})}
    return {k: v for k, v in out.items() if v is not None}


def both_readings(lc, docs, findings):
    """Where the page overrode the model, run the rules again on the model's reading and add the discrepancies only that
    reading finds: a disagreement may never leave fewer discrepancies than either reading alone."""
    if not any(d.get("overrides") for d in docs):
        return []
    alt = [{**d, **{f: model for f, model, _ in d.get("overrides", [])}} for d in docs]
    have = {(f.rule, f.document) for f in findings if f.severity == DISCREPANCY}
    return [dataclasses.replace(f, found=f.found + " (As the AI read the PDF; the page's text says otherwise: see the AI reading check.)")
            for f in run_rules(lc, alt) if f.severity == DISCREPANCY and (f.rule, f.document) not in have]


def override_findings(docs):
    """One review finding per document where the page's text overrode the model (see page_wins)."""
    out = []
    for d in docs:
        if d.get("overrides"):
            what = "; ".join(f"{f}: model read {m!r}, page says {p!r}" for f, m, p in d["overrides"])
            out.append(Finding("ai_page_mismatch", REVIEW, name(d["kind"]) if d["kind"] else d.get("name", "?"), "AI reading check",
                               f"The AI reading of {d.get('name', 'this document')} disagreed with the document's own text, so the "
                               f"rules used the text. {what}. The PDF may carry hidden or injected text.",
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
