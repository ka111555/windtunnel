"""Probe each candidate model once: does it answer, does it call tools,
and what rate limits does the provider report in its headers?

    python -m windtunnel.llm.probe nim:moonshotai/kimi-k3.1-pro groq:openai/gpt-oss-120b ...

Writes one JSON line per model to stdout. Header values are copied only for
names that contain "ratelimit" or "retry", so no auth material is recorded.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import sys
import time
import urllib.error
import urllib.request

from .providers import PROVIDERS

TOOL = {
    "type": "function",
    "function": {
        "name": "bash",
        "description": "Run a shell command and return its output.",
        "parameters": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
}


def probe(spec: str) -> dict:
    prov_name, model = spec.split(":", 1)
    prov = PROVIDERS[prov_name]
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a coding agent. Use the bash tool."},
            {"role": "user", "content": "List the files in the current directory."},
        ],
        "tools": [TOOL],
        "tool_choice": "auto",
        "max_tokens": 256,
        "temperature": 0,
    }
    req = urllib.request.Request(
        prov.chat_url(),
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {prov.key()}",
            "Content-Type": "application/json",
            "User-Agent": "windtunnel/0.1 (+https://github.com/windtunnel)",
        },
        method="POST",
    )
    out: dict = {"spec": spec}
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            out["status"] = resp.status
            headers = dict(resp.headers)
            payload = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        out["status"] = e.code
        headers = dict(e.headers)
        out["error"] = e.read().decode(errors="replace")[:300]
        payload = None
    except Exception as e:  # network, timeout
        out["status"] = None
        out["error"] = repr(e)[:300]
        headers, payload = {}, None
    out["latency_s"] = round(time.time() - t0, 2)
    out["limits"] = {
        k.lower(): v
        for k, v in headers.items()
        if "ratelimit" in k.lower() or "retry" in k.lower()
    }
    if payload:
        msg = payload["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        out["tool_call"] = bool(calls)
        out["first_call"] = calls[0]["function"]["arguments"][:120] if calls else None
        out["text"] = (msg.get("content") or "")[:120]
        out["usage"] = payload.get("usage")
    return out


def main(specs: list[str]) -> None:
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        for res in pool.map(probe, specs):
            print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
