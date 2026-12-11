"""Watch one agent fly, live: `windtunnel trial <task> --arm A --model M`.

Streams every command the agent runs and what came back, as it happens, then
the gate verdict and the token bill. With --record, the same event stream is
written to a JSON file (timestamps included) — the dashboard and the demo video
replay those recordings, so what they show is what actually ran.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from ..analyze.steps import load_surface
from ..graph import Store
from ..llm.router import LLMRouter
from ..paths import REPO, relate_bin
from ..tasks import TASKS
from .arms import build_cli_arm
from .fly import ensure_meta, known_flags, write_trial
from .trial import run_trial

C = {"dim": "\033[2m", "b": "\033[1m", "g": "\033[32m", "r": "\033[31m", "y": "\033[33m",
     "c": "\033[36m", "m": "\033[35m", "x": "\033[0m"}


def _c(color: str, text: str) -> str:
    return f"{C[color]}{text}{C['x']}" if sys.stdout.isatty() or _FORCE_COLOR else text


_FORCE_COLOR = False


def run_live(task_id: str, arm_name: str, model: str, *, store_path: str,
             record: str | None = None, generation: int = 55, write: bool = True,
             force_color: bool = False) -> dict:
    global _FORCE_COLOR
    _FORCE_COLOR = force_color
    task = next((t for t in TASKS if t.id == task_id or t.id.endswith("/" + task_id)), None)
    if task is None:
        raise SystemExit(f"unknown task {task_id!r}; known: {[t.id for t in TASKS]}")
    evolved = None
    if arm_name == "evolved_skill":
        evolved = (REPO / "data" / "skills" / f"{task.tool}.evolved.md").read_text()
    arm = build_cli_arm(arm_name, task.tool, corpus_root=str(REPO / "corpus"), evolved_skill=evolved)

    store = Store(store_path)
    surface = load_surface(store, task.tool)
    extra = known_flags(store, task.tool, corpus_root=str(REPO / "corpus"))
    events: list[dict] = []
    t0 = time.time()

    def out(line: str, kind: str = "line", **data) -> None:
        print(line, flush=True)
        events.append({"t": round(time.time() - t0, 3), "kind": kind, "text": line, **data})

    out(_c("b", f"✈  {task.title}") + _c("dim", f"   [{task.split}] {task.id}"), "header")
    out(_c("dim", f"   arm={arm_name}   model={model}   skill/context={len(arm.system):,} chars"), "meta")

    def on_event(kind: str, data: dict) -> None:
        if kind == "call":
            cmd = data["args"].get("command", json.dumps(data["args"]))
            out(_c("c", "agent ▸ ") + cmd[:240], "call", tokens=data["tokens"])
        elif kind == "result":
            code = data["exit_code"]
            body = data["result"]
            first = ""
            if "stderr:" in body:
                first = body.split("stderr:", 1)[1].strip().splitlines()[0][:160]
            elif "stdout:" in body:
                first = body.split("stdout:", 1)[1].strip().splitlines()[0][:160]
            tag = _c("g", f"  ✓ exit {code}") if code == 0 else _c("r", f"  ✗ exit {code}")
            out(f"{tag}  {_c('dim', first)}", "result", exit_code=code)
        elif kind == "final":
            out(_c("dim", f"agent ■ {data['text'][:160]}"), "final", tokens=data["tokens"])

    rec = run_trial(LLMRouter(), task, arm, model, relate_bin=relate_bin(), surface=surface,
                    extra_known=extra, generation=generation, on_event=on_event)
    verdict = _c("g", "PASS") if rec.passed else _c("r", "FAIL")
    out(f"{_c('b', 'gate')}  {verdict}  {rec.gate_detail}", "gate", passed=rec.passed)
    out(_c("y", f"bill  {rec.tokens_in + rec.tokens_out:,} tokens · {rec.n_steps} commands · "
                f"{rec.wall_ms / 1000:.1f}s"), "bill",
        tokens=rec.tokens_in + rec.tokens_out, steps=rec.n_steps)
    for g in rec.ghost_flags:
        out(_c("m", f"ghost {g} — a flag this tool does not have"), "ghost", ghost=g)

    if write:
        ensure_meta(store, [task], [arm_name])
        write_trial(store, rec, surface)
    store.close()
    result = {"task": task.id, "arm": arm_name, "model": model, "passed": rec.passed,
              "tokens": rec.tokens_in + rec.tokens_out, "steps": rec.n_steps,
              "wall_s": round(rec.wall_ms / 1000, 1), "events": events}
    if record:
        Path(record).parent.mkdir(parents=True, exist_ok=True)
        Path(record).write_text(json.dumps(result, indent=1))
    return result
