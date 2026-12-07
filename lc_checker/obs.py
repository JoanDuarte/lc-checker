"""One structured JSON log line per request, shared by the Worker and the local / Docker server.

Logged: request id, method, route, status, latency, outcome, and for MCP the role, a pseudonymous user ref, the
JSON-RPC method, tool and verdict. Never logged: request bodies, document text, tokens, names, e-mails, IPs."""
import json
import time
import uuid

ROUTES = ("/api/check", "/api/review", "/api/sample", "/mcp", "/healthz",
          "/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp",
          "/.well-known/oauth-authorization-server")
FIELDS = ("role", "user", "rpc", "tool", "verdict", "reason", "findings")


def request_id(headers):
    """Cloudflare's ray id when there is one (it ties the line to Cloudflare's own logs), else a fresh id."""
    rid = (headers.get("cf-ray") or "").strip()
    return rid[:64] if rid else uuid.uuid4().hex[:16]


def route(path):
    """Fixed vocabulary so arbitrary paths never land in logs or metric indexes."""
    if path in ROUTES:
        return path
    return "static" if not path.startswith(("/api/", "/mcp", "/.well-known/")) else "other"


def outcome(status):
    return {401: "unauthorized", 403: "forbidden", 404: "not_found", 413: "client_error", 429: "rate_limited",
            503: "not_configured"}.get(status, "ok" if status < 400 else "client_error" if status < 500 else "server_error")


def line(rid, method, path, status, started, **fields):
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "level": "error" if status >= 500 else "info",
           "msg": "request", "request_id": rid, "method": method, "route": route(path), "status": status,
           "latency_ms": round((time.time() - started) * 1000, 1), "outcome": fields.pop("outcome", None) or outcome(status)}
    rec.update({k: v for k, v in fields.items() if k in FIELDS and v is not None})
    return rec


def emit(rec):
    print(json.dumps(rec, separators=(",", ":")), flush=True)
