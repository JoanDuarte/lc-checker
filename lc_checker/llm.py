"""Optional Claude helpers. Used only when ANTHROPIC_API_KEY is set.

The LLM never decides a date, amount or port check: it only (1) fills the same
field dict as parse.py for PDFs / free text, and (2) flags goods descriptions on
non-invoice documents that conflict with 45A (UCP 600 Art. 14(e)), as "review".
"""
import base64
import json
import os

from .parse import FIELD_LABELS, parse_date, parse_number, doc_kind
from .rules import Finding, REVIEW, name

MODEL = os.environ.get("LC_CHECKER_MODEL", "claude-opus-5-5")
KINDS = ["commercial_invoice", "bill_of_lading", "certificate_of_quality", "certificate_of_weight",
         "packing_list", "insurance", "cover_letter"]


def available():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
        return True
    except ImportError:
        return False


def _client():
    import anthropic
    return anthropic.Anthropic()


def _ask(content, schema, client=None):
    client = client or _client()
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": content}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined the request")
    return json.loads(next(b.text for b in resp.content if b.type == "text"))


def _nullable_str():
    return {"anyOf": [{"type": "string"}, {"type": "null"}]}


EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {"kind": {"type": "string", "enum": KINDS}, **{f: _nullable_str() for f in FIELD_LABELS}},
    "required": ["kind", *FIELD_LABELS],
    "additionalProperties": False,
}

EXTRACT_PROMPT = """You extract fields from a trade document presented under a letter of credit.
Return the document kind and every field below exactly as written on the document, or null if absent.
Dates as YYYY-MM-DD. Numbers without currency symbols. containers: comma-separated container numbers.
originals: how many originals this document says were issued (e.g. "3" for a full set 3/3).
Fields: {fields}"""


def extract(text=None, pdf_bytes=None, client=None):
    """Document text or PDF bytes -> field dict in the same shape as parse.parse_document."""
    content = []
    if pdf_bytes:
        content.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                       "data": base64.b64encode(pdf_bytes).decode()}})
    if text:
        content.append({"type": "text", "text": "Document:\n" + text})
    content.append({"type": "text", "text": EXTRACT_PROMPT.format(fields=", ".join(FIELD_LABELS))})
    raw = _ask(content, EXTRACT_SCHEMA, client)
    doc = {k: v for k, v in raw.items() if v not in (None, "")}
    for f in ("gross_value", "amount", "quantity_wmt", "quantity_dmt", "gross_weight_kg", "insured_amount", "originals"):
        if f in doc:
            doc[f] = parse_number(doc[f])
    for f in ("date", "on_board_date", "presentation_date"):
        if f in doc:
            doc[f] = parse_date(doc[f])
    if "containers" in doc:
        doc["containers"] = sorted({c.strip().upper() for c in doc["containers"].split(",") if c.strip()})
    doc["raw"] = text or ""
    doc["kind"] = doc.get("kind") or (text and doc_kind(text))
    return doc


DESC_SCHEMA = {
    "type": "object",
    "properties": {"conflicts": {"type": "array", "items": {
        "type": "object",
        "properties": {"document": {"type": "string"}, "reason": {"type": "string"}, "fix": {"type": "string"}},
        "required": ["document", "reason", "fix"], "additionalProperties": False}}},
    "required": ["conflicts"],
    "additionalProperties": False,
}


def compare_descriptions(lc, docs, client=None):
    """UCP 600 Art. 14(e): non-invoice documents may describe goods in general terms, but must not conflict."""
    others = {name(d["kind"]): d["description"] for d in docs
              if d.get("description") and d["kind"] not in ("commercial_invoice", "cover_letter")}
    if not others:
        return []
    prompt = (
        "A documentary credit (field 45A) describes the goods as:\n" + lc["goods"] +
        "\n\nUnder UCP 600 Art. 14(e) these other documents may use general terms but must not conflict "
        "(different commodity, grade, origin, packing). List only real conflicts, not mere generality.\n" +
        json.dumps(others, indent=1)
    )
    out = _ask([{"type": "text", "text": prompt}], DESC_SCHEMA, client)
    return [Finding("description_conflict", REVIEW, c["document"], "UCP 600 Art. 14(e) (LLM review)", c["reason"], c["fix"])
            for c in out["conflicts"]]
