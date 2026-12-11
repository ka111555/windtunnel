"""Run one trial: materialise the fixture, run the agent, gate the result,
and analyse the transcript into steps, ghost flags, and failures.

A trial is pure data in / data out: it returns a TrialRecord. Writing the
record into the Relate graph is fly.py's job, so a trial can also be run on
its own for debugging without touching the graph.
"""
from __future__ import annotations

import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from ..analyze.steps import StepFacts, Surface, analyze_command
from ..llm.router import LLMRouter
from ..tasks import Task
from .agent import Transcript, run_agent
from .arms import ArmSetup, bash_dispatch
from .sandbox import Sandbox


@dataclass
class StepRec:
    idx: int
    command: str
    exit_code: int | None
    facts: StepFacts
    stdout_bytes: int
    timed_out: bool
    stderr_head: str = ""

    @property
    def ghost_flags(self) -> list[str]:
        return [g for _, g in self.facts.ghosts]


@dataclass
class FailureRec:
    kind: str
    summary: str
    blame_label: str = ""     # Flag | GhostFlag | ExitCode | Command | ""
    blame_ref: str = ""       # id or ghost text


@dataclass
class TrialRecord:
    id: str
    task_id: str
    tool: str
    arm: str
    model: str
    generation: int
    split: str
    level: int
    passed: bool
    gate_detail: str
    tokens_in: int
    tokens_out: int
    n_steps: int
    wall_ms: int
    stop_reason: str
    steps: list[StepRec] = field(default_factory=list)
    ghost_flags: list[str] = field(default_factory=list)
    failures: list[FailureRec] = field(default_factory=list)


def _materialize(sandbox: Sandbox, task: Task, relate_bin: str) -> None:
    if not task.seed:
        return
    store = str(sandbox.dir / "graph.rl")
    subprocess.run(
        [relate_bin, "--database", store, task.seed],
        cwd=sandbox.dir, capture_output=True, text=True, timeout=30,
        env={"PATH": "/usr/bin:/bin", "HOME": str(sandbox.dir), "RELATE_TELEMETRY": "off"},
    )


def run_trial(
    router: LLMRouter,
    task: Task,
    arm: ArmSetup,
    model: str,
    *,
    relate_bin: str,
    surface: Surface,
    extra_known: set[str] | None = None,
    generation: int = 0,
    timeout: float = 30.0,
    max_turns: int = 12,
    on_event=None,
) -> TrialRecord:
    tid = f"{task.id}|{arm.name}|{model}|g{generation}|{uuid.uuid4().hex[:6]}"
    t0 = time.time()
    relate_bin = str(Path(relate_bin).resolve())
    sandbox = Sandbox(tool_bin_dir=str(Path(relate_bin).parent), timeout=timeout)
    try:
        _materialize(sandbox, task, relate_bin)
        dispatch = bash_dispatch(sandbox)
        tr = run_agent(router, model, arm.system, task.prompt, arm.tools, dispatch,
                       max_turns=max_turns, on_event=on_event)
        gate = task.gate(sandbox.dir)
    finally:
        sandbox.cleanup()

    steps, ghosts, failures = _analyze(tr, surface, extra_known or set())
    if not gate.passed:
        failures.append(FailureRec("gate_fail", f"gate failed: {gate.detail}"))

    return TrialRecord(
        id=tid, task_id=task.id, tool=task.tool, arm=arm.name, model=model,
        generation=generation, split=task.split, level=task.level,
        passed=gate.passed, gate_detail=gate.detail,
        tokens_in=tr.tokens_in, tokens_out=tr.tokens_out,
        n_steps=len(steps), wall_ms=int((time.time() - t0) * 1000),
        stop_reason=tr.stop_reason, steps=steps, ghost_flags=ghosts, failures=failures,
    )


def _analyze(tr: Transcript, surface: Surface,
             extra_known: set[str]) -> tuple[list[StepRec], list[str], list[FailureRec]]:
    """Per-step facts (flags, ghosts, misplaced flags) plus the failures that
    come from the *sequence* of steps: timeouts, retry spirals, error loops.
    Ghost and misplaced-flag failures are written from the step facts by
    analyze.flight, the same code that re-analyses recorded trials."""
    steps: list[StepRec] = []
    ghosts: list[str] = []
    failures: list[FailureRec] = []
    last_cmd = None
    repeat = 0
    fail_streak = 0
    for inv in tr.tool_invocations:
        if inv.name != "bash":
            continue
        command = inv.arguments.get("command", "")
        facts = analyze_command(command, inv.exit_code, surface, extra_known)
        stderr_head = ""
        if "stderr:" in inv.result:
            stderr_head = inv.result.split("stderr:", 1)[1].strip().splitlines()[0][:200] \
                if inv.result.split("stderr:", 1)[1].strip() else ""
        steps.append(StepRec(
            idx=len(steps), command=command, exit_code=inv.exit_code, facts=facts,
            stdout_bytes=len(inv.result), timed_out=(inv.exit_code == 124),
            stderr_head=stderr_head,
        ))
        ghosts += [g for _, g in facts.ghosts]
        if inv.exit_code == 124:
            failures.append(FailureRec("timeout", f"command timed out: {command[:80]}"))
        norm = command.strip()
        if norm == last_cmd:
            repeat += 1
            if repeat == 2:
                failures.append(FailureRec("retry_spiral", f"repeated the same command: {norm[:80]}"))
        else:
            repeat = 0
        last_cmd = norm
        if inv.exit_code not in (0, None):
            fail_streak += 1
            if fail_streak == 3:
                failures.append(FailureRec("error_loop", "three failing commands in a row without recovery"))
        else:
            fail_streak = 0
    return steps, ghosts, failures
