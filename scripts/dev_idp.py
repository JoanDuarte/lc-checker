"""A throwaway OIDC identity provider for local testing of the remote MCP (stdlib only; never use it in production).

    python3 scripts/dev_idp.py [port]          # default 8790

It makes a fresh RSA key, serves /.well-known/openid-configuration and /jwks on http://127.0.0.1:<port>, and prints
signed access tokens for a reader, an admin and a user with no role. Point the server at it with
MCP_ISSUER=http://127.0.0.1:<port> and MCP_AUDIENCE=api://lc-checker. It has no login page: it only issues tokens,
so it tests the resource server (signature, issuer, audience, expiry, roles), not the browser sign-in."""
import base64
import hashlib
import json
import secrets
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AUDIENCE = "api://lc-checker"
DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


def _prime(bits):
    while True:
        n = secrets.randbits(bits) | (1 << (bits - 1)) | 1
        if all(n % p for p in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)) and _probable_prime(n):
            return n


def _probable_prime(n, rounds=40):
    d, r = n - 1, 0
    while d % 2 == 0:
        d, r = d // 2, r + 1
    for _ in range(rounds):
        x = pow(secrets.randbelow(n - 3) + 2, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def keypair(bits=2048):
    e = 65537
    while True:
        p, q = _prime(bits // 2), _prime(bits // 2)
        phi = (p - 1) * (q - 1)
        if p != q and phi % e and (p * q).bit_length() == bits:
            return {"n": p * q, "e": e, "d": pow(e, -1, phi), "kid": secrets.token_hex(4)}


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def jwk(key):
    k = (key["n"].bit_length() + 7) // 8
    return {"kty": "RSA", "alg": "RS256", "use": "sig", "kid": key["kid"],
            "n": _b64(key["n"].to_bytes(k, "big")), "e": _b64(key["e"].to_bytes(3, "big"))}


def sign(key, claims, header=None):
    """Compact RS256 JWT (PKCS#1 v1.5)."""
    h = _b64(json.dumps(header or {"alg": "RS256", "typ": "JWT", "kid": key["kid"]}).encode())
    p = _b64(json.dumps(claims).encode())
    k = (key["n"].bit_length() + 7) // 8
    t = DIGEST_INFO + hashlib.sha256(f"{h}.{p}".encode()).digest()
    em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return f"{h}.{p}.{_b64(pow(int.from_bytes(em, 'big'), key['d'], key['n']).to_bytes(k, 'big'))}"


def token(key, issuer, roles=(), audience=AUDIENCE, ttl=3600, sub="dev-user", **extra):
    now = int(time.time())
    return sign(key, {"iss": issuer, "aud": audience, "sub": sub, "iat": now, "nbf": now, "exp": now + ttl,
                      "roles": list(roles), **extra})


def serve(key, port=8790):
    """The IdP on 127.0.0.1:port (0 = any free port); returns the server, call serve_forever(). Its issuer is
    http://127.0.0.1:<bound port>."""
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            issuer = f"http://127.0.0.1:{self.server.server_address[1]}"
            doc = {"/.well-known/openid-configuration": {
                       "issuer": issuer, "jwks_uri": f"{issuer}/jwks", "authorization_endpoint": f"{issuer}/authorize",
                       "token_endpoint": f"{issuer}/token", "response_types_supported": ["code"],
                       "id_token_signing_alg_values_supported": ["RS256"]},
                   "/jwks": {"keys": [jwk(key)]}}.get(self.path)
            data = json.dumps(doc or {"error": "not found"}).encode()
            self.send_response(200 if doc else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), H)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8790
    key, issuer = keypair(), f"http://127.0.0.1:{port}"
    print(f"MCP_ISSUER={issuer}\nMCP_AUDIENCE={AUDIENCE}\n")
    for name, roles in (("reader", ["LcChecker.Read"]), ("admin", ["LcChecker.Admin"]), ("no role", [])):
        print(f"{name} token (1 h):\n{token(key, issuer, roles, ttl=3600, sub=name)}\n")
    print(f"serving discovery + JWKS on {issuer}  (Ctrl-C to stop)", flush=True)
    serve(key, port).serve_forever()


if __name__ == "__main__":
    main()
