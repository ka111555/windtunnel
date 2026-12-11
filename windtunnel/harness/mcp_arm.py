"""The MCP arm: drive the tool's MCP tools directly instead of the shell.

Scaffolded, not part of the headline. A faithful MCP arm spawns
`relate serve --mcp stdio --database <trial>/graph.rl` per trial and proxies
`read_cypher` / `write_cypher` / `get_schema` to the model as tools. The
honest comparison is only clean on store-state tasks, because MCP has no
filesystem and so cannot satisfy the answer-file tasks — see FAILURES.md. The
headline uses the CLI arms; this raises clearly if requested so nothing runs a
half-measured MCP comparison by accident.
"""
from __future__ import annotations

from .arms import ArmSetup


def build_mcp_arm(tool: str) -> ArmSetup:
    raise NotImplementedError(
        "the mcp arm is scaffolded but not wired for the headline run; "
        "use the CLI arms (raw_docs, shipped_skill, evolved_skill). See FAILURES.md."
    )
