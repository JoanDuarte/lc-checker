"""JSON API shared by the local server (web.py) and the Cloudflare Worker (worker/entry.py).

POST /api/check   {lc, docs: [{name, content | base64}], amendments?: [text]}  -> presentation report
POST /api/review  {draft, contract?}                                          -> draft MT700 review
"""
import base64
import json
import re
from itertools import accumulate
from pathlib import Path

from . import check
from .review import review

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


MAX_DEPTH = 16
STRINGS = re.compile(r'"(?:[^"\\]|\\.)*"?')  # closing quote optional: unterminated strings were quadratic
NOT_BRACKETS = re.compile(r"[^\[\]{}]")
DEPTH_STEP = {ord("["): 1, ord("{"): 1, ord("]"): -1, ord("}"): -1}


def content_length(raw):
    """Parse an HTTP Content-Length header value (non-negative ASCII integer), or raise ValueError."""
    s = (raw or "").strip()
    if not s:
        return 0
    if not re.fullmatch(r"[0-9]+", s):
        raise ValueError("invalid Content-Length")
    return int(s)


def loads(text):
    """json.loads that refuses deep nesting first: on the Python Worker (Pyodide) 10,000 nested '[' overflow the
    stack and kill the whole isolate (Cloudflare 1101) instead of raising. Requests here are at most 3 levels deep."""
    brackets = NOT_BRACKETS.sub("", STRINGS.sub("", text))
    if max(accumulate(map(DEPTH_STEP.get, map(ord, brackets))), default=0) > MAX_DEPTH:
        raise ValueError("request JSON is nested too deeply")
    return json.loads(text)


def _text(x, what):
    if not isinstance(x, str):
        raise ValueError(f"{what} must be text")
    return x


def _list(x, what):
    if not isinstance(x, list):
        raise ValueError(f"{what} must be a list")
    return x


def _file(d):
    if not isinstance(d, dict):
        raise ValueError("each document must be {name, content} or {name, base64}")
    name = _text(d.get("name"), "document name")
    if d.get("base64"):
        try:
            return name, base64.b64decode(_text(d["base64"], f"{name}: base64"), validate=True)
        except ValueError:
            raise ValueError(f"{name}: base64 is not valid") from None
    return name, _text(d.get("content"), f"{name}: content")


def handle(path, req, use_llm=None):
    """Untrusted JSON in, report out. Bad input raises ValueError with a message fit to show the user."""
    if path not in ("/api/check", "/api/review"):
        raise KeyError(path)
    if not isinstance(req, dict):
        raise ValueError("request body must be a JSON object")
    if path == "/api/check":
        files = [_file(d) for d in _list(req.get("docs"), "docs")]
        amendments = [_text(a, "each amendment") for a in _list(req.get("amendments") or [], "amendments")]
        return check(_text(req.get("lc"), "lc"), files, use_llm=use_llm, amendments=amendments or None)
    return review(_text(req.get("draft"), "draft"), _text(req.get("contract") or "", "contract") or None)


def sample(root=EXAMPLES):
    """The preloaded cases: presentation + MT707s, and the draft + contract."""
    def files(folder):
        return [{"name": p.name, "content": p.read_text()} for p in sorted((root / folder).glob("*.txt"))]
    pres, draft = files("lead-silver-ore"), files("lead-silver-ore-draft")
    return {"lc": pres[0], "docs": pres[1:], "amendments": files("lead-silver-ore-amendments"),
            "draft": next(f for f in draft if "mt700" in f["name"]), "contract": next(f for f in draft if "contract" in f["name"])}
