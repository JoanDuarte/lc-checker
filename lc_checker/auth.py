"""OAuth 2.1 resource server for the remote MCP (stdlib only, so it runs on CPython and on the Python Worker).

The company IdP (Microsoft Entra ID, Okta, Auth0, any OIDC provider) is the authorization server: it signs in the
user and issues an RS256 JWT access token. This module only verifies that token: signature against the IdP's JWKS,
issuer, audience, expiry, and maps the token's roles to "reader" or "admin". No token storage, no client registry.

Config (environment variables / Worker vars):
  MCP_ISSUER       e.g. https://login.microsoftonline.com/<tenant-id>/v2.0   (required)
  MCP_AUDIENCE     what the token's aud must be; Entra v2 tokens: the API app's client ID (required)
  MCP_JWKS_URL     optional; default: jwks_uri from <issuer>/.well-known/openid-configuration
  MCP_SCOPES       optional; scopes advertised to MCP clients (Entra: api://<app-id>/<scope>)
  MCP_READER_ROLE  default LcChecker.Read    app role (or scope) that may call the tools
  MCP_ADMIN_ROLE   default LcChecker.Admin   app role (or scope) that may also read server_status
  MCP_DEV_TOKEN    a static admin token, honoured only when LC_ENV=dev (local testing without an IdP)
"""
import base64
import hashlib
import hmac
import json
import time

SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")  # DigestInfo(SHA-256), RFC 8017 9.2
LEEWAY = 60  # seconds of clock skew tolerated on exp / nbf
JWKS_TTL, JWKS_MIN_REFRESH = 3600, 300


class AuthError(Exception):
    """Token rejected. The message is safe to log and to return; it never contains the token."""


def b64url(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def rs256_ok(jwk, signing_input, sig):
    """RSASSA-PKCS1-v1_5 with SHA-256: rebuild the whole expected encoded message and compare it in constant time
    (never parse the decrypted signature: that is where Bleichenbacher-style forgeries live)."""
    n, e = int.from_bytes(b64url(jwk["n"]), "big"), int.from_bytes(b64url(jwk["e"]), "big")
    k = (n.bit_length() + 7) // 8
    if k < 256 or len(sig) != k:  # 2048-bit keys at least
        return False
    s = int.from_bytes(sig, "big")
    if s >= n:
        return False
    t = SHA256_PREFIX + hashlib.sha256(signing_input).digest()
    expected = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return hmac.compare_digest(pow(s, e, n).to_bytes(k, "big"), expected)


def verify(token, keys, issuer, audience, now=None):
    """Claims of a valid RS256 JWT, else AuthError. keys: the JWKS "keys" list."""
    now = time.time() if now is None else now
    try:
        h64, p64, s64 = token.split(".")
        header, claims, sig = json.loads(b64url(h64)), json.loads(b64url(p64)), b64url(s64)
    except ValueError:  # wrong shape, bad base64 or bad JSON
        raise AuthError("malformed token") from None
    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise AuthError("malformed token")
    if header.get("alg") != "RS256":  # pinned: no "none", no HS256 with the public key as secret
        raise AuthError("unsupported alg")
    jwk = next((k for k in keys if k.get("kid") == header.get("kid") and k.get("kty") == "RSA"), None)
    if jwk is None:
        raise AuthError("unknown signing key")
    if not rs256_ok(jwk, f"{h64}.{p64}".encode(), sig):
        raise AuthError("bad signature")
    if claims.get("iss") != issuer:
        raise AuthError("wrong issuer")
    aud = claims.get("aud")
    if audience not in (aud if isinstance(aud, list) else [aud]):
        raise AuthError("wrong audience")
    if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] < now - LEEWAY:
        raise AuthError("expired")
    if isinstance(claims.get("nbf"), (int, float)) and claims["nbf"] > now + LEEWAY:
        raise AuthError("not yet valid")
    return claims


def role(claims, cfg):
    """'admin', 'reader' or None. Entra puts app roles in "roles"; other IdPs often use "scope" / "scp"."""
    granted = set(claims.get("roles") or []) if isinstance(claims.get("roles"), list) else set()
    for k in ("scope", "scp"):
        if isinstance(claims.get(k), str):
            granted |= set(claims[k].split())
    if cfg.get("MCP_ADMIN_ROLE", "LcChecker.Admin") in granted:
        return "admin"
    if cfg.get("MCP_READER_ROLE", "LcChecker.Read") in granted:
        return "reader"
    return None


def user_ref(claims):
    """Pseudonymous id for logs: who did it can be traced with the IdP, but no name or e-mail lands in the logs."""
    return hashlib.sha256(f"{claims.get('iss')}|{claims.get('sub')}".encode()).hexdigest()[:12]


_jwks: dict = {}  # url -> (fetched_at, keys or discovery doc); per process / per Worker isolate


async def discovery(cfg, fetch_json, now=None):
    """The IdP's OpenID Connect discovery document, cached for an hour."""
    now = time.time() if now is None else now
    url = cfg["MCP_ISSUER"].rstrip("/") + "/.well-known/openid-configuration"
    hit = _jwks.get(url)
    if not hit or now - hit[0] > JWKS_TTL:
        _jwks[url] = hit = (now, await fetch_json(url))
    return hit[1]


async def signing_keys(cfg, fetch_json, kid, now=None):
    """The IdP's JWKS, cached for an hour; refetched early (at most every 5 min) when a token names an unknown kid,
    which is how key rotation shows up."""
    now = time.time() if now is None else now
    url = cfg.get("MCP_JWKS_URL") or (await discovery(cfg, fetch_json, now))["jwks_uri"]
    hit = _jwks.get(url)
    stale = not hit or now - hit[0] > JWKS_TTL
    rotated = hit and kid not in {k.get("kid") for k in hit[1]} and now - hit[0] > JWKS_MIN_REFRESH
    if stale or rotated:
        _jwks[url] = hit = (now, (await fetch_json(url))["keys"])
    return hit[1]


async def authenticate(headers, cfg, fetch_json, now=None):
    """(role, user_ref) for the request's bearer token, else AuthError. headers: lower-cased dict."""
    auth = headers.get("authorization") or ""
    if not auth.lower().startswith("bearer "):
        raise AuthError("missing bearer token")
    token = auth[7:].strip()
    dev = cfg.get("MCP_DEV_TOKEN")
    if dev and cfg.get("LC_ENV") == "dev" and len(dev) >= 32 and hmac.compare_digest(token.encode(), dev.encode()):
        return "admin", "dev"
    if not (cfg.get("MCP_ISSUER") and cfg.get("MCP_AUDIENCE")):
        raise AuthError("no identity provider configured")
    try:
        kid = json.loads(b64url(token.split(".")[0])).get("kid")
    except (ValueError, AttributeError):
        raise AuthError("malformed token") from None
    try:
        keys = await signing_keys(cfg, fetch_json, kid, now)
    except Exception:  # IdP unreachable or answering junk: reject, never fall open
        raise AuthError("could not fetch the identity provider's keys") from None
    claims = verify(token, keys, cfg["MCP_ISSUER"], cfg["MCP_AUDIENCE"], now)
    return role(claims, cfg), user_ref(claims)
