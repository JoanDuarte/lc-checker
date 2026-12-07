"""Cloudflare Python Worker: POST /api/check runs the rules engine. The page and
/api/sample are static assets built by scripts/build_worker.py (see wrangler.toml)."""
import base64
import json

from workers import Response, WorkerEntrypoint

from lc_checker import check

MAX_BODY = 2 * 1024 * 1024


def reply(body, status=200):
    return Response(json.dumps(body), status=status, headers={"Content-Type": "application/json"})


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        if request.method != "POST" or not request.url.endswith("/api/check"):
            return reply({"error": "not found"}, 404)
        text = await request.text()
        if len(text) > MAX_BODY:
            return reply({"error": "upload too large"}, 413)
        try:
            req = json.loads(text)
            files = [(d["name"], base64.b64decode(d["base64"]) if d.get("base64") else d["content"]) for d in req["docs"]]
            # rules only on the public demo: no API key, so PDFs come back as "skipped" notes
            return reply(check(req["lc"], files, use_llm=False))
        except Exception as e:  # show parse errors on the page instead of a blank 500
            return reply({"error": f"{type(e).__name__}: {e}"}, 400)
