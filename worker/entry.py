"""Cloudflare Python Worker: POST /api/check and /api/review run the rules engine. The UI and
/api/sample are static assets built by scripts/build_worker.py (see wrangler.toml); their headers are in _headers."""
import json
import traceback

from workers import Response, WorkerEntrypoint

from lc_checker.api import handle, loads

MAX_BODY = 2 * 1024 * 1024
HEADERS = {
    "Content-Type": "application/json",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}


def reply(body, status=200):
    return Response(json.dumps(body, default=str), status=status, headers=HEADERS)


def demo_notes(notes):
    # rules only on the public demo: no gateway key, so PDFs come back as "skipped" notes
    return [n.split(": PDF skipped")[0] + ": PDF skipped. AI extraction is off on the public demo: upload the .txt "
            "version, or run lc-checker locally with AI_GATEWAY_API_KEY." if ": PDF skipped" in n else
            n.replace("Set AI_GATEWAY_API_KEY to enable.", "AI is off on the public demo.") for n in notes]


async def allowed(env, request):
    """Workers Rate Limiting binding, keyed by client IP (wrangler.toml [[ratelimits]]). No binding: no limit."""
    limiter = getattr(env, "API_LIMITER", None)
    if limiter is None:
        return True
    from js import Object
    from pyodide.ffi import to_js
    key = request.headers.get("CF-Connecting-IP") or "unknown"
    outcome = await limiter.limit(to_js({"key": key}, dict_converter=Object.fromEntries))
    return bool(outcome.success)


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        path = "/" + request.url.split("://", 1)[-1].split("/", 1)[-1].split("?")[0]
        if request.method != "POST" or path not in ("/api/check", "/api/review"):
            return reply({"error": "not found"}, 404)
        if not await allowed(self.env, request):
            return reply({"error": "too many requests: at most 30 a minute, try again shortly"}, 429)
        if int(request.headers.get("Content-Length") or 0) > MAX_BODY:  # refuse before reading it into memory
            return reply({"error": "upload too large (2 MB max)"}, 413)
        text = await request.text()
        if len(text.encode()) > MAX_BODY:  # chunked bodies have no Content-Length
            return reply({"error": "upload too large (2 MB max)"}, 413)
        try:
            out = handle(path, loads(text), use_llm=False)
        except ValueError as e:  # bad input (JSONDecodeError is one): say what, never how
            return reply({"error": str(e)[:300]}, 400)
        except Exception:  # a bug: log it, don't show internals
            traceback.print_exc()
            return reply({"error": "internal error checking these documents"}, 500)
        if "notes" in out:
            out["notes"] = demo_notes(out["notes"])
        return reply(out)
