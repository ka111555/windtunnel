"""Parse a captured MCP `tools/list` response into MCPTool records.

The raw capture is the newline-delimited JSON-RPC a server wrote to stdout
(see scripts/capture_corpus.py). Each tool carries its name, description, full
input schema, the exact serialized size of its schema, and an estimated token
cost. The size fields drive the "schema bloat" trap and the CLI-vs-MCP
token comparison.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .tokens import char_len, est_tokens


@dataclass
class MCPTool:
    name: str
    description: str
    schema: dict
    schema_chars: int
    schema_tokens: int
    required: list[str] = field(default_factory=list)
    properties: list[str] = field(default_factory=list)


def parse_mcp(raw_path: str | Path) -> list[MCPTool]:
    tools: list[MCPTool] = []
    seen: set[str] = set()
    for line in Path(raw_path).read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        result = msg.get("result") or {}
        for t in result.get("tools", []):
            name = t.get("name")
            if not name or name in seen:
                continue
            seen.add(name)
            schema = t.get("inputSchema") or {}
            # The size an agent pays: the whole tool entry as the host sends it.
            entry = json.dumps(
                {"name": name, "description": t.get("description", ""), "inputSchema": schema},
                separators=(",", ":"),
            )
            tools.append(
                MCPTool(
                    name=name,
                    description=t.get("description", ""),
                    schema=schema,
                    schema_chars=char_len(entry),
                    schema_tokens=est_tokens(entry),
                    required=list(schema.get("required", [])),
                    properties=list((schema.get("properties") or {}).keys()),
                )
            )
    return tools
