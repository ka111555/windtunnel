"""Graph maintenance: find and fix structural damage in the flight record.

`check` reports, `repair` fixes:
  - Steps not owned by a Trial (HAS_STEP) and Failures not owned by one (HIT)
    are orphans left by an earlier delete that missed them; they are removed.
  - Steps and Failures missing their `tool` property get it from their trial.
  - GhostFlags that no remaining Step invokes are stale; they are removed.
"""
from __future__ import annotations

from .store import Store

_CHECKS = {
    "orphan_steps": "MATCH (s:Step) WHERE NOT ()-[:HAS_STEP]->(s) RETURN count(s)",
    "orphan_failures": "MATCH (f:Failure) WHERE NOT ()-[:HIT]->(f) RETURN count(f)",
    "steps_missing_tool": "MATCH (s:Step) WHERE s.tool IS NULL RETURN count(s)",
    "failures_missing_tool": "MATCH (f:Failure) WHERE f.tool IS NULL RETURN count(f)",
    "stale_ghosts": "MATCH (g:GhostFlag) WHERE NOT ()-[:INVOKED]->(g) RETURN count(g)",
}


def check(store: Store) -> dict[str, int]:
    return {name: store.scalar(q) or 0 for name, q in _CHECKS.items()}


def rebuild_vector_indexes(store: Store) -> list[str]:
    """Drop and recreate each vector index whose filter properties differ from
    the schema (e.g. after the Flag index gained `command`)."""
    from .schema import _VECTOR_FILTERS, _VECTOR_LABELS, vector_index_ddl

    current = {r["name"]: r["properties"] for r in store.query(
        "SHOW INDEXES YIELD name, type, properties WHERE type = 'VECTOR' "
        "RETURN name, properties")}
    rebuilt = []
    for label in _VECTOR_LABELS:
        name = f"{label.lower()}_vec"
        want = ["embedding"] + _VECTOR_FILTERS.get(label, ["tool"])
        if current.get(name) != want:
            store.write(f"DROP INDEX {name} IF EXISTS")
            store.write(vector_index_ddl(label))
            rebuilt.append(name)
    return rebuilt


def repair(store: Store) -> dict[str, int]:
    before = check(store)
    store.write("MATCH (s:Step) WHERE NOT ()-[:HAS_STEP]->(s) DETACH DELETE s")
    store.write("MATCH (f:Failure) WHERE NOT ()-[:HIT]->(f) DETACH DELETE f")
    store.write("MATCH (t:Trial)-[:HAS_STEP]->(s:Step) WHERE s.tool IS NULL SET s.tool = t.tool")
    store.write("MATCH (t:Trial)-[:HIT]->(f:Failure) WHERE f.tool IS NULL SET f.tool = t.tool")
    store.write("MATCH (g:GhostFlag) WHERE NOT ()-[:INVOKED]->(g) DETACH DELETE g")
    return {"fixed_" + k: v for k, v in before.items() if v}
