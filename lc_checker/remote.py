"""Remote MCP over Streamable HTTP (POST /mcp, JSON responses, no SSE or sessions), shared by the Cloudflare Worker
(worker/entry.py) and the local / Docker server (web.py). Same three tools as the stdio server (mcp.respond).

  POST /mcp                                       one JSON-RPC message; bearer token from the company IdP (auth.py)
  GET  /.well-known/oauth-protected-resource[/mcp] RFC 9728 metadata: the authorization server is this host...
  GET  /.well-known/oauth-authorization-server     ...whose RFC 8414 metadata sends the client to the IdP's own
                                                   authorize and token endpoints (the IdP still signs the tokens)

Why the metadata shim: the MCP spec says a client MUST refuse an authorization server whose metadata lacks
code_challenge_methods_supported, and Microsoft Entra ID's OpenID configuration doesn't publish it although Entra
does PKCE with S256. Serving the IdP's endpoints with that field added keeps sign-in direct to the IdP: no codes,
tokens or client secrets pass through this server.

Roles: "reader" lists and calls the three tools; "admin" also gets server_status (auth and binding config, no data).
"""
import json
import time

from . import auth, mcp
from .api import loads

MAX_BODY = 2 * 1024 * 1024
VERSION = "0.1.0"
AS_PATH = "/.well-known/oauth-authorization-server"
METADATA_PATHS = ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp", AS_PATH)

STATUS_TOOL = {"name": "server_status",
               "description": "Admin only. How this server is configured: identity provider, audience, role names, "
                              "JWKS cache, bindings. Contains no documents and no secrets.",
               "inputSchema": {"type": "object", "properties": {}}}


class Reply:
    def __init__(self, status, body=None, headers=None, **fields):
        self.status, self.body, self.headers, self.fields = status, body, headers or {}, fields

    def text(self):
        return "" if self.body is None else json.dumps(self.body, default=str)


def metadata(base, cfg):
    doc = {"resource": f"{base}/mcp", "authorization_servers": [base] if cfg.get("MCP_ISSUER") else [],
           "bearer_methods_supported": ["header"], "resource_name": "lc-checker"}
    if cfg.get("MCP_SCOPES"):
        doc["scopes_supported"] = cfg["MCP_SCOPES"].split()
    return doc


async def as_metadata(base, cfg, fetch_json):
    """RFC 8414 metadata for this host: the IdP's endpoints, plus the PKCE method the MCP spec requires to see."""
    idp = await auth.discovery(cfg, fetch_json)
    doc = {"issuer": base, "authorization_endpoint": idp["authorization_endpoint"], "token_endpoint": idp["token_endpoint"],
           "response_types_supported": ["code"], "grant_types_supported": ["authorization_code", "refresh_token"],
           "code_challenge_methods_supported": idp.get("code_challenge_methods_supported") or ["S256"],
           "token_endpoint_auth_methods_supported": idp.get("token_endpoint_auth_methods_supported") or ["client_secret_post", "none"]}
    if cfg.get("MCP_SCOPES"):
        doc["scopes_supported"] = cfg["MCP_SCOPES"].split()
    return doc


def status(cfg, extra):
    return {"version": VERSION, "issuer": cfg.get("MCP_ISSUER"), "audience": cfg.get("MCP_AUDIENCE"),
            "jwks_url": cfg.get("MCP_JWKS_URL") or "discovered from the issuer",
            "roles": {"reader": cfg.get("MCP_READER_ROLE", "LcChecker.Read"), "admin": cfg.get("MCP_ADMIN_ROLE", "LcChecker.Admin")},
            "dev_token": bool(cfg.get("MCP_DEV_TOKEN")) and cfg.get("LC_ENV") == "dev",
            "jwks_cached": {url: {"age_s": round(time.time() - at), "keys": len(keys)}
                            for url, (at, keys) in auth._jwks.items() if isinstance(keys, list)},
            **extra}


def configured(cfg):
    """OIDC issuer + audience, or the dev token on LC_ENV=dev. Anything else: the remote MCP is off (fails closed)."""
    return bool(cfg.get("MCP_ISSUER") and cfg.get("MCP_AUDIENCE")) or bool(cfg.get("MCP_DEV_TOKEN") and cfg.get("LC_ENV") == "dev")


DISABLED = ("remote MCP is disabled on this server: sign-in (OIDC: MCP_ISSUER and MCP_AUDIENCE) is not configured. "
            "Use the stdio server (python3 -m lc_checker.mcp) or see docs/mcp-auth.md")


