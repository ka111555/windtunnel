"""Build the Windtunnel graph for one tool from its frozen corpus.

Writes the tool surface — commands, flags, exit codes, MCP tools, skill lines,
doc chunks — with embeddings, then the provenance edges (flag -> where it is
documented; doc/skill -> the commit that last changed it). The flight-record
half (trials, failures) is written later by the harness; the trap half by
traps.py.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..graph import Store
from ..paths import CORPUS
from .cli_surface import parse_cli
from .corpus import ToolSpec, spec_for
from .docs import chunk_dir
from .embed import embed
from .gitlog import last_commit_for, recent_commits
from .mcp_surface import parse_mcp
from .skill import split_skill
from .tokens import char_len, est_tokens


def _norm_flag(name: str) -> str:
    return re.sub(r"[-_]+", " ", name.lstrip("-")).strip()


def build_tool(store: Store, tool: str | ToolSpec, corpus_root: str | Path = CORPUS,
               *, with_git: bool = True) -> dict[str, int]:
    spec = spec_for(tool) if isinstance(tool, str) else tool
    root = Path(corpus_root) / spec.name
    counts: dict[str, int] = {}

    store.merge_nodes("Tool", [{
        "id": spec.name, "name": spec.name, "version": spec.version,
        "repo": spec.repo or "", "blurb": spec.blurb,
    }])
    store.merge_nodes("Surface", [
        {"id": f"{spec.name}/{s}", "tool": spec.name, "kind": s} for s in spec.surfaces
    ])
    store.merge_rels("Tool", "HAS_SURFACE", "Surface",
                     [{"start": spec.name, "end": f"{spec.name}/{s}"} for s in spec.surfaces])

    if "cli" in spec.surfaces:
        counts.update(_build_cli(store, spec, root))
    if "mcp" in spec.surfaces:
        counts.update(_build_mcp(store, spec, root))
    if "skill" in spec.surfaces:
        counts.update(_build_skill(store, spec, root))
    if "docs" in spec.surfaces:
        counts.update(_build_docs(store, spec, root))

    counts.update(_link_defined_in(store, spec))
    if with_git and spec.repo:
        counts.update(_build_git(store, spec, root))
    return counts


def _build_cli(store: Store, spec: ToolSpec, root: Path) -> dict[str, int]:
    surface = parse_cli(root / "cli")
    cmd_rows, flag_rows, exit_rows = [], [], []
    has_cmd, has_flag, exits, aliases = [], [], [], []
    flag_texts: list[str] = []
    flag_ids: list[str] = []

    for code, kind, meaning in surface.exit_codes:
        ec_id = f"{spec.name}/exit/{code}"
        exit_rows.append({"id": ec_id, "tool": spec.name, "code": code, "kind": kind, "meaning": meaning})

    # A synthetic "(global)" command holds the global flags.
    commands = surface.commands + [_global_command(surface)]
    for cmd in commands:
        cmd_id = f"{spec.name}/{cmd.name}"
        cmd_rows.append({
            "id": cmd_id, "tool": spec.name, "name": cmd.name,
            "summary": cmd.summary, "description": cmd.description,
            "has_example": cmd.has_example,
        })
        has_cmd.append({"start": spec.name, "end": cmd_id})
        for f in cmd.flags:
            fid = f"{spec.name}/{cmd.name}/{f.name}"
            flag_rows.append({
                "id": fid, "tool": spec.name, "command": cmd.name, "name": f.name,
                "value": f.value or "", "summary": f.summary,
                "alias_of": f.alias_of or "",
            })
            if f.alias_of:
                aliases.append({"start": fid, "end": f"{spec.name}/{cmd.name}/{f.alias_of}"})
            flag_texts.append(f"{_norm_flag(f.name)}: {f.summary}".strip())
            flag_ids.append(fid)
            has_flag.append({"start": cmd_id, "end": fid})
        # documented exit codes attach to the (global) command for relate
        if cmd.name == "(global)":
            for code, _kind, _m in surface.exit_codes:
                exits.append({"start": cmd_id, "end": f"{spec.name}/exit/{code}"})

    store.merge_nodes("Command", cmd_rows)
    store.merge_nodes("ExitCode", exit_rows)
    if flag_rows:
        vecs = embed(flag_texts)
        for row, v in zip(flag_rows, vecs, strict=True):
            row["embedding"] = v
        store.merge_nodes("Flag", flag_rows, embed_field="embedding")
    store.merge_rels("Tool", "HAS_COMMAND", "Command", has_cmd)
    store.merge_rels("Command", "HAS_FLAG", "Flag", has_flag)
    store.merge_rels("Command", "EXITS_WITH", "ExitCode", exits)
    store.merge_rels("Flag", "ALIAS_OF", "Flag", aliases)
    return {"commands": len(cmd_rows), "flags": len(flag_rows), "exit_codes": len(exit_rows)}


def _global_command(surface):
    from .cli_surface import Command
    return Command(name="(global)", summary="Global options", flags=surface.global_flags)


def _build_mcp(store: Store, spec: ToolSpec, root: Path) -> dict[str, int]:
    raw = root / "mcp" / "_raw_rw.txt"
    if not raw.exists():
        return {}
    tools = parse_mcp(raw)
    rows, has = [], []
    texts = []
    for t in tools:
        tid = f"{spec.name}/mcp/{t.name}"
        rows.append({
            "id": tid, "tool": spec.name, "name": t.name, "description": t.description,
            "schema_chars": t.schema_chars, "schema_tokens": t.schema_tokens,
            "required": t.required, "properties": t.properties,
        })
        texts.append(f"{t.name}: {t.description}")
        has.append({"start": spec.name, "end": tid})
    vecs = embed(texts)
    for row, v in zip(rows, vecs, strict=True):
        row["embedding"] = v
    store.merge_nodes("MCPTool", rows, embed_field="embedding")
    store.merge_rels("Tool", "HAS_MCP_TOOL", "MCPTool", has)
    return {"mcp_tools": len(rows)}


def _build_skill(store: Store, spec: ToolSpec, root: Path) -> dict[str, int]:
    path = root / "skill" / "SKILL.md"
    if not path.exists():
        return {}
    units = split_skill(path)
    rows, has = [], []
    for u in units:
        sid = f"{spec.name}/skill/{u.ordinal}"
        rows.append({
            "id": sid, "tool": spec.name, "ordinal": u.ordinal, "text": u.text,
            "section": u.section, "kind": u.kind,
            "chars": char_len(u.text), "tokens": est_tokens(u.text),
        })
        has.append({"start": spec.name, "end": sid})
    vecs = embed([u.text for u in units])
    for row, v in zip(rows, vecs, strict=True):
        row["embedding"] = v
    store.merge_nodes("SkillLine", rows, embed_field="embedding")
    store.merge_rels("Tool", "HAS_SKILL_LINE", "SkillLine", has)
    return {"skill_lines": len(rows)}


def _build_docs(store: Store, spec: ToolSpec, root: Path) -> dict[str, int]:
    docs_dir = root / "docs"
    chunks = chunk_dir(docs_dir) if docs_dir.exists() else []
    # The skill's reference files are documentation too: searchable and
    # blame-able, but kept distinct from the main SKILL.md the evolver edits.
    refs_dir = root / "skill" / "references"
    if refs_dir.exists():
        from .docs import chunk_markdown
        base = len(chunks)
        for p in sorted(refs_dir.glob("*.md")):
            for c in chunk_markdown(p, f"skill-ref/{p.name}"):
                c.ordinal = base
                base += 1
                chunks.append(c)
    if not chunks:
        return {}
    rows, has = [], []
    for c in chunks:
        did = f"{spec.name}/doc/{c.ordinal}"
        rows.append({
            "id": did, "tool": spec.name, "path": c.path, "heading": c.heading,
            "text": c.text[:4000], "ordinal": c.ordinal,
        })
        has.append({"start": spec.name, "end": did})
    vecs = embed([f"{c.heading}\n{c.text}"[:2000] for c in chunks])
    for row, v in zip(rows, vecs, strict=True):
        row["embedding"] = v
    store.merge_nodes("DocChunk", rows, embed_field="embedding")
    store.merge_rels("Tool", "HAS_DOC", "DocChunk", has)
    return {"doc_chunks": len(rows)}


def _link_defined_in(store: Store, spec: ToolSpec) -> dict[str, int]:
    """Link each flag to the doc chunks and skill lines that mention it by
    name. A flag with no mention anywhere is an undocumented-flag candidate,
    found later by traps.py."""
    flags = store.query(
        "MATCH (f:Flag {tool:$t}) RETURN f.id AS id, f.name AS name", {"t": spec.name}
    )
    docs = store.query(
        "MATCH (d:DocChunk {tool:$t}) RETURN d.id AS id, d.text AS text", {"t": spec.name}
    )
    skills = store.query(
        "MATCH (s:SkillLine {tool:$t}) RETURN s.id AS id, s.text AS text", {"t": spec.name}
    )
    edges_doc, edges_skill = [], []
    for f in flags:
        name = f["name"]
        for d in docs:
            if name in d["text"]:
                edges_doc.append({"start": f["id"], "end": d["id"]})
        for s in skills:
            if name in s["text"]:
                edges_skill.append({"start": f["id"], "end": s["id"]})
    store.merge_rels("Flag", "DEFINED_IN", "DocChunk", edges_doc)
    store.merge_rels("Flag", "DEFINED_IN", "SkillLine", edges_skill)
    return {"defined_in_doc": len(edges_doc), "defined_in_skill": len(edges_skill)}


def _build_git(store: Store, spec: ToolSpec, root: Path) -> dict[str, int]:
    """File-level provenance: tie each surface element to the commit that last
    changed the upstream file it came from.

      DocChunk  -> the docs page (docs repo) or skill reference (tool repo)
      SkillLine -> SKILL.md in the tool repo (shipped lines only)
      Command   -> the command's help source file
      Flag      -> its command's help source file
    """
    git_dir = root / "git"
    recent = recent_commits(spec.repo, git_dir)
    if spec.docs_repo:
        recent += recent_commits(spec.docs_repo, git_dir, per_page=30)

    file_commit: dict[tuple[str, str], object] = {}

    def commit_for(repo: str, path: str):
        key = (repo, path)
        if key not in file_commit:
            # the tool repo is pinned to the frozen tag; the docs site tracks main
            ref = spec.repo_ref if repo == spec.repo else None
            file_commit[key] = last_commit_for(repo, path, git_dir, ref)
        return file_commit[key]

    edges: dict[str, list[dict]] = {"DocChunk": [], "SkillLine": [], "Command": [], "Flag": []}

    pages = [r["path"] for r in store.query(
        "MATCH (d:DocChunk {tool:$t}) RETURN DISTINCT d.path AS path", {"t": spec.name})]
    for page in sorted(pages):
        src_ref = spec.doc_source(page)
        c = commit_for(*src_ref) if src_ref else None
        if not c:
            continue
        for ch in store.query("MATCH (d:DocChunk {tool:$t, path:$p}) RETURN d.id AS id",
                              {"t": spec.name, "p": page}):
            edges["DocChunk"].append({"start": ch["id"], "end": c.sha, "path": src_ref[1]})

    if spec.skill_repo_dir:
        skill_path = f"{spec.skill_repo_dir}/SKILL.md"
        c = commit_for(spec.repo, skill_path)
        if c:
            for s in store.query(
                    "MATCH (s:SkillLine {tool:$t}) WHERE s.variant IS NULL RETURN s.id AS id",
                    {"t": spec.name}):
                edges["SkillLine"].append({"start": s["id"], "end": c.sha, "path": skill_path})

    for cmd in store.query("MATCH (c:Command {tool:$t}) RETURN c.id AS id, c.name AS name",
                           {"t": spec.name}):
        help_path = spec.help_source(cmd["name"])
        c = commit_for(spec.repo, help_path) if help_path else None
        if not c:
            continue
        edges["Command"].append({"start": cmd["id"], "end": c.sha, "path": help_path})
        for f in store.query("MATCH (:Command {id:$id})-[:HAS_FLAG]->(f:Flag) RETURN f.id AS id",
                             {"id": cmd["id"]}):
            edges["Flag"].append({"start": f["id"], "end": c.sha, "path": help_path})

    commits = {c.sha: c for c in recent}
    for c in file_commit.values():
        if c:
            commits[c.sha] = c
    store.merge_nodes("Commit", [{
        "id": c.sha, "sha": c.sha, "tool": spec.name, "repo": c.repo, "date": c.date,
        "author": c.author, "subject": c.subject, "url": c.url,
    } for c in commits.values()])
    for label, rows in edges.items():
        store.merge_rels(label, "LAST_CHANGED_IN", "Commit", rows, props=["path"])
    return {
        "commits": len(commits),
        "files_traced": sum(1 for c in file_commit.values() if c),
        "provenance_edges": sum(len(r) for r in edges.values()),
    }
