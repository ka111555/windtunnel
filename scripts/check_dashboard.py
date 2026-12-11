"""Load the dashboard in a local headless Chromium and report whether the
Relate WASM engine boots and the graph loads. Serves web/ from an in-process
HTTP server so no background process is needed.

    python scripts/check_dashboard.py [--shot out.png]
"""
from __future__ import annotations

import argparse
import functools
import http.server
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"


def serve(port: int) -> http.server.ThreadingHTTPServer:
    handler = functools.partial(_QuietHandler, directory=str(WEB))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".wasm": "application/wasm", ".js": "text/javascript"}

    def log_message(self, *a):  # keep the console clean
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8123)
    ap.add_argument("--shot", default=None)
    args = ap.parse_args()
    httpd = serve(args.port)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1600, "height": 900})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            t0 = time.time()
            page.goto(f"http://127.0.0.1:{args.port}/index.html")
            page.wait_for_function(
                "document.querySelector('#engineBar') && ("
                "document.querySelector('#engineBar').textContent.includes('live') || "
                "document.querySelector('#engineBar').textContent.includes('unavailable') || "
                "document.querySelector('#engineBar').textContent.includes('failed'))",
                timeout=180_000,
            )
            print(f"engine: {page.inner_text('#engineBar')}  ({time.time() - t0:.1f}s)")
            print("hero:", page.inner_text("#heroStat"))
            print("headline cards:", page.locator("#headlineCards .card").count())
            print("console rows:", page.inner_text("#cyMeta"))
            if args.shot:
                page.screenshot(path=args.shot, full_page=False)
                print("screenshot:", args.shot)
            if errors:
                print("page errors:", errors[:5])
            browser.close()
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    main()