def rpc_error(mid, code, message, http=200, **fields):
    return Reply(http, {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}, **fields)


async def handle(method, path, headers, body, cfg, fetch_json, base, extra_status=None, limit=None):
    """One HTTP request -> Reply. headers: lower-cased dict; body: str; base: e.g. https://lc-checker.example.com.
    limit: optional async (user ref or None) -> bool, the rate limiter; None for a refused token (count it per IP)."""
    if (path == "/mcp" or path in METADATA_PATHS) and not configured(cfg):  # every MCP route, so nothing advertises it
        return Reply(503, {"error": DISABLED}, outcome="not_configured")
    if path == AS_PATH:
        if not cfg.get("MCP_ISSUER"):
            return Reply(404, {"error": "no identity provider configured"}, outcome="not_configured")
        try:
            return Reply(200, await as_metadata(base, cfg, fetch_json), outcome="ok")
        except Exception:  # IdP discovery down or malformed
            return Reply(502, {"error": "the identity provider's discovery document is unavailable"}, outcome="server_error",
                         reason="could not fetch the identity provider's discovery document")
    if path in METADATA_PATHS:
        return Reply(200, metadata(base, cfg), outcome="ok")
    if path != "/mcp":
        return Reply(404, {"error": "not found"}, outcome="not_found")
    if method != "POST":  # no server-initiated SSE stream and no sessions to DELETE
        return Reply(405, {"error": "use POST"}, {"Allow": "POST"}, outcome="client_error")
    origin = headers.get("origin")
    if origin and origin.rstrip("/") != base:  # MCP spec: reject cross-site browser calls (DNS rebinding)
        return Reply(403, {"error": "origin not allowed"}, outcome="forbidden")

    challenge = f'Bearer resource_metadata="{base}{METADATA_PATHS[1]}"'
    try:
        role, user = await auth.authenticate(headers, cfg, fetch_json)
    except auth.AuthError as e:
        # no token at all is the discovery handshake: never rate limited, so the client always sees WWW-Authenticate
        if limit and str(e) != "missing bearer token" and not await limit(None):
            return Reply(429, {"error": "too many requests"}, outcome="rate_limited", reason=str(e))
        return Reply(401, {"error": f"unauthorized: {e}"}, {"WWW-Authenticate": challenge + ', error="invalid_token"'},
                     outcome="unauthorized", reason=str(e))
    if role is None:
        return Reply(403, {"error": "forbidden: the token carries neither the reader nor the admin role"},
                     {"WWW-Authenticate": challenge + ', error="insufficient_scope"'}, outcome="forbidden", user=user)
    who = {"role": role, "user": user}
    if limit and not await limit(user):
        return Reply(429, {"error": "too many requests: at most 30 a minute, try again shortly"}, outcome="rate_limited", **who)

    if len(body.encode()) > MAX_BODY:
        return Reply(413, {"error": "request too large (2 MB max)"}, outcome="client_error", **who)
    try:
        msg = loads(body)
    except (ValueError, RecursionError):
        return rpc_error(None, -32700, "parse error", 400, outcome="client_error", **who)
    if isinstance(msg, dict) and msg.get("id") is None:  # notification or a client's response: nothing to send back
        return Reply(202, outcome="ok", rpc=msg.get("method"), **who)

    rpc = msg.get("method") if isinstance(msg, dict) else None
    params = msg.get("params") if isinstance(msg, dict) and isinstance(msg.get("params"), dict) else {}
    tool = params.get("name") if rpc == "tools/call" else None
    who.update(rpc=rpc, tool=tool)
    if tool == STATUS_TOOL["name"]:
        if role != "admin":
            return Reply(403, {"error": "forbidden: server_status needs the admin role"},
                         {"WWW-Authenticate": challenge + ', error="insufficient_scope"'}, outcome="forbidden", **who)
        out = status(cfg, extra_status or {})
        return Reply(200, {"jsonrpc": "2.0", "id": msg["id"], "result": {
            "content": [{"type": "text", "text": json.dumps(out)}], "isError": False}}, outcome="ok", **who)

    reply = mcp.respond(msg)
    if rpc == "tools/list" and role == "admin" and "result" in reply:
        reply["result"]["tools"].append(STATUS_TOOL)
    result = reply.get("result") or {}
    if result.get("isError") or "error" in reply:
        return Reply(200, reply, outcome="rpc_error", **who)
    if tool:
        try:
            who["verdict"] = json.loads(result["content"][0]["text"]).get("verdict")
        except (KeyError, IndexError, ValueError, AttributeError):
            pass
    return Reply(200, reply, outcome="ok", **who)
