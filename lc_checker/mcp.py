"""MCP server over stdio (stdlib only): python -m lc_checker.mcp

Tools: review_lc_draft, apply_amendments, check_presentation. Documents are passed as text.
Register it, e.g.:  claude mcp add lc-checker -- python3 -m lc_checker.mcp
"""
import json
import sys

from . import check
from .amend import apply_amendments
from .review import review
from .rules import RULES

TEXT = {"type": "string"}
DOCS = {"type": "array", "items": {"type": "object", "properties": {"name": TEXT, "content": TEXT}, "required": ["name", "content"]}}
MT707S = {"type": "array", "items": TEXT, "description": "MT707 texts, each with a 'BENEFICIARY RESPONSE: ACCEPTED|REJECTED|PENDING' line"}

TOOLS = [
    {"name": "review_lc_draft",
     "description": "Review a draft MT700 from the seller's side before accepting it: soft clauses, dates, internal consistency and, "
                    "if given, the sales contract. Returns risks (amend / negotiate / note) with the amendment text to request.",
     "inputSchema": {"type": "object", "properties": {"mt700": TEXT, "contract": {**TEXT, "description": "'Label: value' lines (incoterm, ports, quantity, laycan, price)"}},
                     "required": ["mt700"]},
     "run": lambda a: review(a["mt700"], a.get("contract"))},
    {"name": "apply_amendments",
     "description": "Apply MT707 amendments in order to an MT700 (UCP 600 Art. 10): the credit in force (accepted only), the credit if "
                    "pending ones are accepted, a change log and warnings (missing sequence numbers, partial acceptance, 'deemed accepted').",
     "inputSchema": {"type": "object", "properties": {"mt700": TEXT, "amendments": MT707S}, "required": ["mt700", "amendments"]},
     "run": lambda a: apply_amendments(a["mt700"], a["amendments"])},
    {"name": "check_presentation",
     "description": "Check a presentation (invoice, B/L, certificates, packing list, insurance, cover letter as text) against an MT700, "
                    f"optionally amended: {len(RULES)} UCP 600 / ISBP 821 rules, a remedy per discrepancy and the cost of presenting as-is vs fixing first. "
                    "Copy each document in full, with its title and every line about a signature. Leave a missing signature missing: "
                    "no signature is judged here, the report shows a person where to look. "
                    "The result is at most REVIEW, never COMPLIANT, because an AI typed the text: a person must confirm the values against the originals.",
     "inputSchema": {"type": "object", "properties": {"mt700": TEXT, "documents": DOCS, "amendments": MT707S}, "required": ["mt700", "documents"]},
     "run": lambda a: check(a["mt700"], [(d["name"], d["content"]) for d in a["documents"]], use_llm=False,
                            amendments=a.get("amendments"), typed_by_ai=True)},
]


PY_TYPES = {"string": str, "array": list, "object": dict}


def invalid(schema, value, where):
    """First way value breaks the tool's inputSchema (types, required, array items, object properties), else None."""
    if not isinstance(value, PY_TYPES[schema["type"]]):
        return f"{where} must be a{'n' if schema['type'][0] in 'ao' else ''} {schema['type']}"
    if schema["type"] == "array":
        return next((p for i, v in enumerate(value) if (p := invalid(schema["items"], v, f"{where}[{i}]"))), None)
    if schema["type"] == "object":
        missing = [k for k in schema.get("required", ()) if k not in value]
        if missing:
            return f"{where}.{missing[0]} is required"
        return next((p for k, sub in schema.get("properties", {}).items()
                     if k in value and value[k] is not None and (p := invalid(sub, value[k], f"{where}.{k}"))), None)
    return None


def respond(msg):
    """One JSON-RPC request -> response dict (None for notifications)."""
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request: expected a JSON object"}}
    method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if mid is None:
        return None
    if not isinstance(params, dict):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "params must be an object"}}
    if method == "initialize":
        result = {"protocolVersion": params.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                  "serverInfo": {"name": "lc-checker", "version": "0.1.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [{k: v for k, v in t.items() if k != "run"} for t in TOOLS]}
    elif method == "tools/call":
        tool = next((t for t in TOOLS if t["name"] == params.get("name")), None)
        if not tool:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool {params.get('name')}"}}
        args = params.get("arguments") or {}
        problem = invalid(tool["inputSchema"], args, "arguments")
        if problem:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"invalid params: {problem}"}}
        try:
            out = tool["run"](args)
            result = {"content": [{"type": "text", "text": json.dumps(out, default=str)}], "isError": False}
        except Exception as e:
            result = {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            reply = respond(json.loads(line))
        except (ValueError, RecursionError):
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        except Exception as e:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": f"internal error: {type(e).__name__}"}}
        if reply:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
