"""Local UI: python -m lc_checker.web  ->  http://127.0.0.1:8700 (the shadcn app in static/, built from ui/)."""
import json
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .api import handle, loads, sample

STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 20 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/sample":
            return self.send(200, sample())
        f = (STATIC / (self.path.split("?")[0].lstrip("/") or "index.html")).resolve()
        if not f.is_file() or STATIC.resolve() not in f.parents:
            f = STATIC / "index.html"  # single-page app
        if not f.is_file():
            return self.send(404, {"error": "UI not built: cd ui && npm install && npm run build"})
        self.send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if size > MAX_BODY:
            return self.send(413, {"error": "upload too large"})
        try:
            return self.send(200, handle(self.path, loads(self.rfile.read(size).decode())))
        except KeyError as e:
            if e.args == (self.path,):
                return self.send(404, {"error": "not found"})
            return self.send(400, {"error": f"missing field {e}"})
        except Exception as e:  # report parse errors to the page instead of a blank 500
            return self.send(400, {"error": f"{type(e).__name__}: {e}"})

    def log_message(self, *a):
        pass


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8700
    print(f"lc-checker on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
