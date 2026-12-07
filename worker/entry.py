"""Cloudflare Python Worker: POST /api/check and /api/review run the rules engine. The UI and
/api/sample are static assets built by scripts/build_worker.py (see wrangler.toml)."""
import json

from workers import Response, WorkerEntrypoint

from lc_checker.api import handle

MAX_BODY = 2 * 1024 * 1024


def reply(body, status=200):
    return Response(json.dumps(body, default=str), status=status, headers={"Content-Type": "application/json"})


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        path = "/" + request.url.split("://", 1)[-1].split("/", 1)[-1].split("?")[0]
        if request.method != "POST" or path not in ("/api/check", "/api/review"):
            return reply({"error": "not found"}, 404)
        text = await request.text()
        if len(text) > MAX_BODY:
            return reply({"error": "upload too large"}, 413)
        try:
            # rules only on the public demo: no gateway key, so PDFs come back as "skipped" notes
            return reply(handle(path, json.loads(text), use_llm=False))
        except Exception as e:  # show parse errors on the page instead of a blank 500
            return reply({"error": f"{type(e).__name__}: {e}"}, 400)
