"""Export the graph so the browser can run the real Relate engine on it.

Two artifacts:
  graph.cypher   a seed script that rebuilds the graph in relate-wasm in the
                 browser — every node and relationship, with Flag embeddings
                 kept as typed vectors (and the flag vector index recreated) so
                 the live ghost-flag search runs client-side on real data.
  report.json    precomputed metrics (report card, scorecard, evolve history,
                 trap and ghost tables) for instant display without queries.

Only Flag embeddings are exported; doc/skill/mcp embeddings are dropped from the
seed because the browser does not search them, which keeps the seed small.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from ..paths import WEB_DATA
from .store import Store
from .values import as_list

EMBED_LABELS = {"Flag"}  # labels whose embedding we keep in the browser seed


def _lit(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return "null"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_lit(x) for x in v) + "]"
    if isinstance(v, dict):
        return _lit_map(v)
    if hasattr(v, "dimension"):  # a relate Vector outside EMBED_LABELS
        return _lit(as_list(v))
    s = str(v).replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "")
    return f"'{s}'"


NODE_BATCH = 150
REL_BATCH = 400
TEXT_CAP = 400  # long text (doc bodies, commands) is capped in the browser seed


def _cap(v):
    return v[:TEXT_CAP] if isinstance(v, str) and len(v) > TEXT_CAP else v


def export_cypher(store: Store, path: str | Path) -> int:
    """Write a seed script that rebuilds the graph in relate-wasm.

    Batched: one `UNWIND [...] AS p CREATE (n:Label) SET n = p` per chunk of
    nodes and one `UNWIND ... MATCH ... CREATE` per chunk of relationships,
    after uniqueness constraints so every MATCH is an index lookup. That loads
    an order of magnitude faster than one statement per element.
    """
    from .schema import _UNIQUE_ID, vector_index_ddl

    labels = [r["label"] for r in store.query("CALL db.labels() YIELD label RETURN label ORDER BY label")]
    out: list[str] = ["// Windtunnel graph seed - rebuilds in relate-wasm in the browser."]
    for label in labels:
        if label in _UNIQUE_ID:
            out.append(f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS "
                       f"FOR (n:{label}) REQUIRE n.id IS UNIQUE;")
    out.append(vector_index_ddl("Flag") + ";")

    n = 0
    for label in labels:
        rows = [dict(r["props"]) for r in store.query(
            f"MATCH (n:`{label}`) RETURN properties(n) AS props ORDER BY n.id")]
        for i in range(0, len(rows), NODE_BATCH):
            chunk = rows[i:i + NODE_BATCH]
            if label in EMBED_LABELS:
                items = []
                for props in chunk:
                    emb = props.pop("embedding", None)
                    pmap = {k: _cap(v) for k, v in props.items()}
                    emb_lit = _lit(as_list(emb) if emb is not None else None)
                    items.append("{p: " + _lit_map(pmap) + ", e: " + emb_lit + "}")
                out.append(f"UNWIND [{', '.join(items)}] AS row CREATE (n:`{label}`) "
                           f"SET n = row.p, n.embedding = vector(row.e, 384, FLOAT32);")
            else:
                items = []
                for props in chunk:
                    props.pop("embedding", None)
                    items.append(_lit_map({k: _cap(v) for k, v in props.items()}))
                out.append(f"UNWIND [{', '.join(items)}] AS p CREATE (n:`{label}`) SET n = p;")
            n += len(chunk)

    rels = store.query(
        "MATCH (a)-[r]->(b) RETURN labels(a)[0] AS la, a.id AS a, type(r) AS t, "
        "labels(b)[0] AS lb, b.id AS b, properties(r) AS p ORDER BY t, la, lb")
    groups: dict[tuple[str, str, str], list[dict]] = {}
    for r in rels:
        if r["a"] is None or r["b"] is None:
            continue
        groups.setdefault((r["la"], r["t"], r["lb"]), []).append(r)
    for (la, t, lb), items in groups.items():
        for i in range(0, len(items), REL_BATCH):
            chunk = items[i:i + REL_BATCH]
            lit = ", ".join("{a: " + _lit(r["a"]) + ", b: " + _lit(r["b"]) + ", p: "
                            + _lit_map(r["p"] or {}) + "}" for r in chunk)
            out.append(f"UNWIND [{lit}] AS r MATCH (a:`{la}` {{id: r.a}}) MATCH (b:`{lb}` {{id: r.b}}) "
                       f"CREATE (a)-[x:`{t}`]->(b) SET x = r.p;")
    Path(path).write_text("\n".join(out) + "\n")
    return n


def _lit_map(m: dict) -> str:
    return "{" + ", ".join(f"`{k}`: {_lit(v)}" for k, v in sorted(m.items()) if v is not None) + "}"


def export_report(store: Store, tool: str, path: str | Path, *,
                  frontier: str = "nemotron-ultra", small: str = "nemotron-lightning",
                  prove_gen: int = 99, extra: dict | None = None) -> dict:
    from ..analyze.blame import ghost_leaderboard, scorecard

    report: dict = {"tool": tool, "frontier": frontier, "small": small}
    report["counts"] = store.counts()
    report["report_card"], report["headline"] = _report_card(store, tool, frontier, small, prove_gen)
    report["provenance"] = _provenance(store, tool)
    report["scorecard"] = scorecard(store, tool)  # PREDICTED edges are written by `blame`
    report["scorecard_out_of_sample"] = scorecard(store, tool, OUT_OF_SAMPLE_GEN)
    report["traps"] = store.query(
        "MATCH (tr:Trap {tool:$t}) OPTIONAL MATCH (tr)-[:PREDICTED]->(f:Failure) "
        "RETURN tr.kind AS kind, tr.severity AS severity, tr.detail AS detail, "
        "tr.predicted_ghost AS predicted_ghost, count(f) AS hits "
        "ORDER BY hits DESC, tr.severity DESC", {"t": tool})
    report["blame_chains"] = blame_chains(store, tool)
    flights = WEB_DATA / "flights" / "index.json"
    report["flights"] = json.loads(flights.read_text()) if flights.exists() else []
    report["ghosts"] = ghost_leaderboard(store, tool, limit=20)
    report["generations"] = store.query(
        "MATCH (g:Generation {tool:$t}) RETURN g.n AS n, g.train_pass AS train_pass, "
        "g.train_tokens AS train_tokens, g.accepted AS accepted, g.is_shipped AS is_shipped, "
        "g.skill_chars AS skill_chars ORDER BY g.n", {"t": tool})
    report["confusable"] = store.query(
        "MATCH (a:Flag)-[r:CONFUSABLE_WITH]->(b:Flag) WHERE a.tool=$t "
        "RETURN a.command AS cmd, a.name AS a, b.name AS b, round(r.sim,3) AS sim "
        "ORDER BY r.sim DESC", {"t": tool})
    if extra:
        report.update(extra)
    Path(path).write_text(json.dumps(report, indent=2, default=str))
    return report


def _report_card(store: Store, tool: str, frontier: str, small: str, gen: int):
    import collections
    rows = store.query(
        "MATCH (t:Trial {tool:$t, generation:$g}) RETURN t.model AS model, t.arm AS arm, "
        "t.passed AS passed, t.tokens_total AS tokens, t.n_steps AS steps", {"t": tool, "g": gen})
    cells = collections.defaultdict(lambda: [0, 0, 0, 0])
    for r in rows:
        c = cells[(r["model"], r["arm"])]
        c[0] += 1
        c[1] += int(r["passed"])
        c[2] += r["tokens"] or 0
        c[3] += r["steps"] or 0
    card = {}
    for (model, arm), (n, p, tok, st) in cells.items():
        lo, hi = wilson(p, n)
        card[f"{model}/{arm}"] = {"model": model, "arm": arm, "n": n, "passed": p,
                                  "pass_rate": round(p / n, 3) if n else 0,
                                  "ci95": [round(lo, 3), round(hi, 3)],
                                  "avg_tokens": round(tok / n) if n else 0,
                                  "avg_steps": round(st / n, 1) if n else 0}
    headline = {
        "small_evolved": card.get(f"{small}/evolved_skill"),
        "frontier_raw": card.get(f"{frontier}/raw_docs"),
        "small_shipped": card.get(f"{small}/shipped_skill"),
        "small_raw": card.get(f"{small}/raw_docs"),
    }
    return card, headline


def _provenance(store: Store, tool: str) -> list[dict]:
    gen = store.scalar(
        "MATCH (g:Generation {tool:$t, accepted:true}) WHERE g.n > 0 RETURN max(g.n)", {"t": tool})
    if gen is None:
        return []
    return store.query(
        "MATCH (g:Generation {tool:$t, n:$n})-[:PRODUCED]->(p:Patch) "
        "OPTIONAL MATCH (p)-[:TARGETS]->(task:Task) "
        "OPTIONAL MATCH (p)-[:PROVEN_BY]->(tr:Trial {passed:true}) "
        "RETURN p.summary AS summary, collect(DISTINCT task.title) AS addresses, "
        "count(DISTINCT tr) AS proven_heldout ORDER BY proven_heldout DESC",
        {"t": tool, "n": gen})


OUT_OF_SAMPLE_GEN = 78  # trials flown after the convention-gap traps were written


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a pass rate k/n (95% by default)."""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return max(0.0, c - h), min(1.0, c + h)


