"""The Windtunnel graph schema: the ontology, and the DDL that enforces it.

The graph has two halves that meet at the blame edges:

  1. The *tool surface* an agent sees — commands, flags, exit codes, MCP tools,
     doc chunks and skill lines — each tied by provenance to the git commit
     that last changed it.
  2. The *flight record* of what agents did — tasks, arms, trials, steps and
     failures — plus the statically-predicted traps and the patches the
     evolver writes.

Blame edges (`:BLAMES`, `:MISTAKEN_FOR`, `:INVOKED`, `:READ`, `:PROVEN_BY`)
join the two halves, so one Cypher traversal runs from a failed trial to the
exact flag or doc line that caused it and the commit that introduced it. That
traversal is the project: it is what a log table cannot do.

Every DDL statement here was verified against relate 1.4.0.
"""
from __future__ import annotations

EMBED_DIM = 384  # BAAI/bge-small-en-v1.5, the model relate's browser cookbook runs

# Human- and agent-readable description of the model. Printed by
# `windtunnel schema` and embedded in the dashboard "how to read this" panel.
ONTOLOGY: dict[str, dict] = {
    "nodes": {
        "Tool": "A developer tool under test (e.g. relate, duckdb, git).",
        "Surface": "One integration surface of a tool: cli, mcp, docs, or skill.",
        "Command": "A CLI (sub)command an agent can run.",
        "Flag": "A CLI flag/option. Carries a bge-small embedding of its name+summary.",
        "ExitCode": "A documented exit code and its meaning.",
        "MCPTool": "A tool exposed over MCP, with its JSON input schema and token size.",
        "SkillLine": "A paragraph of the tool's SKILL.md. Embedded for semantic recall.",
        "DocChunk": "A section of the tool's docs. Embedded and full-text indexed.",
        "Commit": "A git commit that last changed a doc chunk, skill line, or flag.",
        "GhostFlag": "A flag an agent invoked that does not exist; matched to the nearest real Flag.",
        "Trap": "A statically-predicted agent trap found before any trial runs.",
        "Task": "A frozen evaluation task with a deterministic gate. split=train|heldout.",
        "Arm": "A harness configuration: raw-docs, mcp, shipped-skill, evolved-skill.",
        "Trial": "One agent run of one task under one arm and model. Records tokens, steps, pass/fail.",
        "Step": "One tool call inside a trial, with the command, exit code, and output size.",
        "Failure": "A failure observed in a trial (ghost flag, wrong exit handling, retry spiral, ...).",
        "Patch": "A SKILL.md edit the evolver made, aimed at a trap or failure.",
        "Generation": "One round of the evolution loop, with its train/held-out pass rates.",
    },
    "relationships": {
        "HAS_SURFACE": "(Tool)->(Surface)",
        "HAS_COMMAND": "(Tool)->(Command)",
        "HAS_FLAG": "(Command)->(Flag)",
        "EXITS_WITH": "(Command)->(ExitCode)  documented exit code",
        "HAS_MCP_TOOL": "(Tool)->(MCPTool)",
        "HAS_SKILL_LINE": "(Tool)->(SkillLine)",
        "HAS_DOC": "(Tool)->(DocChunk)",
        "DEFINED_IN": "(Flag)->(DocChunk|SkillLine)  where the flag is documented",
        "LAST_CHANGED_IN": "(DocChunk|SkillLine|Flag|Command)->(Commit)  provenance",
        "CONFUSABLE_WITH": "(Flag)-[{sim}]->(Flag)  near-duplicate flags (a trap)",
        "ALIAS_OF": "(Flag)->(Flag)  e.g. --format is an alias of --mode",
        "PASSED_TO": "(GhostFlag)->(Command)  the subcommand the ghost was passed to",
        "MISTAKEN_FOR": "(GhostFlag)-[{sim, how}]->(Flag|Command)  what the agent meant: "
                        "a subcommand typed as a flag (how='subcommand'), else the nearest "
                        "flag of the subcommand it ran (how='nearest')",
        "ABOUT": "(Trap)->(Flag|Command|MCPTool|ExitCode|DocChunk)",
        "OF_TASK": "(Trial)->(Task)",
        "USED_ARM": "(Trial)->(Arm)",
        "HAS_STEP": "(Trial)->(Step)",
        "RAN": "(Step)->(Command)",
        "INVOKED": "(Step)->(Flag|GhostFlag)",
        "READ": "(Step)->(DocChunk|SkillLine)  context consulted or supplied",
        "HIT": "(Trial)->(Failure)",
        "BLAMES": "(Failure)->(Flag|GhostFlag|DocChunk|SkillLine|ExitCode|MCPTool)  "
                  "a ghost_flag failure blames its GhostFlag; misplaced_flag blames the Flag "
                  "of the command it really belongs to",
        "PREDICTED": "(Trap)->(Failure)  a trap that a later trial actually hit",
        "TARGETS": "(Patch)->(Trap|Failure)",
        "ADDS": "(Patch)->(SkillLine)",
        "PROVEN_BY": "(Patch)->(Trial)  held-out trials that validate the patch's generation",
        "PRODUCED": "(Generation)->(Patch)",
    },
}

