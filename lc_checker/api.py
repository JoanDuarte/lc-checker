"""JSON API shared by the local server (web.py) and the Cloudflare Worker (worker/entry.py).

POST /api/check   {lc, docs: [{name, content | base64}], amendments?: [text]}  -> presentation report
POST /api/review  {draft, contract?}                                          -> draft MT700 review
"""
import base64
from pathlib import Path

from . import check
from .review import review

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def handle(path, req, use_llm=None):
    if path == "/api/check":
        files = [(d["name"], base64.b64decode(d["base64"]) if d.get("base64") else d["content"]) for d in req["docs"]]
        return check(req["lc"], files, use_llm=use_llm, amendments=req.get("amendments") or None)
    if path == "/api/review":
        return review(req["draft"], req.get("contract") or None)
    raise KeyError(path)


def sample(root=EXAMPLES):
    """The preloaded cases: presentation + MT707s, and the draft + contract."""
    def files(folder):
        return [{"name": p.name, "content": p.read_text()} for p in sorted((root / folder).glob("*.txt"))]
    pres, draft = files("lead-silver-ore"), files("lead-silver-ore-draft")
    return {"lc": pres[0], "docs": pres[1:], "amendments": files("lead-silver-ore-amendments"),
            "draft": next(f for f in draft if "mt700" in f["name"]), "contract": next(f for f in draft if "contract" in f["name"])}
