"""Coerce relate native value objects into plain Python.

The relate client returns typed values (Vector, Node, ...) for rich results.
When we read embeddings back for analysis we want plain float lists, so this
helper normalizes a stored vector regardless of how the client hands it back.
"""
from __future__ import annotations

from typing import Any


def as_list(value: Any) -> list[float]:
    """Return a plain float list from a relate Vector, a list, or None."""
    if value is None:
        return []
    if isinstance(value, list):
        return [float(x) for x in value]
    # relate._native.Vector exposes a `values` sequence and `dimension`.
    if hasattr(value, "dimension"):
        vals = value.values
        if callable(vals):
            vals = vals()
        return [float(x) for x in vals]
    return [float(x) for x in value]
