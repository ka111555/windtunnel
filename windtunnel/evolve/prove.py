"""Prove the evolved skill on held-out tasks it never saw.

Runs the full comparison matrix — raw docs, shipped skill, evolved skill —
across the frontier and the small model, on the held-out split, and writes
every trial to the graph. Links the accepted generation's patches to the
held-out trials that pass with the evolved skill (PROVEN_BY), and returns the
report card plus the headline comparison: the small model with the evolved
skill against the frontier model with raw docs.
"""
from __future__ import annotations

import collections

from ..graph import Store
from ..harness.fly import FlyPlan, delete_trials, fly
from ..llm.router import LLMRouter
from ..paths import SKILLS

PROVE_GEN = 99
ARMS = ["raw_docs", "shipped_skill", "evolved_skill"]


def prove(store: Store, router: LLMRouter, tool: str, *, relate_bin: str,
          frontier: str, small: str, seeds: int = 2, max_workers: int = 4) -> dict:
    evolved = (SKILLS / f"{tool}.evolved.md").read_text()
    # clear any previous held-out prove trials for a clean matrix
    delete_trials(store, tool, PROVE_GEN)

    plan = FlyPlan(tool=tool, arms=ARMS, models=[frontier, small], seeds=seeds,
                   split="heldout", generation=PROVE_GEN)
    fly(store, router, plan, relate_bin=relate_bin, evolved_skill=evolved, max_workers=max_workers)

    _link_proven_by(store, tool)
    return report_card(store, tool, frontier, small)


def _link_proven_by(store: Store, tool: str) -> None:
    gen = store.scalar(
        "MATCH (g:Generation {tool:$t, accepted:true}) WHERE g.n > 0 "
        "RETURN max(g.n)", {"t": tool})
    if gen is None:
        return
    store.write(
        "MATCH (g:Generation {tool:$t, n:$n})-[:PRODUCED]->(p:Patch) "
        "MATCH (tr:Trial {tool:$t, arm:'evolved_skill', split:'heldout', passed:true}) "
        "MERGE (p)-[:PROVEN_BY]->(tr)", {"t": tool, "n": gen})


def report_card(store: Store, tool: str, frontier: str, small: str) -> dict:
    rows = store.query(
        "MATCH (t:Trial {tool:$t, generation:$g}) "
        "RETURN t.arm AS arm, t.model AS model, t.passed AS passed, "
        "t.tokens_total AS tokens, t.n_steps AS steps", {"t": tool, "g": PROVE_GEN})
    cells: dict[tuple[str, str], list] = collections.defaultdict(lambda: [0, 0, 0, 0])
    for r in rows:
        c = cells[(r["model"], r["arm"])]
        c[0] += 1
        c[1] += int(r["passed"])
        c[2] += r["tokens"] or 0
        c[3] += r["steps"] or 0
    card = {}
    for (model, arm), (n, p, tok, st) in cells.items():
        card[f"{model}/{arm}"] = {
            "n": n, "pass_rate": round(p / n, 3) if n else 0,
            "avg_tokens": round(tok / n) if n else 0,
            "avg_steps": round(st / n, 1) if n else 0,
        }
    headline = {
        "small+evolved": card.get(f"{small}/evolved_skill"),
        "frontier+raw_docs": card.get(f"{frontier}/raw_docs"),
        "small+shipped": card.get(f"{small}/shipped_skill"),
        "small+raw_docs": card.get(f"{small}/raw_docs"),
    }
    return {"card": card, "headline": headline, "frontier": frontier, "small": small}
