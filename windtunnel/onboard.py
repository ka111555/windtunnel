"""Zero-code CLI auto-onboarding: introspect any installed CLI into Relate and compile a starter SKILL.md."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from windtunnel.graph import Store

# Universal GNU/POSIX flags that coding agents frequently hallucinate when a tool uses a subcommand instead
UNIVERSAL_GHOST_CANDIDATES = {
    "info": "--info",
    "status": "--status",
    "version": "--version",
    "check": "--check",
    "format": "--format",
    "output": "--output",
    "config": "--config",
    "env": "--env",
    "clean": "--clean",
    "init": "--init",
    "diff": "--diff",
}

FLAG_RE = re.compile(r"(?:^|[\s,\[])(--[a-zA-Z0-9][a-zA-Z0-9_-]{1,32})")
SUBCMD_RE = re.compile(r"^\s{2,4}([a-z][a-z0-9-]{1,20})\s{2,}(.+)$")


def _run_help(argv: list[str], timeout: float = 5.0) -> str:
    try:
        res = subprocess.run(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
        )
        return res.stdout or ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def parse_help_text(tool_name: str, help_text: str) -> dict:
    """Parse raw CLI --help text into commands, flags, and cross-CLI convention traps."""
    commands: list[tuple[str, str]] = []
    seen_cmds: set[str] = set()
    flags: list[str] = []
    seen_flags: set[str] = set()

    for line in help_text.splitlines():
        for m in FLAG_RE.finditer(line):
            fl = m.group(1)
            if fl not in seen_flags:
                seen_flags.add(fl)
                flags.append(fl)
        sm = SUBCMD_RE.match(line)
        if sm:
            cname, desc = sm.group(1), sm.group(2).strip()
            if cname not in seen_cmds and cname not in {"usage", "options", "commands", "arguments"}:
                seen_cmds.add(cname)
                commands.append((cname, desc[:160]))

    traps: list[dict] = []
    # High-precision cross-CLI convention trap: subcommand name collides with common GNU flag
    for cname, desc in commands:
        if cname in UNIVERSAL_GHOST_CANDIDATES:
            ghost = UNIVERSAL_GHOST_CANDIDATES[cname]
            if ghost not in seen_flags:
                traps.append({
                    "kind": "cross_cli_convention",
                    "command": cname,
                    "ghost": ghost,
                    "detail": (
                        f"Agents often hallucinate `{tool_name} {ghost}` instead of subcommand "
                        f"`{tool_name} {cname}` ({desc[:80]})."
                    ),
                    "fix": f"Use subcommand `{tool_name} {cname}`, NOT flag `{ghost}`.",
                })

    # Detect flag-prefix ambiguity (e.g., --output vs --output-format)
    sorted_flags = sorted(seen_flags)
    for i, f1 in enumerate(sorted_flags):
        for f2 in sorted_flags[i + 1 :]:
            if f2.startswith(f1 + "-"):
                traps.append({
                    "kind": "flag_prefix_ambiguity",
                    "command": "(global)",
                    "ghost": f1,
                    "detail": (
                        f"Prefix pair `{f1}` vs `{f2}` on `{tool_name}` "
                        "frequently causes agents to drop the suffix."
                    ),
                    "fix": f"Explicitly distinguish `{f1}` from `{f2}` with one concrete example.",
                })
                if len(traps) >= 12:
                    break
        if len(traps) >= 12:
            break

    return {"tool": tool_name, "commands": commands, "flags": flags, "traps": traps}


def compile_starter_skill(parsed: dict) -> str:
    """Compile a concise, guardrail-first SKILL.md directly from parsed CLI surface and traps."""
    tool = parsed["tool"]
    lines = [
        f"# {tool} — Windtunnel Compiled SKILL.md",
        "",
        "## Guardrails (Auto-Detected Agent Traps)",
        "",
    ]
    if parsed["traps"]:
        for t in parsed["traps"]:
            lines.append(f"- **{t['kind']}**: {t['fix']}")
    else:
        lines.append(f"- Run `{tool} --help` before inventing unfamiliar flags.")
    lines.extend(["", "## Verified Subcommands", ""])
    for cname, desc in parsed["commands"][:12]:
        lines.append(f"- `{tool} {cname}`: {desc}")
    if parsed["flags"]:
        lines.extend(["", "## Verified Global Flags", "", "`" + "`, `".join(parsed["flags"][:18]) + "`"])
    return "\n".join(lines) + "\n"


def onboard_cli(cmd: str, store_path: Path, max_subcommands: int = 8) -> dict:
    """Zero-code auto-onboarding: introspect <cmd>, ingest into Relate store, and return summary."""
    tool_name = Path(cmd.split()[0]).name
    root_help = _run_help([cmd, "--help"])
    if not root_help.strip():
        root_help = _run_help([cmd, "-h"])
    parsed = parse_help_text(tool_name, root_help)

    # Probe up to max_subcommands for real subcommand flags
    sub_flags: dict[str, list[str]] = {}
    for cname, _ in parsed["commands"][:max_subcommands]:
        sub_help = _run_help([cmd, cname, "--help"])
        sub_parsed = parse_help_text(tool_name, sub_help)
        sub_flags[cname] = sub_parsed["flags"][:20]

    store = Store(store_path, read_only=False)
    try:
        store.query(
            "MERGE (t:Tool {id: $id}) SET t.name = $name, t.tool = $name, t.onboarded = 'auto'",
            {"id": tool_name, "name": tool_name},
        )
        surf_id = f"{tool_name}/cli"
        store.query(
            "MERGE (s:Surface {id: $sid}) SET s.kind = 'cli', s.tool = $tool "
            "WITH s MATCH (t:Tool {id: $tool}) MERGE (t)-[:HAS_SURFACE]->(s)",
            {"sid": surf_id, "tool": tool_name},
        )

        # Global command + flags
        g_id = f"{tool_name}/cmd/(global)"
        store.query(
            "MERGE (c:Command {id: $cid}) SET c.name = '(global)', c.tool = $tool "
            "WITH c MATCH (t:Tool {id: $tool}) MERGE (t)-[:HAS_COMMAND]->(c)",
            {"cid": g_id, "tool": tool_name},
        )
        n_flags = 0
        for fl in parsed["flags"][:25]:
            fid = f"{tool_name}/flag/(global)/{fl}"
            store.query(
                "MERGE (f:Flag {id: $fid}) SET f.name = $fl, f.tool = $tool "
                "WITH f MATCH (c:Command {id: $cid}) MERGE (c)-[:HAS_FLAG]->(f)",
                {"fid": fid, "fl": fl, "tool": tool_name, "cid": g_id},
            )
            n_flags += 1

        # Subcommands + their flags
        n_cmds = 1
        for cname, desc in parsed["commands"][:max_subcommands]:
            cid = f"{tool_name}/cmd/{cname}"
            store.query(
                "MERGE (c:Command {id: $cid}) SET c.name = $cname, c.desc = $desc, c.tool = $tool "
                "WITH c MATCH (t:Tool {id: $tool}) MERGE (t)-[:HAS_COMMAND]->(c)",
                {"cid": cid, "cname": cname, "desc": desc, "tool": tool_name},
            )
            n_cmds += 1
            for fl in sub_flags.get(cname, [])[:12]:
                fid = f"{tool_name}/flag/{cname}/{fl}"
                store.query(
                    "MERGE (f:Flag {id: $fid}) SET f.name = $fl, f.tool = $tool "
                    "WITH f MATCH (c:Command {id: $cid}) MERGE (c)-[:HAS_FLAG]->(f)",
                    {"fid": fid, "fl": fl, "tool": tool_name, "cid": cid},
                )
                n_flags += 1

        # Static cross-CLI traps
        n_traps = 0
        for idx, tr in enumerate(parsed["traps"]):
            tid = f"{tool_name}/trap/{tr['kind']}/{idx}"
            store.query(
                "MERGE (tr:Trap {id: $tid}) "
                "SET tr.kind = $kind, tr.detail = $detail, tr.fix = $fix, tr.tool = $tool "
                "WITH tr MATCH (t:Tool {id: $tool}) MERGE (tr)-[:IN_TOOL]->(t)",
                {
                    "tid": tid,
                    "kind": tr["kind"],
                    "detail": tr["detail"],
                    "fix": tr["fix"],
                    "tool": tool_name,
                },
            )
            n_traps += 1
    finally:
        store.close()

    skill_md = compile_starter_skill(parsed)
    return {
        "tool": tool_name,
        "commands_ingested": n_cmds,
        "flags_ingested": n_flags,
        "traps_detected": n_traps,
        "starter_tasks": [
            f"Run `{tool_name} {c}` cleanly without hallucinating GNU flags"
            for c, _ in parsed["commands"][:5]
        ],
        "skill_md": skill_md,
    }
