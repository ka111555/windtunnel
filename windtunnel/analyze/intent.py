"""Resolve what an agent meant by a ghost flag.

Embedding similarity between two short flag names is a weak signal: under
bge-small, `--output` sits at cosine 0.87 to `--markdown`, which is nonsense.
So a ghost is resolved, in order, by:

  1. rule      the ghost names a subcommand (`--info` -> `relate info`)
  2. recorded  a previous resolution in data/ghost_resolutions.json
  3. model     the frontier model, shown the exact command line, the CLI's
               error, and the real flags of that subcommand with their help
               text; "NONE" is an allowed answer when the tool has no
               equivalent, with the correct way to do what the agent wanted
  4. nearest   embedding nearest flag, labelled as a low-confidence guess,
               only when no model is reachable

Resolutions are committed (data/ghost_resolutions.json) like transcripts, so
re-analysis of recorded flights is reproducible without an API key.
"""
from __future__ import annotations

import json
import re

from ..paths import DATA

RESOLUTIONS = DATA / "ghost_resolutions.json"

_SYSTEM = (
    "You analyse mistakes AI coding agents make with command-line tools. An agent "
    "passed a flag the tool does not have. Decide what it was trying to do. If one of "
    "the listed real flags is what it should have used, answer with that flag's exact "
    "name. If the tool has no flag for this, answer NONE and say how to do it correctly "
    "(for example shell redirection, an environment variable prefix, or a different "
    "subcommand). Reply with one JSON object only: "
    '{"meant": "<exact flag name or NONE>", "intent": "<what the agent wanted, a few '
    'words>", "fix": "<the correct way, one short sentence with the corrected command '
    'fragment>"}'
)


def key(tool: str, subcommand: str, ghost: str) -> str:
    return f"{tool}|{subcommand}|{ghost}"


def load() -> dict:
    return json.loads(RESOLUTIONS.read_text()) if RESOLUTIONS.exists() else {}


def save(res: dict) -> None:
    RESOLUTIONS.parent.mkdir(parents=True, exist_ok=True)
    RESOLUTIONS.write_text(json.dumps(dict(sorted(res.items())), indent=1) + "\n")


def resolve_with_model(tool: str, subcommand: str, ghost: str, command: str, stderr: str,
                       candidates: list[dict], model: str = "nemotron-ultra") -> dict | None:
    """Ask the frontier model. Returns {meant, intent, fix} or None if no model
    is reachable or the answer is not one of the allowed choices."""
    try:
        from ..llm.router import LLMRouter
        router = LLMRouter(max_attempts=6)
    except Exception:  # noqa: BLE001
        return None
    flag_lines = "\n".join(f"  {c['name']}  {c['summary'][:160]}" for c in candidates)
    user = (
        f"Tool: {tool}\nSubcommand being run: {subcommand}\n"
        f"The agent ran:\n  {command[:600]}\n"
        f"The tool's error (if any): {stderr[:300] or '(none captured)'}\n"
        f"Nonexistent flag the agent passed: {ghost}\n\n"
        f"Real flags of this subcommand (and global options):\n{flag_lines}\n"
    )
    try:
        res = router.chat(model, [{"role": "system", "content": _SYSTEM},
                                  {"role": "user", "content": user}],
                          max_tokens=400, temperature=0.0)
    except Exception:  # noqa: BLE001
        return None
    text = res.content.strip()
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        out = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    meant = str(out.get("meant", "")).strip()
    allowed = {c["name"] for c in candidates}
    if meant != "NONE" and meant not in allowed:
        return None
    return {"meant": meant, "intent": str(out.get("intent", ""))[:120],
            "fix": str(out.get("fix", ""))[:240], "by": model}
