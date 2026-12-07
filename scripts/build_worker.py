"""Build the Cloudflare demo into dist/ (run automatically by wrangler dev/deploy).

dist/worker/  entry.py + the lc_checker package (the Python Worker bundle)
dist/site/    the built UI (lc_checker/static) + api/sample (the preloaded cases)
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lc_checker.api import sample  # noqa: E402

DIST = ROOT / "dist"
shutil.rmtree(DIST, ignore_errors=True)
(DIST / "worker" / "lc_checker").mkdir(parents=True)
shutil.copy(ROOT / "worker" / "entry.py", DIST / "worker")
for p in (ROOT / "lc_checker").glob("*.py"):
    if p.name not in ("web.py", "__main__.py", "mcp.py"):
        shutil.copy(p, DIST / "worker" / "lc_checker")

shutil.copytree(ROOT / "lc_checker" / "static", DIST / "site")
(DIST / "site" / "_headers").write_text("""/*
  Content-Security-Policy: default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: no-referrer
""")
(DIST / "site" / "api").mkdir()
(DIST / "site" / "api" / "sample").write_text(json.dumps(sample()))
