"""The arms: competing ways to set an agent up against the same tool.

  raw_docs      drive the CLI via bash, given the tool's raw --help / agent
                briefing as reference (no curated skill)
  shipped_skill drive the CLI via bash, given the tool's shipped SKILL.md
  evolved_skill drive the CLI via bash, given Windtunnel's evolved SKILL.md
  mcp           call the tool's MCP tools directly (no shell), built in mcp arm

Each arm yields a system prompt and a tool set; the dispatch (what actually
runs a tool call) is created per-trial against a sandbox. Keeping the task
prompt identical across arms isolates the one variable: what the agent was
given about the tool.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..paths import CORPUS
from .sandbox import CmdResult, Sandbox

BASH_TOOL = {
    "type": "function",
    "function": {
        "name": "bash",
        "description": "Run a shell command in the working directory and return its "
                       "stdout, stderr, and exit code. Use this to run the tool.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "The shell command to run."}
            },
            "required": ["command"],
        },
    },
}

ARMS = ["raw_docs", "shipped_skill", "evolved_skill", "mcp"]

_SYSTEM_BASE = (
    "You are a coding agent working in a sandboxed directory. The `{tool}` "
    "command-line tool is already installed and on your PATH. Your job is to "
    "complete the task by running `{tool}` with the bash tool. Run one command "
    "at a time, read its output and exit code, and fix your approach if a "
    "command fails. When the task is done, reply with a short final message and "
    "stop calling tools. Do not ask the user questions."
)


@dataclass
class ArmSetup:
    name: str
    system: str
    tools: list[dict]
    uses_bash: bool


def _read(path: Path, limit: int | None = None) -> str:
    if not path.exists():
        return ""
    text = path.read_text()
    return text[:limit] if limit else text


def build_cli_arm(arm: str, tool: str, corpus_root: str | Path = CORPUS,
                  evolved_skill: str | None = None) -> ArmSetup:
    root = Path(corpus_root) / tool
    base = _SYSTEM_BASE.format(tool=tool)
    if arm == "raw_docs":
        ref = _read(root / "cli" / "_root.txt") + "\n\n" + _read(root / "cli" / "_agent-context.txt")
        system = base + "\n\n## Reference: `" + tool + "` help\n\n" + ref.strip()
    elif arm == "shipped_skill":
        system = base + "\n\n## Skill\n\n" + _read(root / "skill" / "SKILL.md")
    elif arm == "evolved_skill":
        skill = evolved_skill if evolved_skill is not None else _read(root / "skill" / "SKILL.md")
        system = base + "\n\n## Skill\n\n" + skill
    else:
        raise ValueError(f"not a CLI arm: {arm}")
    return ArmSetup(name=arm, system=system, tools=[BASH_TOOL], uses_bash=True)


def bash_dispatch(sandbox: Sandbox) -> Callable[[str, dict], tuple[str, int | None]]:
    def dispatch(name: str, args: dict) -> tuple[str, int | None]:
        if name != "bash":
            return (f"error: no such tool '{name}'", None)
        command = args.get("command", "")
        if not command:
            return ("error: bash requires a 'command' string", None)
        res: CmdResult = sandbox.run(command)
        return (_format(res), res.exit_code)
    return dispatch


def _format(res: CmdResult) -> str:
    parts = [f"$ {res.command}", f"exit code: {res.exit_code}"]
    if res.stdout.strip():
        parts.append("stdout:\n" + res.stdout.rstrip())
    if res.stderr.strip():
        parts.append("stderr:\n" + res.stderr.rstrip())
    if res.truncated:
        parts.append("[output truncated]")
    return "\n".join(parts)
