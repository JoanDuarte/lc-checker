"""Cloudflare Python Worker.

POST /api/check, /api/review   the rules engine for the public demo (no auth, rate limited per IP)
POST /mcp                      remote MCP (Streamable HTTP), OAuth bearer token from the company IdP (lc_checker/auth.py)
GET  /.well-known/oauth-protected-resource[/mcp]   where MCP clients find the IdP

The UI and /api/sample are static assets built by scripts/build_worker.py (see wrangler.toml); their headers are in
_headers. Every request leaves one JSON log line (lc_checker/obs.py) and, if the METRICS binding exists, one
Analytics Engine data point."""
import json
import time
import traceback

from workers import Response, WorkerEntrypoint

from lc_checker import obs, remote
from lc_checker.api import content_length, handle, loads

MAX_BODY = 2 * 1024 * 1024
HEADERS = {
    "Content-Type": "application/json",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}
USED_HEADERS = ("authorization", "origin", "content-length", "cf-ray")
CONFIG = ("MCP_ISSUER", "MCP_AUDIENCE", "MCP_JWKS_URL", "MCP_SCOPES", "MCP_READER_ROLE", "MCP_ADMIN_ROLE",
          "MCP_DEV_TOKEN", "LC_ENV")


def reply(body, status=200, rid="", extra=None):
    text = body if isinstance(body, str) else json.dumps(body, default=str)
    return Response(text, status=status, headers={**HEADERS, "X-Request-Id": rid, **(extra or {})})


def demo_notes(notes):
    return [n.split(": PDF skipped")[0] + ": PDF skipped. AI extraction is off on the public demo: upload the .txt "
            "version, or run lc-checker locally with AI_GATEWAY_API_KEY." if ": PDF skipped" in n else
            n.replace("Set AI_GATEWAY_API_KEY to enable.", "AI is off on the public demo.") for n in notes]


def js_obj(d):
    from js import Object
    from pyodide.ffi import to_js
    return to_js(d, dict_converter=Object.fromEntries)


async def allowed(env, key):
    """Workers Rate Limiting binding (wrangler.toml [[ratelimits]]), 30 a minute per key. No binding: no limit."""
    limiter = getattr(env, "API_LIMITER", None)
    if limiter is None:
        return True
    outcome = await limiter.limit(js_obj({"key": key}))
    return bool(outcome.success)


async def fetch_json(url):
    from js import fetch
    r = await fetch(url)
    if not r.ok:
        raise ValueError(f"{url}: HTTP {r.status}")
    return (await r.json()).to_py()


def record(env, rec):
    """Log line to Workers Logs; data point to Analytics Engine (optional binding: dev and forks work without it)."""
    obs.emit(rec)
    metrics = getattr(env, "METRICS", None)
    if metrics is not None:
        try:
            metrics.writeDataPoint(js_obj({"indexes": [rec["route"]],
                                           "blobs": [rec["route"], rec["outcome"], str(rec["status"]), rec.get("tool") or "",
                                                     rec.get("verdict") or "", rec.get("role") or "", rec.get("reason") or ""],
                                           "doubles": [rec["latency_ms"], rec["status"]]}))
        except Exception:
            traceback.print_exc()


async def api(request, path, rid):
    """The public demo routes, unchanged: (Response, log fields)."""
    try:
        size = content_length(request.headers.get("Content-Length") or request.headers.get("content-length"))
    except ValueError as e:
        return reply({"error": str(e)}, 400, rid), {}
    if size > MAX_BODY:
        return reply({"error": "upload too large (2 MB max)"}, 413, rid), {}
    text = await request.text()
    if len(text.encode()) > MAX_BODY:
        return reply({"error": "upload too large (2 MB max)"}, 413, rid), {}
    try:
        out = handle(path, loads(text), use_llm=False)
    except ValueError as e:
        return reply({"error": str(e)[:300]}, 400, rid), {}
    if "notes" in out:
        out["notes"] = demo_notes(out["notes"])
    return reply(out, 200, rid), {"verdict": out.get("verdict"), "findings": (out.get("counts") or {}).get("discrepancy")}


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        started = time.time()
        headers = {k: v for k in USED_HEADERS if (v := request.headers.get(k))}
        rid = obs.request_id(headers)
        scheme, rest = request.url.split("://", 1)
        base, path = f"{scheme}://{rest.split('/', 1)[0]}", "/" + rest.split("/", 1)[-1].split("?")[0] if "/" in rest else "/"
        fields = {}
        try:
            is_api = request.method == "POST" and path in ("/api/check", "/api/review")
            if is_api:
                if not await allowed(self.env, request.headers.get("CF-Connecting-IP") or "unknown"):
                    resp = reply({"error": "too many requests: at most 30 a minute, try again shortly"}, 429, rid)
                else:
                    resp, fields = await api(request, path, rid)
            elif path == "/mcp" or path in remote.METADATA_PATHS:
                resp, fields = await self.mcp(request, path, headers, base, rid)
            else:
                resp = reply({"error": "not found"}, 404, rid)
        except Exception:
            traceback.print_exc()
            resp = reply({"error": "internal error"}, 500, rid)
        record(self.env, obs.line(rid, request.method, path, resp.status, started, **fields))
        return resp

    async def mcp(self, request, path, headers, base, rid):
        cfg = {k: v for k in CONFIG if isinstance(v := getattr(self.env, k, None), str) and v}
        try:
            size = content_length(headers.get("content-length") or request.headers.get("Content-Length"))
        except ValueError as e:
            return reply({"error": str(e)}, 400, rid), {}
        if size > MAX_BODY:
            return reply({"error": "request too large (2 MB max)"}, 413, rid), {}
        body = await request.text() if request.method == "POST" else ""
        extra = {"bindings": {"rate_limit": getattr(self.env, "API_LIMITER", None) is not None,
                              "analytics_engine": getattr(self.env, "METRICS", None) is not None}}
        ip = request.headers.get("CF-Connecting-IP") or "unknown"

        async def limit(user):
            # after sign-in, per user: claude.ai connectors call from Anthropic's servers, so per IP a whole company
            # would share one budget; refused tokens are counted per IP
            return await allowed(self.env, f"u:{user}" if user else ip)
        r = await remote.handle(request.method, path, headers, body, cfg, fetch_json, base, extra, limit)
        return reply(r.text(), r.status, rid, r.headers), {"outcome": r.fields.pop("outcome", None), **r.fields}