# Primary-key labels: one uniqueness constraint each (also creates a range index).
_UNIQUE_ID = [
    "Tool", "Surface", "Command", "Flag", "ExitCode", "MCPTool", "SkillLine",
    "DocChunk", "Commit", "GhostFlag", "Trap", "Task", "Arm", "Trial", "Step",
    "Failure", "Patch", "Generation",
]

# Labels that carry a bge-small embedding, searchable with the SEARCH clause.
# Each vector index keeps [tool] in its WITH list so a search can be scoped
# to one tool before it ranks; Flag also keeps [command].
_VECTOR_LABELS = ["Flag", "MCPTool", "SkillLine", "DocChunk"]
_VECTOR_FILTERS = {"Flag": ["tool", "command"]}

# Labels with a full-text index, for hybrid (meaning + words) recall.
_FULLTEXT = {"DocChunk": "text", "SkillLine": "text"}

# Extra range indexes for common filtered lookups.
_RANGE = [
    ("Flag", "tool"), ("Command", "tool"), ("Trial", "arm"), ("Trial", "model"),
    ("Trial", "passed"), ("Task", "split"), ("Trap", "kind"), ("Failure", "kind"),
]


def vector_index_ddl(label: str) -> str:
    """The vector index for one label. Flags also filter on their command, so
    a ghost flag is matched only against the flags of the subcommand the agent
    was running (plus global options)."""
    filters = ", ".join(f"n.{p}" for p in _VECTOR_FILTERS.get(label, ["tool"]))
    return (
        f"CREATE VECTOR INDEX {label.lower()}_vec IF NOT EXISTS "
        f"FOR (n:{label}) ON (n.embedding) WITH [{filters}] "
        f"OPTIONS {{indexConfig: {{`vector.dimensions`: {EMBED_DIM}, "
        f"`vector.similarity_function`: 'cosine'}}}}"
    )


def _ddl() -> list[str]:
    stmts: list[str] = []
    for label in _UNIQUE_ID:
        stmts.append(
            f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS "
            f"FOR (n:{label}) REQUIRE n.id IS UNIQUE"
        )
    for label, prop in _RANGE:
        stmts.append(
            f"CREATE INDEX {label.lower()}_{prop} IF NOT EXISTS FOR (n:{label}) ON (n.{prop})"
        )
    for label in _VECTOR_LABELS:
        stmts.append(vector_index_ddl(label))
    for label, prop in _FULLTEXT.items():
        stmts.append(
            f"CREATE FULLTEXT INDEX {label.lower()}_ft IF NOT EXISTS "
            f"FOR (n:{label}) ON EACH [n.{prop}]"
        )
    return stmts


SCHEMA_DDL: list[str] = _ddl()
