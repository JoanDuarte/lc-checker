"""Remote MCP (lc_checker/remote.py + auth.py): token checks, roles, fail-closed config, and a real HTTP session
against lc_checker.web with the throwaway IdP in scripts/dev_idp.py serving discovery + JWKS."""
import asyncio
import io
import json
import sys
import threading
import unittest
import unittest.mock
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import dev_idp  # noqa: E402

from lc_checker import auth, remote  # noqa: E402
from lc_checker.web import Handler  # noqa: E402

KEY = dev_idp.keypair()
OTHER = dev_idp.keypair()  # an attacker's key, same kid
OTHER["kid"] = KEY["kid"]
ISS, AUD = "https://idp.example.com/tenant/v2.0", dev_idp.AUDIENCE
CFG = {"MCP_ISSUER": ISS, "MCP_AUDIENCE": AUD, "MCP_JWKS_URL": "https://idp.example.com/jwks"}
BASE = "https://lc.example.com"
EX = ROOT / "examples"


def tok(roles=("LcChecker.Read",), key=KEY, **kw):
    return dev_idp.token(key, kw.pop("iss", ISS), roles, **kw)


def call(token=None, msg=None, cfg=CFG, method="POST", path="/mcp", headers=None):
    fetched = []

    async def fetch_json(url):
        fetched.append(url)
        return {"keys": [dev_idp.jwk(KEY)]}
    h = {"authorization": f"Bearer {token}"} if token else {}
    h.update(headers or {})
    body = json.dumps(msg or {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    auth._jwks.clear()
    r = asyncio.run(remote.handle(method, path, h, body, cfg, fetch_json, BASE))
    r.fetched = fetched
    return r


class Tokens(unittest.TestCase):
    def test_rejects(self):
        b64 = dev_idp._b64
        cases = {
            "malformed token": "not-a-jwt",
            "bad signature": tok(key=OTHER),
            "wrong issuer": tok(iss="https://evil.example.com"),
            "wrong audience": tok(audience="api://something-else"),
            "expired": tok(ttl=-3600),
            "unsupported alg": b64(json.dumps({"alg": "none", "kid": KEY["kid"]}).encode()) + "." + tok().split(".")[1] + ".",
            "unknown signing key": dev_idp.sign(KEY, {"iss": ISS}, {"alg": "RS256", "kid": "other"}),
        }
        for reason, t in cases.items():
            with self.subTest(reason):
                r = call(t)
                self.assertEqual(r.status, 401)
                self.assertEqual(r.fields["reason"], reason)
                self.assertIn('resource_metadata="https://lc.example.com/.well-known/oauth-protected-resource/mcp"',
                              r.headers["WWW-Authenticate"])
                self.assertNotIn(t, json.dumps(r.body))

    def test_hs256_with_public_key_as_secret(self):
        import hashlib
        import hmac
        h = dev_idp._b64(json.dumps({"alg": "HS256", "kid": KEY["kid"]}).encode())
        p = tok().split(".")[1]
        sig = dev_idp._b64(hmac.new(json.dumps(dev_idp.jwk(KEY)).encode(), f"{h}.{p}".encode(), hashlib.sha256).digest())
        self.assertEqual(call(f"{h}.{p}.{sig}").fields["reason"], "unsupported alg")

    def test_no_token(self):
        r = call()
        self.assertEqual(r.status, 401)
        self.assertTrue(r.headers["WWW-Authenticate"].startswith('Bearer resource_metadata="'))

    def test_roles(self):
        reader, admin = call(tok()), call(tok(["LcChecker.Admin"]))
        self.assertEqual([t["name"] for t in reader.body["result"]["tools"]], ["review_lc_draft", "apply_amendments", "check_presentation"])
        self.assertEqual(len(admin.body["result"]["tools"]), 4)
        status = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "server_status", "arguments": {}}}
        self.assertEqual(call(tok(), status).status, 403)
        out = json.loads(call(tok(["LcChecker.Admin"]), status).body["result"]["content"][0]["text"])
        self.assertEqual((out["issuer"], out["dev_token"]), (ISS, False))
        self.assertEqual(call(tok([])).status, 403)  # signed in, but no role assigned
        self.assertEqual(call(tok([], scp="LcChecker.Read")).status, 200)  # delegated scope instead of app role

    def test_fail_closed(self):
        self.assertEqual(call(tok(), cfg={}).status, 503)  # nothing configured: never open
        dev = "d" * 40
        self.assertEqual(call(dev, cfg={"MCP_DEV_TOKEN": dev}).status, 503)  # dev token without LC_ENV=dev: off
        self.assertEqual(call(dev, cfg={**CFG, "MCP_DEV_TOKEN": dev}).status, 401)
        self.assertEqual(call(dev, cfg={"MCP_DEV_TOKEN": dev, "LC_ENV": "dev"}).status, 200)
        self.assertEqual(call("x" * 8, cfg={"MCP_DEV_TOKEN": "x" * 8, "LC_ENV": "dev"}).status, 401)  # too short to count

    def test_disabled_without_oidc(self):
        """Production without MCP_ISSUER/MCP_AUDIENCE: every MCP route says it is off, with or without a token."""
        for method, path, token in [("POST", "/mcp", tok()), ("POST", "/mcp", None), ("GET", "/mcp", None),
                                    *[("GET", p, None) for p in remote.METADATA_PATHS]]:
            r = call(token, cfg={"MCP_ISSUER": ISS}, method=method, path=path)  # half-configured counts as off
            self.assertEqual((r.status, r.body["error"]), (503, remote.DISABLED), path)
            self.assertNotIn("WWW-Authenticate", r.headers)
        self.assertEqual(call(path="/api/check", cfg={}).status, 404)  # not an MCP route: untouched

    def test_enabled_with_oidc(self):
        """Configured: bearer tokens from the IdP work, no token gets the OAuth challenge, metadata names the IdP."""
        self.assertEqual(call(tok()).status, 200)
        r = call()
        self.assertEqual(r.status, 401)
        self.assertIn("resource_metadata", r.headers["WWW-Authenticate"])
        self.assertEqual(call(path=remote.METADATA_PATHS[1], method="GET").body["authorization_servers"], [BASE])

    def test_idp_down(self):
        async def down(url):
            raise OSError("connection refused")
        auth._jwks.clear()
        r = asyncio.run(remote.handle("POST", "/mcp", {"authorization": f"Bearer {tok()}"}, "{}", CFG, down, BASE))
        self.assertEqual((r.status, r.fields["reason"]), (401, "could not fetch the identity provider's keys"))

    def test_key_rotation_refetches(self):
        rotated = dev_idp.keypair()
        calls = []

        async def fetch_json(url):
            calls.append(url)
            return {"keys": [dev_idp.jwk(rotated)]}
        auth._jwks.clear()
        auth._jwks[CFG["MCP_JWKS_URL"]] = (0, [dev_idp.jwk(KEY)])  # cached an hour ago... well, long ago
        t = dev_idp.token(rotated, ISS, ["LcChecker.Read"])
        self.assertEqual(asyncio.run(auth.authenticate({"authorization": f"Bearer {t}"}, CFG, fetch_json))[0], "reader")
        self.assertEqual(len(calls), 1)


