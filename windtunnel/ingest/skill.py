"""Split a SKILL.md into addressable lines.

A "skill line" here is a meaningful unit the evolver can keep, drop, or add:
a heading, a paragraph, a bullet, or a fenced code block kept whole. Each
gets a stable id (tool + ordinal) and its section heading, so a patch can
target one unit and the provenance view can show where it came from.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class SkillLine:
    ordinal: int
    text: str
    section: str
    kind: str  # heading | para | bullet | code


def split_skill(path: str | Path) -> list[SkillLine]:
    return split_skill_text(Path(path).read_text())


def split_skill_text(text: str) -> list[SkillLine]:
    units: list[SkillLine] = []
    section = ""
    buf: list[str] = []
    lines = text.splitlines()

    def flush(kind: str) -> None:
        joined = "\n".join(buf).strip()
        if joined:
            units.append(SkillLine(len(units), joined, section, kind))
        buf.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            flush("para")
            buf.append(line)
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                buf.append(lines[i])
                i += 1
            if i < len(lines):
                buf.append(lines[i])
            flush("code")
        elif line.startswith("#"):
            flush("para")
            section = line.lstrip("#").strip()
            buf.append(line)
            flush("heading")
        elif line.strip().startswith(("- ", "* ", "1.")):
            flush("para")
            buf.append(line)
            flush("bullet")
        elif not line.strip():
            flush("para")
        else:
            buf.append(line)
        i += 1
    flush("para")
    return units
