"""Minimal demo UI: python -m lc_checker.web  ->  http://127.0.0.1:8700"""
import base64
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import check

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT.parent / "examples" / "lead-silver-ore"
MAX_BODY = 20 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            return self.send(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        if self.path == "/api/sample":
            files = sorted(SAMPLE.glob("*.txt"))
            return self.send(200, {"lc": {"name": files[0].name, "content": files[0].read_text()},
                                   "docs": [{"name": p.name, "content": p.read_text()} for p in files[1:]]})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/api/check":
            return self.send(404, {"error": "not found"})
        size = int(self.headers.get("Content-Length") or 0)
        if size > MAX_BODY:
            return self.send(413, {"error": "upload too large"})
        try:
            req = json.loads(self.rfile.read(size))
            files = [(d["name"], base64.b64decode(d["base64"]) if d.get("base64") else d["content"]) for d in req["docs"]]
            return self.send(200, check(req["lc"], files))
        except Exception as e:  # report parse errors to the page instead of a blank 500
            return self.send(400, {"error": f"{type(e).__name__}: {e}"})

    def log_message(self, *a):
        pass


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8700
    print(f"lc-checker demo on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