class Transport(unittest.TestCase):
    def test_http_details(self):
        self.assertEqual(call(tok(), method="GET").status, 405)
        self.assertEqual(call(tok(), headers={"origin": "https://evil.example.com"}).status, 403)
        self.assertEqual(call(tok(), {"jsonrpc": "2.0", "method": "notifications/initialized"}).status, 202)
        meta = call(path="/.well-known/oauth-protected-resource/mcp", method="GET")
        self.assertEqual(meta.body["authorization_servers"], [BASE])
        self.assertEqual(meta.body["resource"], "https://lc.example.com/mcp")

    def test_rate_limit_per_signed_in_user(self):
        """claude.ai calls come from Anthropic's servers: one shared IP. Signed-in calls count per user, refused ones per IP."""
        seen = {}

        async def limit(user):
            seen[user] = seen.get(user, 0) + 1
            return seen[user] <= 2

        async def fetch_json(url):
            return {"keys": [dev_idp.jwk(KEY)]}

        def go(t):
            h = {"authorization": f"Bearer {t}"}
            body = '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
            return asyncio.run(remote.handle("POST", "/mcp", h, body, CFG, fetch_json, BASE, None, limit)).status
        alice, bob = tok(sub="alice"), tok(sub="bob")
        self.assertEqual([go(alice) for _ in range(3)] + [go(bob)], [200, 200, 429, 200])
        self.assertEqual([go("junk") for _ in range(3)], [401, 401, 429])
        no_token = asyncio.run(remote.handle("POST", "/mcp", {}, "{}", CFG, fetch_json, BASE, None, limit))
        self.assertEqual(no_token.status, 401)  # the discovery handshake is never rate limited
        self.assertEqual(len(seen), 3)  # alice, bob, and the per-IP bucket for refused tokens

    def test_authorization_server_metadata(self):
        """Entra's OpenID configuration has no code_challenge_methods_supported, so a spec-following MCP client would
        stop; this host's RFC 8414 document adds S256 and sends the client straight to the IdP's endpoints."""
        entra_like = {"issuer": ISS, "authorization_endpoint": ISS + "/oauth2/v2.0/authorize", "token_endpoint": ISS + "/oauth2/v2.0/token",
                      "jwks_uri": ISS + "/keys", "token_endpoint_auth_methods_supported": ["client_secret_post", "client_secret_basic"]}

        async def fetch_json(url):
            self.assertEqual(url, ISS + "/.well-known/openid-configuration")
            return entra_like
        auth._jwks.clear()
        cfg = {**CFG, "MCP_SCOPES": "api://lc-checker/mcp.access"}
        r = asyncio.run(remote.handle("GET", remote.AS_PATH, {}, "", cfg, fetch_json, BASE))
        self.assertEqual(r.body["issuer"], BASE)  # RFC 8414: equals the URL it was fetched from
        self.assertEqual(r.body["code_challenge_methods_supported"], ["S256"])
        self.assertEqual((r.body["authorization_endpoint"], r.body["token_endpoint"]),
                         (entra_like["authorization_endpoint"], entra_like["token_endpoint"]))
        self.assertEqual(r.body["scopes_supported"], ["api://lc-checker/mcp.access"])
        self.assertNotIn("registration_endpoint", r.body)  # no dynamic registration: the client is pre-registered

        async def down(url):
            raise OSError
        auth._jwks.clear()
        self.assertEqual(asyncio.run(remote.handle("GET", remote.AS_PATH, {}, "", cfg, down, BASE)).status, 502)
        self.assertEqual(asyncio.run(remote.handle("GET", remote.AS_PATH, {}, "", {}, down, BASE)).status, 503)  # MCP off
        dev = {"MCP_DEV_TOKEN": "d" * 40, "LC_ENV": "dev"}  # on, but no IdP to point at
        self.assertEqual(asyncio.run(remote.handle("GET", remote.AS_PATH, {}, "", dev, down, BASE)).status, 404)

    def test_tool_call_logs_verdict_not_documents(self):
        draft = (EX / "lead-silver-ore-draft" / "00_mt700_draft.txt").read_text()
        r = call(tok(), {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "review_lc_draft", "arguments": {"mt700": draft}}})
        self.assertEqual(r.fields["verdict"], "DO NOT ACCEPT AS DRAFTED")
        from lc_checker import obs
        line = json.dumps(obs.line("rid", "POST", "/mcp", r.status, 0, **r.fields))
        for secret in (draft[:40], tok()[:40], "dev-user"):
            self.assertNotIn(secret, line)
        self.assertEqual([obs.route(p) for p in ("/mcp", "/assets/x.js", "/api/../etc/passwd", "/.well-known/x")],
                         ["/mcp", "static", "other", "other"])  # arbitrary paths never reach logs or metric indexes
        self.assertEqual([obs.outcome(s) for s in (200, 400, 429, 500)], ["ok", "client_error", "rate_limited", "server_error"])


