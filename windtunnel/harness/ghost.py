"""Find the flags an agent used in a shell command, and split them into real
flags and "ghost" flags — ones that look like flags but the tool does not
define. A ghost flag is the clearest sign an agent guessed wrong.

Each ghost is resolved to what the agent most likely meant, in two steps:

  1. Subcommand-as-flag: `relate --database g.rl --info` is an agent reaching
     for the `info` *subcommand*. If the ghost's name is a subcommand, that is
     the answer (exact, not a guess).
  2. Otherwise, the nearest real flag by embedding, searched only among the
     flags of the subcommand the agent was running (plus global options), so a
     ghost in `relate query ...` is never matched to a flag of `relate pull`.
"""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass

_FLAGLIKE = re.compile(r"^--[a-z][a-z0-9-]*$")
_SEPARATORS = {"|", "&&", "||", ";", ">", ">>", "<", "2>", "2>&1"}


@dataclass
class Invocation:
    subcommand: str        # the tool subcommand, or "(global)" for the root runner
    flags: list[str]       # long flags passed to it, in order, de-duplicated


def extract_invocations(command: str, tool: str, subcommands: set[str]) -> list[Invocation]:
    """Every invocation of `tool` in a shell command line, with its subcommand
    and long flags. Tokens after a shell separator belong to another program,
    so flags to `grep` or `jq` in a pipe are never attributed to the tool."""
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        tokens = command.split()
    out: list[Invocation] = []
    cur: Invocation | None = None
    for tok in tokens:
        if tok in _SEPARATORS or tok.endswith(";"):
            if cur:
                out.append(cur)
            cur = None
            continue
        if tok.split("/")[-1] == tool and cur is None:
            cur = Invocation("(global)", [])
            continue
        if cur is None:
            continue
        name = tok.split("=", 1)[0]
        if _FLAGLIKE.match(name):
            if name not in cur.flags:
                cur.flags.append(name)
        elif cur.subcommand == "(global)" and not cur.flags and tok in subcommands:
            cur.subcommand = tok
    if cur:
        out.append(cur)
    return out


def extract_flags(command: str, tool: str, subcommands: set[str] | None = None) -> list[str]:
    """All long flags passed to `tool` in a command (flattened)."""
    flags: list[str] = []
    for inv in extract_invocations(command, tool, subcommands or set()):
        flags += [f for f in inv.flags if f not in flags]
    return flags


def classify(flags: list[str], known: set[str]) -> tuple[list[str], list[str]]:
    real = [f for f in flags if f in known]
    ghost = [f for f in flags if f not in known]
    return real, ghost


def subcommand_for_ghost(ghost: str, subcommands: set[str]) -> str | None:
    """`--info` -> `info` when `info` is a subcommand: the agent passed a
    subcommand as if it were an option."""
    name = ghost.lstrip("-")
    return name if name in subcommands else None
