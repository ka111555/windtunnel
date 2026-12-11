"""Parse a CLI's `--help` text into commands, flags, and exit codes.

The parser targets the common clap/argparse layout: a `Usage:` line, an
optional description, a `Commands:` block, one or more option blocks, and
(for relate) an `Exit codes:` block. A flag entry is a line whose first
non-space character is `-`; its long name is the first `--xxx`, its value
placeholder the following CAPS token, and its summary the text after the gap,
continued by deeper-indented lines.

Everything is read from frozen files under ``corpus/<tool>/cli/``, so the
parse is reproducible and needs none of the tools installed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# A flag line: indented at most 6 spaces (deeper lines are description
# continuations, which may mention other flags), an optional short alias, the
# long name, an optional value that may be `=X`, a bracketed `[=X]`/`[X]`
# suffix, or a following CAPS placeholder, then the description. The gap
# before the description is 2+ spaces, or a single space after a CAPS
# placeholder (`--format MODE Alias of --mode`).
_VAL = r"(\[=?[^\]]*\]|=\S+)?(\s+(\[?[A-Z][A-Z0-9|:=<>/]*\]?))?"
_LEAD = r"^ {0,6}(-\w,\s*)?(--[a-z][a-z0-9-]*)"
_FLAG = re.compile(_LEAD + _VAL + r"(?:\s{2,}|(?<=[A-Z\]])\s)(\S.*)$")
_FLAG_NODESC = re.compile(_LEAD + _VAL + r"\s*$")
_ALIAS = re.compile(r"^Alias of (--[a-z][a-z0-9-]*)")
_PAIR = re.compile(r"^ {0,6}(--[a-z][a-z0-9-]*),\s*(--[a-z][a-z0-9-]*)\s*$")
_NEGATION = re.compile(r"(?<![a-z-])--no-([a-z][a-z0-9-]*)")
_CMD = re.compile(r"^\s{2,}([a-z][a-z0-9-]+)\s{2,}(\S.*)$")
_EXIT = re.compile(r"^\s*(\d+)\s{2,}([a-z_]+):\s*(.*)$")
_SECTION = re.compile(r"^([A-Z][A-Za-z ]+):\s*$")


@dataclass
class Flag:
    name: str
    value: str | None
    summary: str

    @property
    def alias_of(self) -> str | None:
        m = _ALIAS.match(self.summary)
        return m.group(1) if m else None

    @property
    def negates(self) -> str | None:
        m = re.match(r"^Negates (--[a-z][a-z0-9-]*)", self.summary)
        return m.group(1) if m else None


def _add_inline_negations(flags: list[Flag]) -> list[Flag]:
    """`--safe   Refuse ...; --no-safe turns it off` documents a second flag
    inside the first one's text. Materialise it so it is a real Flag."""
    names = {f.name for f in flags}
    extra = []
    for f in flags:
        for m in _NEGATION.finditer(f.summary):
            neg = f"--no-{m.group(1)}"
            if f.name == f"--{m.group(1)}" and neg not in names:
                extra.append(Flag(name=neg, value=None, summary=f"Negates {f.name}"))
                names.add(neg)
    return flags + extra


@dataclass
class Command:
    name: str
    summary: str = ""
    description: str = ""
    flags: list[Flag] = field(default_factory=list)
    has_example: bool = False


@dataclass
class CliSurface:
    commands: list[Command] = field(default_factory=list)
    global_flags: list[Flag] = field(default_factory=list)
    exit_codes: list[tuple[int, str, str]] = field(default_factory=list)  # (code, kind, meaning)