class LiveHttp(unittest.TestCase):
    """The Docker / local path end to end: discovery doc, JWKS over HTTP, MCP session, one JSON log line each."""

    def test_session(self):
        idp = dev_idp.serve(KEY, 0)
        issuer = f"http://127.0.0.1:{idp.server_address[1]}"
        web = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        web.daemon_threads = False  # so server_close() joins them on every Python version
        for s in (idp, web):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (idp.shutdown(), idp.server_close()))
        url = f"http://127.0.0.1:{web.server_address[1]}"
        env = {"MCP_ISSUER": issuer, "MCP_AUDIENCE": AUD}
        auth._jwks.clear()
        with unittest.mock.patch.dict("os.environ", env), redirect_stdout(io.StringIO()) as logs:
            def post(msg, token):
                req = urllib.request.Request(url + "/mcp", json.dumps(msg).encode(), {"Authorization": f"Bearer {token}",
                                             "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
                try:
                    with urllib.request.urlopen(req) as r:
                        return r.status, json.loads(r.read() or b"null"), r.headers
                except urllib.error.HTTPError as e:
                    return e.code, json.loads(e.read()), e.headers
            code, _, h = post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, "nope")
            self.assertEqual(code, 401)
            meta = h["WWW-Authenticate"].split('resource_metadata="')[1].split('"')[0]
            with urllib.request.urlopen(meta) as r:
                (server,) = json.loads(r.read())["authorization_servers"]
            with urllib.request.urlopen(server + "/.well-known/oauth-authorization-server") as r:
                self.assertEqual(json.loads(r.read())["token_endpoint"], issuer + "/token")  # the IdP's own endpoint
            t = dev_idp.token(KEY, issuer, ["LcChecker.Read"])
            self.assertEqual(post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, t)[0], 200)
            mt700 = sorted((EX / "lead-silver-ore").glob("*.txt"))
            code, out, _ = post({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "check_presentation", "arguments": {
                "mt700": mt700[0].read_text(), "documents": [{"name": p.name, "content": p.read_text()} for p in mt700[1:]]}}}, t)
            self.assertEqual(json.loads(out["result"]["content"][0]["text"])["counts"]["discrepancy"], 4)
            with urllib.request.urlopen(url + "/healthz") as r:
                self.assertEqual(r.status, 200)
            web.shutdown()
            web.server_close()  # joins the handler threads: each logs after sending its response
        lines = [json.loads(x) for x in logs.getvalue().splitlines() if x.startswith("{")]
        self.assertEqual([(x["route"], x["status"]) for x in lines],
                         [("/mcp", 401), ("/.well-known/oauth-protected-resource/mcp", 200), ("/.well-known/oauth-authorization-server", 200), ("/mcp", 200), ("/mcp", 200), ("/healthz", 200)])
        self.assertEqual((lines[4]["tool"], lines[4]["verdict"], lines[4]["role"]), ("check_presentation", "DISCREPANT", "reader"))
        self.assertEqual(lines[0]["reason"], "malformed token")


if __name__ == "__main__":
    unittest.main()
