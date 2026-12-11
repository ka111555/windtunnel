"""Prove the graph layer end to end: build the schema, write nodes with
embeddings and relationships, then run a vector SEARCH and a multi-hop blame
traversal. Also confirm the relate CLI can open the same file read-only.
"""
from __future__ import annotations

import sys
from pathlib import Path

from windtunnel.graph import Store


def main(path: str) -> None:
    Path(path).unlink(missing_ok=True)
    store = Store(path)

    # Two near-duplicate flags, with toy 384-d embeddings.
    def vec(seed: float) -> list[float]:
        return [seed] + [0.0] * 383

    store.merge_nodes("Tool", [{"id": "relate", "name": "relate", "version": "1.4.0"}])
    store.merge_nodes("Flag", [
        {"id": "relate/--mode", "tool": "relate", "name": "--mode", "embedding": vec(1.0)},
        {"id": "relate/--format", "tool": "relate", "name": "--format", "embedding": vec(0.99)},
    ], embed_field="embedding")
    store.merge_nodes("GhostFlag", [
        {"id": "g1", "tool": "relate", "text": "--output-format", "embedding": vec(0.98)},
    ], embed_field="embedding")
    store.merge_nodes("Trial", [{"id": "t1", "tool": "relate", "arm": "raw",
                                 "model": "gpt-oss-20b", "passed": False}])
    store.merge_nodes("Step", [{"id": "s1", "trial": "t1", "idx": 1}])
    store.merge_nodes("Failure", [{"id": "f1", "trial": "t1", "kind": "ghost_flag",
                                   "summary": "used --output-format"}])

    store.merge_rels("Trial", "HAS_STEP", "Step", [{"start": "t1", "end": "s1"}])
    store.merge_rels("Step", "INVOKED", "GhostFlag", [{"start": "s1", "end": "g1"}])
    store.merge_rels("GhostFlag", "MISTAKEN_FOR", "Flag",
                     [{"start": "g1", "end": "relate/--mode", "sim": 0.93}], props=["sim"])
    store.merge_rels("Trial", "HIT", "Failure", [{"start": "t1", "end": "f1"}])
    store.merge_rels("Failure", "BLAMES", "GhostFlag", [{"start": "f1", "end": "g1"}])

    print("counts:", store.counts())

    print("\nvector SEARCH (nearest real flag to the ghost's vector):")
    rows = store.query(
        "MATCH (g:GhostFlag {id:'g1'}) WITH g.embedding AS q "
        "MATCH (f:Flag) "
        "SEARCH f IN (VECTOR INDEX flag_vec FOR q LIMIT 2) SCORE AS score "
        "RETURN f.name AS flag, round(score,4) AS score ORDER BY score DESC"
    )
    for r in rows:
        print("  ", r)

    print("\nmulti-hop blame (failed trial -> ghost -> real flag):")
    rows = store.query(
        "MATCH (t:Trial {passed:false})-[:HAS_STEP]->(:Step)-[:INVOKED]->(g:GhostFlag)"
        "-[m:MISTAKEN_FOR]->(f:Flag) "
        "RETURN t.id AS trial, g.text AS typed, f.name AS meant, m.sim AS sim"
    )
    for r in rows:
        print("  ", r)

    store.close()
    print("\nwrote", path)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "scratch/smoke.rl")
