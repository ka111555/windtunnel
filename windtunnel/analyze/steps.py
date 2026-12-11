"""Step analysis: turn one shell command an agent ran into blame-ready facts.

This is a pure function of (command, exit code, tool surface), kept separate
from the harness so it can be re-applied to recorded flights when the analysis
improves — the flight record stores every raw command, so old trials never
need to be re-run to benefit from a better analyzer (`windtunnel reanalyze`).

For each invocation of the tool in the command:
  - which subcommand ran (relate's root runner counts as "(global)")
  - real flags, resolved to the Flag node of that subcommand (or a global one)
  - ghost flags: look like flags, defined nowhere in the tool
  - misplaced flags: real for some other subcommand, not this one, and the CLI
    rejected the command with a usage error (exit 2) — evidence, not a guess
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..harness.ghost import extract_invocations
from ..paths import CORPUS

USAGE_ERROR = 2


@dataclass
class Surface:
    tool: str
    flags_by_command: dict[str, set[str]]
    commands: set[str]               # real subcommands (excludes "(global)")
    # every --flag token that appears anywhere in the frozen help text: covers
    # usage-line-only spellings, so a real flag is never counted as a ghost
    vocabulary: set[str] = field(default_factory=set)

    @property
    def all_flags(self) -> set[str]:
        return set().union(*self.flags_by_command.values()) if self.flags_by_command else set()

    def flag_id(self, command: str, name: str) -> str:
        return f"{self.tool}/{command}/{name}"

    def owner(self, name: str, running: str) -> str | None:
        """The command whose Flag node `name` resolves to when `running` runs."""
        if name in self.flags_by_command.get(running, set()):
            return running
        if name in self.flags_by_command.get("(global)", set()):
            return "(global)"
        return None


@dataclass
class StepFacts:
    subcommands: list[str] = field(default_factory=list)
    real_flag_ids: list[str] = field(default_factory=list)
    ghosts: list[tuple[str, str]] = field(default_factory=list)       # (subcommand, text)
    misplaced: list[tuple[str, str]] = field(default_factory=list)    # (subcommand, flag id elsewhere)


def load_surface(store, tool: str, corpus_root: Path = CORPUS) -> Surface:
    rows = store.query(
        "MATCH (c:Command {tool:$t}) OPTIONAL MATCH (c)-[:HAS_FLAG]->(f:Flag) "
        "RETURN c.name AS cmd, collect(f.name) AS flags", {"t": tool})
    by_cmd = {r["cmd"]: set(r["flags"]) for r in rows}
    vocab: set[str] = set()
    cli_dir = Path(corpus_root) / tool / "cli"
    if cli_dir.exists():
        for p in cli_dir.glob("*.txt"):
            vocab.update(re.findall(r"--[a-z][a-z0-9-]+", p.read_text()))
    return Surface(tool=tool, flags_by_command=by_cmd,
                   commands={c for c in by_cmd if c != "(global)"}, vocabulary=vocab)


def analyze_command(command: str, exit_code: int | None, surface: Surface,
                    extra_known: set[str] | None = None) -> StepFacts:
    facts = StepFacts()
    known = surface.all_flags | surface.vocabulary | (extra_known or set())
    for inv in extract_invocations(command, surface.tool, surface.commands):
        facts.subcommands.append(inv.subcommand)
        for name in inv.flags:
            owner = surface.owner(name, inv.subcommand)
            if owner:
                facts.real_flag_ids.append(surface.flag_id(owner, name))
            elif name in known:
                elsewhere = next((c for c, fl in sorted(surface.flags_by_command.items())
                                  if name in fl), None)
                if exit_code == USAGE_ERROR and elsewhere:
                    facts.misplaced.append((inv.subcommand, surface.flag_id(elsewhere, name)))
                # else: an alias or undocumented-but-accepted flag; not blamed
            else:
                facts.ghosts.append((inv.subcommand, name))
    return facts
