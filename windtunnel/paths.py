"""Where things live: the repo root, the cache, and the relate binary.

Every path is resolved from the package location or an environment variable,
never from the current directory's parent, so the code behaves the same in a
fresh clone, in CI, or in a sandbox.

  WT_CACHE_DIR   cache for embeddings and model files (default: <repo>/.cache)
  RELATE_BIN     the relate CLI under test (default: `relate` on PATH)
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CORPUS = REPO / "corpus"
DATA = REPO / "data"
SKILLS = DATA / "skills"
WEB_DATA = REPO / "web" / "data"


def cache_dir() -> Path:
    path = Path(os.environ.get("WT_CACHE_DIR", REPO / ".cache"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def relate_bin() -> str:
    """The relate CLI: $RELATE_BIN, else `relate` on PATH."""
    env = os.environ.get("RELATE_BIN")
    if env:
        return str(Path(env).resolve())
    found = shutil.which("relate")
    if found:
        return found
    raise FileNotFoundError(
        "relate CLI not found: install it (https://relatedb.ai) or set RELATE_BIN")
