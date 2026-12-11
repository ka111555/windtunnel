"""Text embeddings with BAAI/bge-small-en-v1.5 (384-d), the model relate's
browser cookbook runs, so vectors stored server-side match a query embedded in
the browser. Results are cached on disk by content hash, which makes re-runs
instant and fully offline.

The model is loaded lazily, so importing this module (for the cache, say) does
not pull in onnxruntime.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from ..paths import cache_dir

MODEL = "BAAI/bge-small-en-v1.5"
DIM = 384

_model = None


def _vec_dir() -> Path:
    return cache_dir() / "embeddings"


def _load():
    global _model
    if _model is None:
        os.environ.setdefault("HF_HOME", str(cache_dir() / "hf"))
        from fastembed import TextEmbedding

        _model = TextEmbedding(model_name=MODEL, cache_dir=str(cache_dir() / "fastembed"))
    return _model


def _cache_path(text: str) -> Path:
    h = hashlib.sha1(text.encode("utf-8")).hexdigest()
    return _vec_dir() / h[:2] / f"{h}.json"


def embed(texts: list[str]) -> list[list[float]]:
    """Embed a list of texts, returning one 384-float list each. Cached."""
    out: list[list[float] | None] = [None] * len(texts)
    missing: list[tuple[int, str]] = []
    for i, t in enumerate(texts):
        p = _cache_path(t)
        if p.exists():
            out[i] = json.loads(p.read_text())
        else:
            missing.append((i, t))
    if missing:
        model = _load()
        vecs = list(model.embed([t for _, t in missing]))
        for (i, t), v in zip(missing, vecs, strict=True):
            vec = [float(x) for x in v]
            out[i] = vec
            p = _cache_path(t)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(vec))
    return out  # type: ignore[return-value]


def embed_one(text: str) -> list[float]:
    return embed([text])[0]
