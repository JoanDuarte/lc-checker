"""Build the Cloudflare demo into dist/ (run automatically by wrangler dev/deploy).

dist/worker/  entry.py + the lc_checker package (the Python Worker bundle)
dist/site/    index.html + api/sample (static assets: the page and the preloaded lead-silver-ore case)
"""
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
shutil.rmtree(DIST, ignore_errors=True)
(DIST / "worker" / "lc_checker").mkdir(parents=True)
(DIST / "site" / "api").mkdir(parents=True)

shutil.copy(ROOT / "worker" / "entry.py", DIST / "worker")
for p in (ROOT / "lc_checker").glob("*.py"):
    if p.name not in ("web.py", "__main__.py"):
        shutil.copy(p, DIST / "worker" / "lc_checker")

shutil.copy(ROOT / "lc_checker" / "index.html", DIST / "site" / "index.html")
files = sorted((ROOT / "examples" / "lead-silver-ore").glob("*.txt"))
(DIST / "site" / "api" / "sample").write_text(json.dumps({
    "lc": {"name": files[0].name, "content": files[0].read_text()},
    "docs": [{"name": p.name, "content": p.read_text()} for p in files[1:]],
}))
