"""Freeze a tool's documentation into corpus/<tool>/docs/.

CLI, MCP, and skill captures for relate are produced by shell (see the README
of scripts/); this script fetches the doc pages named in the ToolSpec. Run
once; the files are committed so the build is reproducible and offline.

    python scripts/capture_corpus.py relate
"""
from __future__ import annotations

import sys
import time
import urllib.request

from windtunnel.ingest.corpus import TOOLS
from windtunnel.paths import CORPUS

UA = "windtunnel/0.1 (+https://github.com/windtunnel)"


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


def main(tool_name: str) -> None:
    spec = TOOLS[tool_name]
    out_dir = CORPUS / tool_name / "docs"
    out_dir.mkdir(parents=True, exist_ok=True)
    for rel in spec.docs_pages:
        dest = out_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            print("skip", rel)
            continue
        url = spec.docs_base + rel
        try:
            text = fetch(url)
        except Exception as e:  # noqa: BLE001
            print("FAIL", rel, e)
            continue
        dest.write_text(text)
        print(f"wrote {rel} ({len(text)} bytes)")
        time.sleep(0.3)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "relate")
