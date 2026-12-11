"""Tool specifications: what to ingest for each tool, and from where.

A corpus is frozen under ``corpus/<tool>/`` so analysis is reproducible and
offline. `docs_pages` are fetched once by scripts/capture_corpus.py; the CLI,
MCP, and skill captures are produced by `windtunnel capture`.

The provenance fields map each frozen file back to the source file it came
from upstream, so a flag, a doc section, or a skill line can be tied to the
commit that last changed it.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ToolSpec:
    name: str
    version: str
    repo: str | None                     # owner/name on GitHub (CLI + skill source)
    surfaces: list[str]                  # subset of cli, mcp, docs, skill
    docs_base: str = ""                  # URL prefix for docs_pages
    docs_pages: list[str] = field(default_factory=list)  # relative .md paths
    blurb: str = ""
    # -- provenance: where each frozen file lives upstream ----------------
    docs_repo: str | None = None         # repo holding the docs source
    docs_repo_prefix: str = ""           # path prefix of a docs page in docs_repo
    docs_repo_ext: str = ".md"           # extension of a docs page in docs_repo
    skill_repo_dir: str = ""             # dir of SKILL.md (+ references/) in repo
    help_repo_dir: str = ""              # dir of the per-command help source in repo
    help_files: dict[str, str] = field(default_factory=dict)  # command -> help file
    help_ext: str = ""                   # default: <command with - as _><help_ext>
    repo_ref: str | None = None          # tag the CLI/skill corpus was frozen from

    def help_source(self, command: str) -> str | None:
        """Upstream path of the help text for a command, or None."""
        if not self.help_repo_dir:
            return None
        name = self.help_files.get(command) or (command.replace("-", "_") + self.help_ext)
        return f"{self.help_repo_dir}/{name}"

    def doc_source(self, page: str) -> tuple[str, str] | None:
        """(repo, path) upstream for a frozen doc chunk path, or None."""
        if page.startswith("skill-ref/") and self.repo and self.skill_repo_dir:
            return self.repo, f"{self.skill_repo_dir}/references/{page.split('/', 1)[1]}"
        if self.docs_repo and page.endswith(".md"):
            return self.docs_repo, f"{self.docs_repo_prefix}{page[:-3]}{self.docs_repo_ext}"
        return None


RELATE = ToolSpec(
    name="relate",
    version="1.4.0",
    repo="relatedb/relate",
    surfaces=["cli", "mcp", "docs", "skill"],
    docs_base="https://relatedb.ai/docs/",
    docs_pages=[
        "concepts/agent-native.md",
        "reference/cli/output-modes.md",
        "reference/cli/agent-mode.md",
        "reference/cli/agent-context.md",
        "reference/cli/serve.md",
        "reference/cli/skill.md",
        "reference/cli/extension.md",
        "reference/cli/run.md",
        "guides/agents/drive-relate-from-an-agent.md",
        "guides/agents/agent-safety.md",
        "guides/agents/connect-over-mcp.md",
        "reference/errors.md",
        "reference/cypher/search.md",
        "get-started/agent-quickstart.md",
    ],
    blurb="The embedded, agent-native Cypher graph database the hackathon is built on.",
    docs_repo="relatedb/relate-web",
    docs_repo_prefix="src/content/docs/",
    docs_repo_ext=".mdx",
    skill_repo_dir="surfaces/relate-cli/src/skill/bundle",
    help_repo_dir="surfaces/relate-cli/src/help",
    help_files={"(global)": "options.rs", "query": "options.rs"},
    help_ext=".rs",
    repo_ref="v1.4.0",
)

TOOLS: dict[str, ToolSpec] = {RELATE.name: RELATE}


def spec_for(name: str) -> ToolSpec:
    """A registered ToolSpec, or a minimal CLI-only one for an ad-hoc tool
    captured with `windtunnel capture`."""
    if name in TOOLS:
        return TOOLS[name]
    return ToolSpec(name=name, version="", repo=None, surfaces=["cli"])
