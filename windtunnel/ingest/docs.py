"""Chunk tool documentation (markdown) into sections for embedding and
full-text search. Each chunk is one heading plus the prose under it, so a
flag mentioned in the docs can be tied to the exact section that documents
it, and a search can return a section an agent should have read.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_FRONTMATTER = re.compile(r"^---\n.*?\n---\n", re.DOTALL)


@dataclass
class DocChunk:
    ordinal: int
    path: str       # source file, relative
    heading: str
    text: str


def chunk_markdown(path: str | Path, rel: str) -> list[DocChunk]:
    raw = Path(path).read_text()
    raw = _FRONTMATTER.sub("", raw, count=1)
    chunks: list[DocChunk] = []
    heading = ""
    buf: list[str] = []
    ordinal = 0

    def flush() -> None:
        nonlocal ordinal
        body = "\n".join(buf).strip()
        if heading or body:
            text = (f"{heading}\n{body}" if heading else body).strip()
            if text:
                chunks.append(DocChunk(ordinal, rel, heading, text))
                ordinal += 1
        buf.clear()

    for line in raw.splitlines():
        m = _HEADING.match(line)
        if m:
            flush()
            heading = m.group(2).strip()
        else:
            buf.append(line)
    flush()
    return chunks


def chunk_dir(docs_dir: str | Path) -> list[DocChunk]:
    docs_dir = Path(docs_dir)
    out: list[DocChunk] = []
    n = 0
    for p in sorted(docs_dir.rglob("*.md")):
        rel = str(p.relative_to(docs_dir))
        for c in chunk_markdown(p, rel):
            c.ordinal = n
            n += 1
            out.append(c)
    return out
