"""A minimal, fully-instrumented tool-calling agent loop.

The loop is deliberately small and transparent so every turn is recorded
exactly: the model proposes tool calls, we execute them through a dispatch
function, feed the results back, and repeat until the model stops calling
tools or a turn cap is hit. Token usage is summed across turns. This is the
harness under test — the thing whose behaviour on a tool we are measuring —
so it adds no cleverness of its own beyond the loop.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from ..llm.router import LLMRouter


@dataclass
class ToolInvocation:
    name: str
    arguments: dict
    raw_arguments: str
    result: str
    exit_code: int | None = None


@dataclass
class Turn:
    index: int
    assistant_text: str
    invocations: list[ToolInvocation] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    backend: str = ""


@dataclass
class Transcript:
    turns: list[Turn] = field(default_factory=list)
    final_text: str = ""
    stop_reason: str = ""
    tokens_in: int = 0
    tokens_out: int = 0

    @property
    def tool_invocations(self) -> list[ToolInvocation]:
        return [inv for t in self.turns for inv in t.invocations]


Dispatch = Callable[[str, dict], tuple[str, int | None]]


def run_agent(
    router: LLMRouter,
    model: str,
    system: str,
    task: str,
    tools: list[dict],
    dispatch: Dispatch,
    *,
    max_turns: int = 12,
    max_tokens: int = 1200,
    on_event: Callable[[str, dict], None] | None = None,
) -> Transcript:
    """Run the loop. `on_event(kind, data)` is called as things happen —
    "call" before a tool runs, "result" after, "final" at the end — so a
    caller can stream a live view of the agent without changing the record."""
    emit = on_event or (lambda kind, data: None)
    messages: list[dict] = [
        {"role": "system", "content": system},
        {"role": "user", "content": task},
    ]
    tr = Transcript()
    for i in range(max_turns):
        res = router.chat(model, messages, tools=tools, max_tokens=max_tokens)
        turn = Turn(
            index=i,
            assistant_text=res.content or "",
            tokens_in=(res.usage or {}).get("prompt_tokens", 0),
            tokens_out=(res.usage or {}).get("completion_tokens", 0),
            backend=res.backend,
        )
        tr.tokens_in += turn.tokens_in
        tr.tokens_out += turn.tokens_out

        assistant_msg: dict = {"role": "assistant", "content": res.content or ""}
        if res.tool_calls:
            assistant_msg["tool_calls"] = res.tool_calls
        messages.append(assistant_msg)

        if not res.tool_calls:
            tr.final_text = res.content or ""
            tr.stop_reason = "final"
            tr.turns.append(turn)
            emit("final", {"text": tr.final_text, "tokens": tr.tokens_in + tr.tokens_out})
            return tr

        for call in res.tool_calls:
            fn = call.get("function", {})
            name = fn.get("name", "")
            raw_args = fn.get("arguments", "") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                args = {"_unparsed": raw_args}
            emit("call", {"turn": i, "tool": name, "args": args,
                          "tokens": tr.tokens_in + tr.tokens_out})
            result, code = dispatch(name, args)
            emit("result", {"turn": i, "exit_code": code, "result": result})
            turn.invocations.append(
                ToolInvocation(name=name, arguments=args, raw_arguments=raw_args,
                               result=result, exit_code=code)
            )
            messages.append({
                "role": "tool",
                "tool_call_id": call.get("id", f"call_{i}_{len(turn.invocations)}"),
                "content": result[:6000],
            })
        tr.turns.append(turn)

    tr.stop_reason = "max_turns"
    tr.final_text = tr.turns[-1].assistant_text if tr.turns else ""
    emit("final", {"text": "(turn limit reached)", "tokens": tr.tokens_in + tr.tokens_out})
    return tr
