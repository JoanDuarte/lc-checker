# lc-checker: web app + JSON API + remote MCP (POST /mcp) in one stdlib-only Python process.
#   docker build -t lc-checker .
#   docker run --rm -p 8700:8700 lc-checker                       # http://localhost:8700
# Remote MCP: add -e MCP_ISSUER=... -e MCP_AUDIENCE=... (docs/mcp-auth.md); without them /mcp answers 503.
FROM python:3.13-alpine

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 LC_HOST=0.0.0.0 PORT=8700

RUN adduser -D -H -u 10001 app
WORKDIR /app
# The engine, the built UI (lc_checker/static) and the sample cases behind "Load sample case". No pip install:
# the rules, the server and the MCP are standard library only. AI extraction (the [ai] extra) is not in the image.
COPY lc_checker/ lc_checker/
COPY examples/ examples/

USER app
EXPOSE 8700
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz', timeout=2)"]
CMD ["python", "-m", "lc_checker.web"]
