"""The whole Windtunnel pipeline, end to end, in one call.

    scan -> evolve -> prove -> a small-model stumble pass -> predictions -> export

The stumble pass runs a deliberately small model on the held-out tasks so the
graph captures ghost flags and retry spirals (which capable models rarely
produce), populating the ghost leaderboard and the trap-prediction scorecard.
Everything lands in one .rl store and the browser exports.
"""
from __future__ import annotations

import time

from .analyze.blame import link_predictions
from .analyze.traps import detect_all
from .evolve.compiler import evolve
from .evolve.prove import prove
from .graph import Store
from .graph.export import export_cypher, export_report
from .harness.fly import FlyPlan, fly
from .ingest.build import build_tool
from .llm.router import LLMRouter
from .paths import WEB_DATA


def run_pipeline(tool: str, *, store_path: str, relate_bin: str,
                 frontier: str, small: str, stumbler: str,
                 gens: int = 3, seeds: int = 2, with_git: bool = True) -> None:
    t0 = time.time()
    store = Store(store_path)
    router = LLMRouter()

    print("== [1/6] scan: ingest surface + detect traps ==")
    build_tool(store, tool, with_git=with_git)
    detect_all(store, tool)

    print("\n== [2/6] evolve: self-improving skill compiler ==")
    evolve(store, router, tool, relate_bin=relate_bin,
           compiler_model=frontier, eval_models=[small], generations=gens, seeds=seeds)

    print("\n== [3/6] prove: held-out comparison matrix ==")
    card = prove(store, router, tool, relate_bin=relate_bin,
                 frontier=frontier, small=small, seeds=seeds)
    print("  headline:", card["headline"])

    print(f"\n== [4/6] stumble pass: {stumbler} on held-out (captures ghosts) ==")
    plan = FlyPlan(tool=tool, arms=["raw_docs", "shipped_skill"], models=[stumbler],
                   seeds=1, split="heldout", generation=77)
    recs = fly(store, router, plan, relate_bin=relate_bin, max_workers=6)
    print(f"  {len(recs)} stumble trials")

    print("\n== [5/6] blame: link trap predictions ==")
    print("  scorecard:", link_predictions(store, tool))

    print("\n== [6/6] export: browser artifacts ==")
    WEB_DATA.mkdir(parents=True, exist_ok=True)
    n = export_cypher(store, WEB_DATA / "graph.cypher")
    export_report(store, tool, WEB_DATA / "report.json", frontier=frontier, small=small)
    print(f"  exported {n} nodes")
    print(f"\ndone in {time.time() - t0:.0f}s · router calls={router.calls} failovers={router.failovers}")
    store.close()
