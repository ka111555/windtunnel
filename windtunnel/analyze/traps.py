"""Static trap detection: the agent traps you can find before running a token.

Each detector writes Trap nodes and an :ABOUT edge to the surface element the
trap concerns. Later, when trials run, blame.py links a Trap to any Failure
whose blamed element matches, which turns these predictions into a measurable
precision/recall scorecard.

Thresholds are data-driven and documented, not asserted. The confusable-flag
knee for bge-small on this corpus sits near 0.84 (p99 of same-command pairs is
~0.80), so 0.90 — a figure that sounds strict — would miss real near-duplicates
like --json / --jsonl. We use 0.84 and record the score as the severity.
"""
from __future__ import annotations

import collections
import itertools
from dataclasses import dataclass, field

import numpy as np

from ..graph import Store
from ..graph.values import as_list
from ..paths import CORPUS

CONFUSABLE_THRESHOLD = 0.84
MCP_BLOAT_TOKENS = 250  # a tool entry over this many estimated tokens is heavy
CONVENTIONS = CORPUS / "_conventions" / "gnu_long_options.txt"


@dataclass
class TrapRow:
    id: str
    tool: str
    kind: str
    severity: float
    detail: str
    about_label: str
    about_id: str
    extra: dict = field(default_factory=dict)  # e.g. predicted_ghost


def detect_all(store: Store, tool: str) -> dict[str, int]:
    """Re-derive every static trap for a tool. Idempotent: the previous traps
    and CONFUSABLE_WITH edges are replaced, never accumulated."""
    store.write("MATCH (t:Trap {tool:$t}) DETACH DELETE t", {"t": tool})
    store.write("MATCH (:Flag {tool:$t})-[r:CONFUSABLE_WITH]->() DELETE r", {"t": tool})
    traps: list[TrapRow] = []
    traps += _confusable_flags(store, tool)
    traps += _missing_examples(store, tool)
    traps += _undocumented_flags(store, tool)
    traps += _undocumented_exit_codes(store, tool)
    traps += _mcp_bloat(store, tool)
    traps += _convention_gaps(store, tool)
    _write(store, traps)
    by_kind = collections.Counter(t.kind for t in traps)
    return dict(by_kind)


def _write(store: Store, traps: list[TrapRow]) -> None:
    store.merge_nodes("Trap", [{
        "id": t.id, "tool": t.tool, "kind": t.kind, "severity": round(t.severity, 4),
        "detail": t.detail, **t.extra,
    } for t in traps])
    by_label: dict[str, list[dict]] = collections.defaultdict(list)
    for t in traps:
        by_label[t.about_label].append({"start": t.id, "end": t.about_id})
    for label, rows in by_label.items():
        store.merge_rels("Trap", "ABOUT", label, rows)


def _confusable_flags(store: Store, tool: str, threshold: float = CONFUSABLE_THRESHOLD) -> list[TrapRow]:
    rows = store.query(
        "MATCH (c:Command)-[:HAS_FLAG]->(f:Flag {tool:$t}) "
        "RETURN c.name AS cmd, f.id AS id, f.name AS name, f.alias_of AS alias_of, "
        "f.embedding AS e", {"t": tool})
    by_cmd: dict[str, list[dict]] = collections.defaultdict(list)
    for r in rows:
        by_cmd[r["cmd"]].append(r)

    traps: list[TrapRow] = []
    conf_edges: list[dict] = []
    for cmd, flags in by_cmd.items():
        if len(flags) < 2:
            continue
        V = np.array([as_list(f["e"]) for f in flags])
        V = V / (np.linalg.norm(V, axis=1, keepdims=True) + 1e-9)
        S = V @ V.T
        for i, j in itertools.combinations(range(len(flags)), 2):
            if flags[i]["name"] == flags[j]["name"]:
                continue
            # an alias pair is one flag with two names, not a confusion risk
            if flags[i]["alias_of"] == flags[j]["name"] or flags[j]["alias_of"] == flags[i]["name"]:
                continue
            sim = float(S[i, j])
            if sim < threshold:
                continue
            a, b = flags[i], flags[j]
            tid = f"{tool}/trap/confusable/{cmd}/{a['name']}|{b['name']}"
            traps.append(TrapRow(
                id=tid, tool=tool, kind="confusable_flags", severity=sim,
                detail=f"[{cmd}] {a['name']} ~ {b['name']} (cosine {sim:.3f})",
                about_label="Flag", about_id=a["id"],
            ))
            conf_edges.append({"start": a["id"], "end": b["id"], "sim": round(sim, 4)})
    store.merge_rels("Flag", "CONFUSABLE_WITH", "Flag", conf_edges, props=["sim"])
    return traps


def _missing_examples(store: Store, tool: str) -> list[TrapRow]:
    rows = store.query(
        "MATCH (c:Command {tool:$t}) WHERE c.has_example = false AND c.name <> '(global)' "
        "RETURN c.id AS id, c.name AS name", {"t": tool})
    return [TrapRow(
        id=f"{tool}/trap/no_example/{r['name']}", tool=tool, kind="no_example",
        severity=0.5, detail=f"command '{r['name']}' has no worked example in its help",
        about_label="Command", about_id=r["id"],
    ) for r in rows]


def _undocumented_flags(store: Store, tool: str) -> list[TrapRow]:
    rows = store.query(
        "MATCH (f:Flag {tool:$t}) "
        "WHERE NOT (f)-[:DEFINED_IN]->() AND f.name <> '--help' AND f.name <> '--version' "
        "RETURN f.id AS id, f.name AS name, f.command AS cmd", {"t": tool})
    return [TrapRow(
        id=f"{tool}/trap/undocumented_flag/{r['cmd']}/{r['name']}", tool=tool,
        kind="undocumented_flag", severity=0.8,
        detail=f"[{r['cmd']}] {r['name']} appears in --help but is not explained in docs or the skill",
        about_label="Flag", about_id=r["id"],
    ) for r in rows]


