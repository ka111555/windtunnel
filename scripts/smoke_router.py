"""Hammer the router: fire many concurrent calls at the frontier and small
models and confirm failover keeps every call succeeding, with a provider
breakdown. Proves the no-rate-limit design before any real trials run.

    python scripts/smoke_router.py 40
"""
from __future__ import annotations

import collections
import concurrent.futures as cf
import sys
import time

from windtunnel.llm.models import FRONTIER, SMALL
from windtunnel.llm.router import LLMRouter

TOOL = {
    "type": "function",
    "function": {
        "name": "bash",
        "description": "Run a shell command.",
        "parameters": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
}


def one(router: LLMRouter, model: str, i: int):
    msgs = [
        {"role": "system", "content": "You are a coding agent. Use the bash tool to answer."},
        {"role": "user", "content": f"Call id {i}: show the current directory listing."},
    ]
    r = router.chat(model, msgs, tools=[TOOL], max_tokens=200)
    return r.backend, r.attempts, bool(r.tool_calls)


def main(n: int) -> None:
    router = LLMRouter()
    for model in (FRONTIER, SMALL):
        by_backend = collections.Counter()
        attempts = collections.Counter()
        tools = 0
        ok = 0
        t0 = time.time()
        with cf.ThreadPoolExecutor(max_workers=10) as pool:
            futs = [pool.submit(one, router, model, i) for i in range(n)]
            for f in cf.as_completed(futs):
                try:
                    backend, att, had_tool = f.result()
                    by_backend[backend] += 1
                    attempts[att] += 1
                    tools += int(had_tool)
                    ok += 1
                except Exception as e:  # noqa: BLE001
                    by_backend[f"FAIL:{type(e).__name__}"] += 1
        dt = time.time() - t0
        print(f"\n== {model}: {ok}/{n} ok in {dt:.1f}s, {tools} made tool calls")
        print("   backends:", dict(by_backend))
        print("   attempts:", dict(sorted(attempts.items())))
    print(f"\nrouter totals: calls={router.calls} failovers={router.failovers}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 20)
