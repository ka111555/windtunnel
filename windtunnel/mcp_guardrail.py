"""Live MCP Pre-Flight Guardrail server backed directly by the embedded Relate graph.

Coding agents connect over MCP stdio (JSON-RPC 2.0) and call `check_command`, `query_traps`,
or `blame_flag` before running shell commands to catch hallucinated flags in <3 ms.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from windtunnel.graph import Store

FLAG_TOKEN_RE = re.compile(r"(?:^|\s)(--[a-zA-Z0-9][a-zA-Z0-9_-]*)")

MCP_TOOLS = [
    {
        "name": "check_command",
        "description": (
            "Pre-flight check a CLI command against the embedded Relate graph before execution. "
            "Catches known GhostFlags and cross-CLI traps in <3 ms and returns the exact compiled fix."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "tool": {"type": "string", "description": "CLI tool name, e.g. relate, git, ruff"},
                "command": {"type": "string", "description": "Full shell command to pre-flight check"},
            },
            "required": ["tool", "command"],
        },
    },
    {
        "name": "query_traps",
        "description": "Return all recorded static and empirical agent Trap nodes for a tool from Relate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tool": {"type": "string", "description": "CLI tool name, e.g. relate, git, ruff"},
            },
            "required": ["tool"],
        },
    },
    {
        "name": "blame_flag",
        "description": (
            "Trace a hallucinated GhostFlag across the Relate graph "
            "to its target command, fix, and commit."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "flag": {"type": "string", "description": "Hallucinated flag text, e.g. --info"},
            },
            "required": ["flag"],
        },
    },
]


def check_command(store: Store, tool: str, command: str) -> dict:
    """Check a shell command against live Relate GhostFlag and Trap nodes."""
    t0 = time.perf_counter()
    used_flags = FLAG_TOKEN_RE.findall(command)
    warnings: list[dict] = []

    if used_flags:
        ghosts = store.query(
            "MATCH (g:GhostFlag) WHERE g.tool = $tool "
            "RETURN g.text AS flag, g.fix AS fix, g.subcommand AS cmd",
            {"tool": tool},
        )
        ghost_map = {r["flag"]: r for r in ghosts if r.get("flag")}
        for fl in used_flags:
            if fl in ghost_map:
                g = ghost_map[fl]
                warnings.append({
                    "severity": "error",
                    "source": "GhostFlag",
                    "flag": fl,
                    "fix": g.get("fix") or f"Avoid `{fl}` on `{tool}`.",
                })

        # Also check Trap nodes mentioning any used flag
        traps = store.query(
            "MATCH (tr:Trap) WHERE tr.tool = $tool "
            "RETURN tr.kind AS kind, tr.detail AS detail, tr.fix AS fix",
            {"tool": tool},
        )
        for tr in traps:
            detail = tr.get("detail") or ""
            for fl in used_flags:
                if fl in detail and not any(w["flag"] == fl for w in warnings):
                    warnings.append({
                        "severity": "warning",
                        "source": f"Trap:{tr.get('kind', 'static')}",
                        "flag": fl,
                        "fix": tr.get("fix") or detail,
                    })

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "safe": len(warnings) == 0,
        "tool": tool,
        "command": command,
        "warnings": warnings,
        "latency_ms": elapsed_ms,
    }


def handle_rpc(request: dict, store: Store) -> dict:
    """Process a single MCP JSON-RPC 2.0 request against a live Relate Store."""
    req_id = request.get("id")
    method = request.get("method", "")
    params = request.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "windtunnel-mcp-guardrail", "version": "1.0.0"},
                "capabilities": {"tools": {}},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name == "check_command":
            payload = check_command(store, str(args.get("tool", "relate")), str(args.get("command", "")))
        elif name == "query_traps":
            rows = store.query(
                "MATCH (tr:Trap) WHERE tr.tool = $tool RETURN tr.kind AS kind, tr.detail AS detail",
                {"tool": str(args.get("tool", "relate"))},
            )
            payload = {"tool": args.get("tool", "relate"), "count": len(rows), "traps": rows}
        elif name == "blame_flag":
            rows = store.query(
                "MATCH (g:GhostFlag {text: $flag}) "
                "OPTIONAL MATCH (g)-[:MISTAKEN_FOR]->(cmd:Command)-[:LAST_CHANGED_IN]->(c:Commit) "
                "RETURN g.text AS flag, g.fix AS fix, cmd.name AS command, "
                "c.sha AS commit_sha, c.author AS author",
                {"flag": str(args.get("flag", ""))},
            )
            payload = {"flag": args.get("flag", ""), "matches": rows}
        else:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Unknown tool: {name}"},
            }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"content": [{"type": "text", "text": json.dumps(payload, indent=2)}]},
        }
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Unsupported method: {method}"},
    }


def serve_stdio(store_path: Path) -> None:
    """Run the MCP Pre-Flight Guardrail server over newline-delimited JSON-RPC stdio."""
    store = Store(store_path, read_only=True)
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
                resp = handle_rpc(req, store)
            except Exception as exc:
                resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": str(exc)}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    finally:
        store.close()