def _undocumented_exit_codes(store: Store, tool: str) -> list[TrapRow]:
    """Nonzero exit codes whose meaning text never appears in the docs or
    skill: an agent cannot learn to branch on them from what it is given."""
    codes = store.query(
        "MATCH (e:ExitCode {tool:$t}) RETURN e.id AS id, e.code AS code, e.kind AS kind",
        {"t": tool},
    )
    corpus = " ".join(
        r["text"] for r in store.query(
            "MATCH (n) WHERE (n:DocChunk OR n:SkillLine) AND n.tool=$t RETURN n.text AS text", {"t": tool})
    )
    traps = []
    for c in codes:
        if c["code"] == 0:
            continue
        if (
            c["kind"] not in corpus
            and f"exit {c['code']}" not in corpus
            and f"code {c['code']}" not in corpus
        ):
            traps.append(TrapRow(
                id=f"{tool}/trap/undoc_exit/{c['code']}", tool=tool, kind="undocumented_exit_code",
                severity=0.6, detail=f"exit code {c['code']} ({c['kind']}) is not explained in docs or skill",
                about_label="ExitCode", about_id=c["id"],
            ))
    return traps


def _mcp_bloat(store: Store, tool: str, token_threshold: int = MCP_BLOAT_TOKENS) -> list[TrapRow]:
    rows = store.query(
        "MATCH (m:MCPTool {tool:$t}) RETURN m.id AS id, m.name AS name, m.schema_tokens AS tokens "
        "ORDER BY m.schema_tokens DESC", {"t": tool})
    traps = []
    for r in rows:
        if (r["tokens"] or 0) >= token_threshold:
            traps.append(TrapRow(
                id=f"{tool}/trap/mcp_bloat/{r['name']}", tool=tool, kind="mcp_bloat",
                severity=min(1.0, r["tokens"] / 1000.0),
                detail=f"MCP tool '{r['name']}' schema is ~{r['tokens']} tokens (>= {token_threshold})",
                about_label="MCPTool", about_id=r["id"],
            ))
    return traps


def _convention_gaps(store: Store, tool: str, threshold: float = CONFUSABLE_THRESHOLD) -> list[TrapRow]:
    """Predict the ghost flags agents will type, before any trial runs.

    Agents carry option names over from other command-line tools. We take an
    independent list of conventional long options — the GNU Coding Standards
    'Table of Long Options', frozen in corpus/_conventions/ — and, for each
    name the tool does NOT define, predict the ghost `--name` when either:

      - `name` is one of the tool's subcommands (an agent will pass the
        subcommand as a flag, e.g. `--info` for `relate info`), or
      - its embedding is within the confusable-flag threshold (0.84, reused,
        not re-tuned) of a real flag of the root runner or `query`, the two
        entry points an agent uses to run statements.

    Each prediction names the exact ghost text, so it is checked by an exact
    match against the ghosts agents actually produce (blame.link_predictions).
    """
    if not CONVENTIONS.exists():
        return []
    from ..ingest.embed import embed

    names = [ln.strip() for ln in CONVENTIONS.read_text().splitlines()
             if ln.strip() and not ln.startswith("#")]
    defined = {r["name"].lstrip("-") for r in store.query(
        "MATCH (f:Flag {tool:$t}) RETURN DISTINCT f.name AS name", {"t": tool})}
    commands = {r["name"]: r["id"] for r in store.query(
        "MATCH (c:Command {tool:$t}) WHERE c.name <> '(global)' RETURN c.name AS name, c.id AS id",
        {"t": tool})}
    entry = store.query(
        "MATCH (f:Flag {tool:$t}) WHERE f.command IN ['(global)', 'query'] "
        "RETURN f.id AS id, f.name AS name, f.command AS cmd, f.embedding AS e", {"t": tool})
    if not entry:
        return []
    F = np.array([as_list(r["e"]) for r in entry])
    F = F / (np.linalg.norm(F, axis=1, keepdims=True) + 1e-9)

    candidates = [n for n in names if n not in defined]
    traps: list[TrapRow] = []
    vecs = embed([n.replace("-", " ") for n in candidates])
    for name, v in zip(candidates, vecs, strict=True):
        ghost = f"--{name}"
        if name in commands:
            traps.append(TrapRow(
                id=f"{tool}/trap/convention_gap/{name}", tool=tool, kind="convention_gap",
                severity=1.0,
                detail=f"{ghost} is a common option elsewhere, but here `{name}` is a "
                       f"subcommand; agents will pass it as a flag",
                about_label="Command", about_id=commands[name],
                extra={"predicted_ghost": ghost},
            ))
            continue
        q = np.array(v) / (np.linalg.norm(v) + 1e-9)
        sims = F @ q
        best = int(np.argmax(sims))
        if float(sims[best]) >= threshold:
            hit = entry[best]
            traps.append(TrapRow(
                id=f"{tool}/trap/convention_gap/{name}", tool=tool, kind="convention_gap",
                severity=float(sims[best]),
                detail=f"{ghost} is a common option elsewhere but undefined here; agents will "
                       f"reach for it instead of {hit['name']} (cosine {float(sims[best]):.3f})",
                about_label="Flag", about_id=hit["id"],
                extra={"predicted_ghost": ghost},
            ))
    return traps
