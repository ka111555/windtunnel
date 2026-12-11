"""A thin, transactional wrapper over the relate Python client.

Everything Windtunnel writes goes through one :class:`Store`, so the graph
lives in a single ``.rl`` file that the relate CLI and the browser WASM build
can both open. Bulk writes use ``UNWIND`` over parameter rows (never string
interpolation), batched and committed as transactions.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import relate

from .schema import EMBED_DIM, SCHEMA_DDL

BATCH = 500


class Store:
    def __init__(self, path: str | Path = ":memory:", *, read_only: bool = False,
                 apply_schema: bool = True):
        self.path = str(path)
        self._conn = relate.connect(self.path, read_only=read_only)
        self._conn.autocommit = True
        if apply_schema and not read_only:
            self.apply_schema()

    # -- lifecycle --------------------------------------------------------
    def apply_schema(self) -> None:
        for stmt in SCHEMA_DDL:
            self._conn.execute(stmt)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- reads ------------------------------------------------------------
    def query(self, cypher: str, params: Mapping[str, Any] | None = None) -> list[dict]:
        cur = self._conn.execute(cypher, dict(params) if params else None)
        return [r.to_dict() for r in cur.fetchall()]

    def one(self, cypher: str, params: Mapping[str, Any] | None = None) -> dict | None:
        rows = self.query(cypher, params)
        return rows[0] if rows else None

    def scalar(self, cypher: str, params: Mapping[str, Any] | None = None) -> Any:
        row = self.one(cypher, params)
        if not row:
            return None
        return next(iter(row.values()))

    # -- writes -----------------------------------------------------------
    def write(self, cypher: str, params: Mapping[str, Any] | None = None) -> dict:
        cur = self._conn.execute(cypher, dict(params) if params else None)
        stats = cur.stats
        if callable(stats):
            stats = stats()
        return stats or {}

    def _batched(self, cypher: str, rows: list[dict]) -> None:
        """Run `cypher` (which must reference $rows) over `rows` in a
        transaction, one batch at a time."""
        if not rows:
            return
        self._conn.autocommit = False
        try:
            for i in range(0, len(rows), BATCH):
                self._conn.execute(cypher, {"rows": rows[i:i + BATCH]})
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            self._conn.autocommit = True

    def merge_nodes(self, label: str, rows: Iterable[Mapping[str, Any]], *,
                    key: str = "id", embed_field: str | None = None) -> int:
        """MERGE one node per row on `key`, SET the rest of the properties.
        If `embed_field` is given, that field is a list stored as a typed
        vector so relate's vector index can rank it."""
        rows = [dict(r) for r in rows]
        if not rows:
            return 0
        props = {k for r in rows for k in r} - {key}
        set_lines = [f"n.{p} = row.{p}" for p in sorted(props) if p != embed_field]
        if embed_field:
            set_lines.append(f"n.{embed_field} = vector(row.{embed_field}, {EMBED_DIM}, FLOAT32)")
        set_clause = ("SET " + ", ".join(set_lines)) if set_lines else ""
        cypher = (
            f"UNWIND $rows AS row "
            f"MERGE (n:{label} {{{key}: row.{key}}}) "
            f"{set_clause}"
        )
        self._batched(cypher, rows)
        return len(rows)

    def merge_rels(self, start_label: str, rel: str, end_label: str,
                   rows: Iterable[Mapping[str, Any]], *,
                   start_key: str = "id", end_key: str = "id",
                   props: Iterable[str] = ()) -> int:
        """MERGE relationships. Each row has `start` and `end` key values and
        any relationship properties named in `props`."""
        rows = [dict(r) for r in rows]
        if not rows:
            return 0
        prop_set = ", ".join(f"r.{p} = row.{p}" for p in props)
        set_clause = f"SET {prop_set}" if prop_set else ""
        cypher = (
            f"UNWIND $rows AS row "
            f"MATCH (a:{start_label} {{{start_key}: row.start}}) "
            f"MATCH (b:{end_label} {{{end_key}: row.end}}) "
            f"MERGE (a)-[r:{rel}]->(b) "
            f"{set_clause}"
        )
        self._batched(cypher, rows)
        return len(rows)

    # -- stats ------------------------------------------------------------
    def counts(self) -> dict[str, int]:
        labels = self.query("CALL db.labels() YIELD label RETURN label ORDER BY label")
        out: dict[str, int] = {}
        for row in labels:
            lbl = row["label"]
            out[lbl] = self.scalar(f"MATCH (n:`{lbl}`) RETURN count(n) AS c")
        out["_relationships"] = self.scalar("MATCH ()-[r]->() RETURN count(r) AS c")
        return out