def blame_chains(store: Store, tool: str) -> list[dict]:
    """Every ghost flag, followed through the graph to the help source and the
    commit that last changed it:
      Step -INVOKED-> GhostFlag -PASSED_TO-> Command -LAST_CHANGED_IN-> Commit
      GhostFlag -MISTAKEN_FOR-> Flag|Command   (what the agent meant)"""
    return store.query(
        "MATCH (t:Trial)-[:HAS_STEP]->(s:Step)-[:INVOKED]->(g:GhostFlag {tool:$t})"
        "-[:PASSED_TO]->(c:Command)-[lc:LAST_CHANGED_IN]->(cm:Commit) "
        "OPTIONAL MATCH (g)-[m:MISTAKEN_FOR]->(x) "
        "OPTIONAL MATCH (tr:Trap)-[:PREDICTED]->(:Failure)-[:BLAMES]->(g) "
        "WITH g, c, lc, cm, x, m, collect(DISTINCT tr.kind) AS predicted_by, "
        "count(DISTINCT t) AS trials, collect(DISTINCT t.model) AS models, "
        "head(collect(s.command)) AS example "
        "RETURN g.text AS ghost, g.subcommand AS passed_to, trials, models, example, "
        "g.intent AS intent, g.fix AS fix, g.resolved_by AS resolved_by, "
        "CASE WHEN x IS NULL THEN null WHEN x:Command THEN x.name + ' (subcommand)' "
        "ELSE x.name END AS meant, m.how AS how, "
        "lc.path AS help_source, cm.sha AS commit, cm.subject AS commit_subject, "
        "cm.author AS commit_author, cm.date AS commit_date, cm.url AS commit_url, "
        "predicted_by ORDER BY trials DESC", {"t": tool})
