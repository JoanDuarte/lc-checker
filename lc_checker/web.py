"""Local UI + API + remote MCP: python -m lc_checker.web [port]  ->  http://127.0.0.1:8700 (the shadcn app in static/).

LC_HOST (default 127.0.0.1; the Docker image sets 0.0.0.0) and PORT (default 8700) choose where it listens.
PUBLIC_URL (e.g. https://lc-checker.example.com) is the base advertised to MCP clients when behind a proxy.
POST /mcp needs a bearer token from the configured IdP: see lc_checker/auth.py and docs/mcp-auth.md."""
import asyncio
import json
import mimetypes
import os
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import obs, remote
from .api import handle, loads, sample

STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 20 * 1024 * 1024


async def fetch_json(url):
    def get():
        with urllib.request.urlopen(url, timeout=5) as r:  # the IdP's discovery doc and JWKS: https in production
            return json.loads(r.read())
    return await asyncio.to_thread(get)


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json", headers=None):
        data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body, default=str)).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Request-Id", self.rid)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)
        self.status = code

    def handle_one_request(self):  # one log line per request, whatever the handler does
        self.rid, self.status, self.fields, started = obs.request_id({}), 0, {}, time.time()
        super().handle_one_request()
        if self.status:
            obs.emit(obs.line(self.rid, self.command, self.path.split("?")[0], self.status, started, **self.fields))

    def mcp(self, body=""):
        base = os.environ.get("PUBLIC_URL", "").rstrip("/") or f"http://{self.headers.get('Host', 'localhost')}"
        headers = {k.lower(): v for k, v in self.headers.items()}
        r = asyncio.run(remote.handle(self.command, self.path.split("?")[0], headers, body, dict(os.environ), fetch_json, base))
        self.fields = r.fields
        self.send(r.status, r.text(), headers=r.headers)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/healthz":
            return self.send(200, {"ok": True})
        if path == "/api/sample":
            return self.send(200, sample())
        if path == "/mcp" or path in remote.METADATA_PATHS:
            return self.mcp()
        f = (STATIC / (path.lstrip("/") or "index.html")).resolve()
        if not f.is_file() or STATIC.resolve() not in f.parents:
            f = STATIC / "index.html"  # single-page app
        if not f.is_file():
            return self.send(404, {"error": "UI not built: cd ui && npm install && npm run build"})
        self.send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if size > (remote.MAX_BODY if self.path == "/mcp" else MAX_BODY):
            return self.send(413, {"error": "upload too large"})
        body = self.rfile.read(size).decode(errors="replace")
        if self.path == "/mcp":
            return self.mcp(body)
        try:
            out = handle(self.path, loads(body))
            self.fields = {"verdict": out.get("verdict"), "findings": (out.get("counts") or {}).get("discrepancy")}
            return self.send(200, out)
        except KeyError as e:
            if e.args == (self.path,):
                return self.send(404, {"error": "not found"})
            return self.send(400, {"error": f"missing field {e}"})
        except Exception as e:  # report parse errors to the page instead of a blank 500
            return self.send(400, {"error": f"{type(e).__name__}: {e}"})

    def log_message(self, *a):
        pass


def main():
    host = os.environ.get("LC_HOST", "127.0.0.1")
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", 8700))
    print(f"lc-checker on http://{host}:{port}", flush=True)
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
