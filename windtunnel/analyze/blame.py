"""Blame analysis: tie failures to the surface elements that caused them,
score the static trap predictions against what agents actually hit, and rank
what the evolver should fix.

Two questions this answers with one graph each:

  prediction scorecard  of the traps we flagged before running a token, how
                        many did a real failure hit? and of the attributable
                        failures, how many did a trap foresee?
  fix targets           which tasks and surface elements are implicated in the
                        most failed trials, so the evolver edits where it
                        matters instead of rewriting at random.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..graph import Store


def link_predictions(store: Store, tool: str) -> dict:
    """Create Trap-[:PREDICTED]->Failure where a trap foresaw a failure, and
    return the scorecard overall and per kind of trap.

    A trap predicts a failure when:
      - convention_gap: an agent typed exactly the ghost the trap named
      - any trap: the failure blames the element the trap is about, or a ghost
        resolved to it, or (confusable_flags) a ghost resolved to its partner
    """
    store.write("MATCH (:Trap {tool:$t})-[p:PREDICTED]->() DELETE p", {"t": tool})
    store.write(
        "MATCH (tr:Trap {tool:$t, kind:'convention_gap'}) "
        "MATCH (g:GhostFlag {tool:$t, text: tr.predicted_ghost})<-[:BLAMES]-(f:Failure) "
        "MERGE (tr)-[:PREDICTED]->(f)", {"t": tool})
    store.write(
        "MATCH (tr:Trap {tool:$t})-[:ABOUT]->(x)<-[:BLAMES]-(f:Failure) "
        "MERGE (tr)-[:PREDICTED]->(f)", {"t": tool})
    store.write(
        "MATCH (tr:Trap {tool:$t})-[:ABOUT]->(x)<-[:MISTAKEN_FOR]-(g:GhostFlag)<-[:BLAMES]-(f:Failure) "
        "WHERE tr.kind <> 'convention_gap' MERGE (tr)-[:PREDICTED]->(f)", {"t": tool})
    store.write(
        "MATCH (tr:Trap {tool:$t, kind:'confusable_flags'})-[:ABOUT]->(:Flag)-[:CONFUSABLE_WITH]-(:Flag)"
        "<-[:MISTAKEN_FOR]-(g:GhostFlag)<-[:BLAMES]-(f:Failure) "
        "MERGE (tr)-[:PREDICTED]->(f)", {"t": tool})
    return scorecard(store, tool)


def scorecard(store: Store, tool: str, generation: int | None = None) -> dict:
    """Precision (traps that some failure hit) and recall (attributable
    failures some trap foresaw), overall and per trap kind. With `generation`,
    only failures from that generation's trials count — the out-of-sample test
    for traps written before those trials ran."""
    gen = "" if generation is None else " AND t.generation = $g"
    params = {"t": tool, "g": generation}
    attributable = store.scalar(
        "MATCH (t:Trial {tool:$t})-[:HIT]->(f:Failure)-[:BLAMES]->() "
        f"WHERE true{gen} RETURN count(DISTINCT f)", params) or 0
    out = {"generation": generation, "attributable_failures": attributable, "by_kind": {}}
    total_hit = total = predicted = 0
    for kind in [r["k"] for r in store.query(
            "MATCH (tr:Trap {tool:$t}) RETURN DISTINCT tr.kind AS k ORDER BY k", params)]:
        n = store.scalar("MATCH (tr:Trap {tool:$t, kind:$k}) RETURN count(tr)", {**params, "k": kind})
        hit = store.scalar(
            "MATCH (tr:Trap {tool:$t, kind:$k})-[:PREDICTED]->(f:Failure)<-[:HIT]-(t:Trial) "
            f"WHERE true{gen} RETURN count(DISTINCT tr)", {**params, "k": kind}) or 0
        caught = store.scalar(
            "MATCH (tr:Trap {tool:$t, kind:$k})-[:PREDICTED]->(f:Failure)<-[:HIT]-(t:Trial) "
            f"WHERE true{gen} RETURN count(DISTINCT f)", {**params, "k": kind}) or 0
        out["by_kind"][kind] = {"traps": n, "traps_hit": hit, "failures_predicted": caught}
        total += n
        total_hit += hit
    predicted = store.scalar(
        "MATCH (:Trap {tool:$t})-[:PREDICTED]->(f:Failure)<-[:HIT]-(t:Trial) "
        f"WHERE true{gen} RETURN count(DISTINCT f)", params) or 0
    out.update({
        "traps_total": total,
        "traps_hit_by_a_failure": total_hit,
        "trap_precision": round(total_hit / total, 3) if total else None,
        "failures_a_trap_predicted": predicted,
        "failure_recall": round(predicted / attributable, 3) if attributable else None,
    })
    return out


@dataclass
class Target:
    kind: str            # "task" | "flag" | "skill_line" | "doc"
    ref: str
    label: str
    failed_trials: int
    detail: str
    evidence: list[str] = field(default_factory=list)


def fix_targets(store: Store, tool: str, split: str = "train", limit: int = 10) -> list[Target]:
    """Rank what the evolver should address, from failed trials in `split`."""
    targets: list[Target] = []

    # Tasks that fail most, with their failure kinds and sample error commands.
    task_rows = store.query(
        "MATCH (t:Trial {tool:$t, split:$s, passed:false})-[:OF_TASK]->(task:Task) "
        "RETURN task.id AS id, task.title AS title, count(DISTINCT t) AS fails "
        "ORDER BY fails DESC", {"t": tool, "s": split})
    for r in task_rows:
        kinds = store.query(
            "MATCH (tr:Trial {task:$id, split:$s, passed:false})-[:HIT]->(f:Failure) "
            "RETURN f.kind AS kind, count(*) AS n ORDER BY n DESC", {"id": r["id"], "s": split})
        # sample failing commands (nonzero exit) from those trials
        cmds = store.query(
            "MATCH (tr:Trial {task:$id, split:$s, passed:false})-[:HAS_STEP]->(st:Step) "
            "WHERE st.exit_code <> 0 RETURN st.command AS cmd, st.exit_code AS code LIMIT 4",
            {"id": r["id"], "s": split})
        targets.append(Target(
            kind="task", ref=r["id"], label=r["title"], failed_trials=r["fails"],
            detail="failure kinds: " + ", ".join(f"{k['kind']}×{k['n']}" for k in kinds),
            evidence=[f"exit {c['code']}: {c['cmd'][:120]}" for c in cmds],
        ))

    # Flags implicated in failed trials (invoked in a failing trial, or a ghost
    # mistaken for them).
    flag_rows = store.query(
        "MATCH (tr:Trial {tool:$t, split:$s, passed:false})-[:HAS_STEP]->(:Step)-[:INVOKED]->(g:GhostFlag)"
        "-[:MISTAKEN_FOR]->(f:Flag) "
        "RETURN f.name AS name, f.command AS cmd, count(DISTINCT tr) AS fails, "
        "collect(DISTINCT g.text)[0..3] AS ghosts ORDER BY fails DESC LIMIT 5",
        {"t": tool, "s": split})
    for r in flag_rows:
        targets.append(Target(
            kind="flag", ref=f"{r['cmd']}/{r['name']}", label=r["name"], failed_trials=r["fails"],
            detail=f"agents typed {r['ghosts']} instead of {r['name']}",
        ))

    targets.sort(key=lambda t: -t.failed_trials)
    return targets[:limit]


def ghost_leaderboard(store: Store, tool: str, limit: int = 10) -> list[dict]:
    """Ghost flags by how often agents typed them, including ghosts with no
    equivalent real flag (resolved to NONE via model intent)."""
    return store.query(
        "MATCH (g:GhostFlag {tool:$t}) "
        "OPTIONAL MATCH (g)-[m:MISTAKEN_FOR]->(x) "
        "OPTIONAL MATCH (:Step)-[inv:INVOKED]->(g) "
        "RETURN g.text AS typed, g.subcommand AS typed_in, "
        "CASE WHEN x IS NULL THEN coalesce(g.fix, 'no equivalent flag') "
        "WHEN x:Command THEN x.name + ' (subcommand)' ELSE x.name END AS meant, "
        "coalesce(x.command, g.subcommand, '') AS cmd, "
        "coalesce(m.how, g.resolved_by, 'unresolved') AS how, "
        "CASE WHEN m IS NULL THEN null ELSE round(m.sim,3) END AS sim, "
        "count(inv) AS times ORDER BY times DESC, sim DESC LIMIT $lim",
        {"t": tool, "lim": limit})
