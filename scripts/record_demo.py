"""Record the demo: docs/demo.mp4, docs/web-report.png, docs/cli-report.png.

uv run --with playwright python scripts/record_demo.py   (uses the installed Google Chrome; needs ffmpeg)
"""
import html
import re
import shutil
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lc_checker.__main__ import render  # noqa: E402
from lc_checker import check  # noqa: E402
from lc_checker.web import Handler  # noqa: E402

DOCS = ROOT / "docs"
PORT = 8765
ANSI = {"31": "#ff6b6b", "33": "#f5c451", "32": "#5fd38d", "36": "#6cc6e8", "90": "#8b949e"}


def ansi_to_html(text):
    def span(m):
        codes = m.group(1).split(";")
        color = next((ANSI[c] for c in codes if c in ANSI), "#e6edf3")
        weight = "700" if "1" in codes else "400"
        return f'<span style="color:{color};font-weight:{weight}">{m.group(2)}</span>'
    return re.sub(r"\x1b\[([\d;]+)m(.*?)\x1b\[0m", span, html.escape(text))


def main():
    DOCS.mkdir(exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    sample = sorted((ROOT / "examples/lead-silver-ore").glob("*.txt"))
    report = check(sample[0].read_text(), [(p.name, p.read_text()) for p in sample[1:]], use_llm=False)
    cli = "$ python -m lc_checker examples/lead-silver-ore\n\n" + render(report, color=True)
    term = f"""<html><body style="margin:0;background:#0d1117">
<pre style="margin:0;padding:24px 28px;font:14px/1.5 Menlo,monospace;color:#e6edf3;white-space:pre-wrap">{ansi_to_html(cli)}</pre></body></html>"""

    vids = DOCS / "_video"
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1100, "height": 900})
        page.set_content(term)
        page.screenshot(path=str(DOCS / "cli-report.png"), full_page=True)
        page.close()

        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, record_video_dir=str(vids),
                                  record_video_size={"width": 1280, "height": 800}, color_scheme="light")
        page = ctx.new_page()
        page.goto(f"http://127.0.0.1:{PORT}/")
        page.wait_for_timeout(1500)
        page.click("#sample")
        page.wait_for_timeout(2000)
        page.click("#run")
        page.wait_for_selector(".verdict")
        page.wait_for_timeout(4000)
        page.mouse.move(800, 500)
        for _ in range(6):
            page.mouse.wheel(0, 120)
            page.wait_for_timeout(500)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(DOCS / "web-report.png"), full_page=True)
        page.check(".toggle input")
        page.wait_for_timeout(1000)
        for _ in range(10):
            page.mouse.wheel(0, 200)
            page.wait_for_timeout(400)
        page.wait_for_timeout(1500)
        video = page.video.path()
        ctx.close()
        browser.close()
    server.shutdown()

    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(DOCS / "demo.mp4")], check=True)
    shutil.rmtree(vids)
    print("wrote", *(DOCS / n for n in ("demo.mp4", "web-report.png", "cli-report.png")))


if __name__ == "__main__":
    main()