def _parse_flags_and_sections(text: str) -> tuple[list[Flag], list[tuple[str, str]], bool]:
    """Return (flags, subcommands, has_example) from one help document."""
    flags: list[Flag] = []
    subcommands: list[tuple[str, str]] = []
    section = "usage"
    has_example = False
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        m_sec = _SECTION.match(line)
        if m_sec:
            section = m_sec.group(1).strip().lower()
            if "example" in section:
                has_example = True
            i += 1
            continue
        # command rows only inside a Commands section
        if section.startswith("command"):
            mc = _CMD.match(line)
            if mc and not line.strip().startswith("-"):
                subcommands.append((mc.group(1), mc.group(2).strip()))
                i += 1
                continue
        mp = _PAIR.match(line)
        if mp:
            # `--safe, --no-safe` on its own line: a flag and its negation,
            # described on the following deeper-indented lines
            desc: list[str] = []
            j = i + 1
            while j < len(lines) and lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) >= 6 \
                    and not _FLAG.match(lines[j]) and not _SECTION.match(lines[j]):
                desc.append(lines[j].strip())
                j += 1
            flags.append(Flag(name=mp.group(1), value=None, summary=" ".join(desc)))
            flags.append(Flag(name=mp.group(2), value=None, summary=f"Negates {mp.group(1)}"))
            i = j
            continue
        mf = _FLAG.match(line)
        if mf:
            name = mf.group(2)
            value = mf.group(5) or mf.group(3)
            summary = mf.group(6).strip()
            # fold continuation lines (deeper indented, not a new flag/section)
            j = i + 1
            while j < len(lines):
                nxt = lines[j]
                if (
                    not nxt.strip()
                    or _FLAG.match(nxt)
                    or _FLAG_NODESC.match(nxt)
                    or _SECTION.match(nxt)
                    or _CMD.match(nxt)
                ):
                    break
                if len(nxt) - len(nxt.lstrip()) < 6:
                    break
                summary += " " + nxt.strip()
                j += 1
            flags.append(Flag(name=name, value=value, summary=summary))
            i = j
            continue
        mfn = _FLAG_NODESC.match(line)
        if mfn and mfn.group(2):
            # clap-style: the description starts on the next, deeper-indented lines
            desc: list[str] = []
            j = i + 1
            while j < len(lines):
                nxt = lines[j]
                if (not nxt.strip() or _FLAG.match(nxt) or _FLAG_NODESC.match(nxt)
                        or _SECTION.match(nxt) or len(nxt) - len(nxt.lstrip()) < 6):
                    break
                desc.append(nxt.strip())
                j += 1
            flags.append(Flag(name=mfn.group(2), value=mfn.group(5) or mfn.group(3),
                              summary=" ".join(desc)))
            i = j
            continue
        i += 1
    return _add_inline_negations(flags), subcommands, has_example


def _parse_exit_codes(text: str) -> list[tuple[int, str, str]]:
    codes: list[tuple[int, str, str]] = []
    in_block = False
    for line in text.splitlines():
        if line.strip().lower().startswith("exit code"):
            in_block = True
            continue
        if in_block:
            m = _EXIT.match(line)
            if m:
                codes.append((int(m.group(1)), m.group(2), m.group(3).strip()))
            elif line.strip() and not line.startswith(" "):
                in_block = False
    return codes


def parse_cli(cli_dir: str | Path) -> CliSurface:
    cli_dir = Path(cli_dir)
    root = (cli_dir / "_root.txt").read_text()
    g_flags, subcmds, _ = _parse_flags_and_sections(root)
    surface = CliSurface(global_flags=g_flags)

    # Exit codes come from agent-context if present, else the root help.
    ac = cli_dir / "_agent-context.txt"
    surface.exit_codes = _parse_exit_codes(ac.read_text() if ac.exists() else root)

    seen = {name for name, _ in subcmds}
    # Any per-command help file that is not a meta file.
    cmd_files = sorted(
        p for p in cli_dir.glob("*.txt") if not p.name.startswith("_")
    )
    summaries = dict(subcmds)
    for p in cmd_files:
        name = p.stem
        text = p.read_text()
        flags, _, has_ex = _parse_flags_and_sections(text)
        # a command's description is the paragraph after the Usage line(s)
        desc = _description(text)
        surface.commands.append(
            Command(
                name=name,
                summary=summaries.get(name, ""),
                description=desc,
                flags=flags,
                has_example=has_ex,
            )
        )
        seen.discard(name)
    # commands with no dedicated help file still exist (listed in root)
    for name in sorted(seen):
        surface.commands.append(Command(name=name, summary=summaries.get(name, "")))
    return surface


def _description(text: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    started = False
    for line in lines:
        if line.startswith("Usage:") or (
            not started and (not line.strip() or line.lstrip().startswith("relate "))
        ):
            continue
        if _SECTION.match(line):
            break
        if line.strip():
            started = True
            out.append(line.strip())
        elif started:
            break
    return " ".join(out)
