"""Orchestrate many trials and write them into the Relate graph.

Trials run concurrently — the slow parts are the model calls and the sandbox
subprocesses, and the router absorbs the provider rate limits — but every
graph write happens serially in the main thread, because a relate store has a
single writer. Each trial becomes a Trial node with its Steps, Failures, and
GhostFlags; a ghost flag is embedded and matched to the nearest real Flag with
a vector SEARCH, so the graph records what the agent probably meant.
"""
from __future__ import annotations

import concurrent.futures as cf
from dataclasses import dataclass
from pathlib import Path

from ..analyze.flight import write_step_blame
from ..analyze.steps import Surface, load_surface
from ..graph import Store
from ..llm.router import LLMRouter
from ..paths import CORPUS
from ..tasks import Task, tasks_for
from .arms import ArmSetup, build_cli_arm
from .trial import TrialRecord, run_trial

ARM_DETAIL = {
    "raw_docs": "Drive the CLI via bash, given the tool's raw --help / agent briefing",
    "shipped_skill": "Drive the CLI via bash, given the tool's shipped SKILL.md",
    "evolved_skill": "Drive the CLI via bash, given Windtunnel's evolved SKILL.md",
    "mcp": "Call the tool's MCP tools directly, no shell",
}


@dataclass
class FlyPlan:
    tool: str
    arms: list[str]
    models: list[str]
    seeds: int = 1
    generation: int = 0
    split: str | None = None            # restrict tasks to a split
    task_ids: list[str] | None = None   # or an explicit task list


def known_flags(store: Store, tool: str, corpus_root: str | Path = CORPUS) -> set[str]:
    """The complete flag vocabulary for ghost detection: Flag nodes plus a
    scrape of every --flag token in the frozen CLI help. The scrape covers
    aliases and oddly-spaced entries the structured parser may miss, so a real
    flag is never miscounted as a ghost."""
    import re
    names = {r["name"] for r in store.query(
        "MATCH (f:Flag {tool:$t}) RETURN DISTINCT f.name AS name", {"t": tool})}
    cli_dir = Path(corpus_root) / tool / "cli"
    if cli_dir.exists():
        for p in cli_dir.glob("*.txt"):
            for m in re.findall(r"--[a-z][a-z0-9-]+", p.read_text()):
                names.add(m)
    return names


def delete_trials(store: Store, tool: str, generation: int | None = None) -> None:
    """Delete trials (and the steps and failures they own) for a tool,
    optionally only one generation. Ownership is followed through the
    HAS_STEP / HIT edges, so nothing is left orphaned."""
    where = "{tool:$t}" if generation is None else "{tool:$t, generation:$g}"
    params = {"t": tool, "g": generation}
    store.write(f"MATCH (t:Trial {where})-[:HAS_STEP]->(s:Step) DETACH DELETE s", params)
    store.write(f"MATCH (t:Trial {where})-[:HIT]->(f:Failure) DETACH DELETE f", params)
    store.write(f"MATCH (t:Trial {where}) DETACH DELETE t", params)
    # A ghost flag no remaining step invokes is stale.
    store.write(
        "MATCH (g:GhostFlag {tool:$t}) WHERE NOT ()-[:INVOKED]->(g) DETACH DELETE g", {"t": tool})


def reset_flight(store: Store, tool: str) -> None:
    """Delete the whole flight record for a tool so a fresh run starts clean.
    The tool surface and traps are kept."""
    delete_trials(store, tool)


def ensure_meta(store: Store, tasks: list[Task], arms: list[str]) -> None:
    store.merge_nodes("Task", [{
        "id": t.id, "tool": t.tool, "title": t.title, "level": t.level,
        "split": t.split, "prompt": t.prompt,
    } for t in tasks])
    store.merge_nodes("Arm", [{
        "id": a, "name": a, "detail": ARM_DETAIL.get(a, a),
    } for a in arms])


def _build_arm(arm: str, tool: str, evolved_skill: str | None) -> ArmSetup:
    if arm == "mcp":
        from .mcp_arm import build_mcp_arm
        return build_mcp_arm(tool)
    return build_cli_arm(arm, tool, evolved_skill=evolved_skill)


def fly(store: Store, router: LLMRouter, plan: FlyPlan, *, relate_bin: str,
        evolved_skill: str | None = None, max_workers: int = 6,
        timeout: float = 30.0) -> list[TrialRecord]:
    """Run every (task, arm, model, seed) of the plan concurrently and write
    each trial into the graph. Model calls and sandboxes run in threads; graph
    writes stay on this thread because a relate store has one writer."""
    tasks = (
        [t for t in tasks_for(plan.tool) if t.id in set(plan.task_ids)]
        if plan.task_ids else tasks_for(plan.tool, plan.split)
    )
    ensure_meta(store, tasks, plan.arms)
    surface = load_surface(store, plan.tool)
    extra = known_flags(store, plan.tool)
    arm_setups = {a: _build_arm(a, plan.tool, evolved_skill) for a in plan.arms}

    jobs = [
        (task, arm_setups[arm], model, seed)
        for task in tasks for arm in plan.arms
        for model in plan.models for seed in range(plan.seeds)
    ]

    records: list[TrialRecord] = []
    with cf.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {
            pool.submit(
                run_trial, router, task, arm, model,
                relate_bin=relate_bin, surface=surface, extra_known=extra,
                generation=plan.generation, timeout=timeout,
            ): (task, arm, model, seed)
            for (task, arm, model, seed) in jobs
        }
        for fut in cf.as_completed(futs):
            try:
                records.append(fut.result())
            except Exception as e:  # noqa: BLE001
                task, arm, model, seed = futs[fut]
                print(f"  trial error [{task.id}|{arm.name}|{model}]: {e}")

    for rec in records:
        write_trial(store, rec, surface)
    return records


def write_trial(store: Store, rec: TrialRecord, surface: Surface) -> None:
    """One trial into the graph: the Trial, its Steps (raw commands kept so the
    analysis can be re-run later), sequence-level failures, and step-level
    blame (real flags, ghosts, misplaced flags) via analyze.flight."""
    store.merge_nodes("Trial", [{
        "id": rec.id, "tool": rec.tool, "task": rec.task_id, "arm": rec.arm,
        "model": rec.model, "generation": rec.generation, "split": rec.split,
        "level": rec.level, "passed": rec.passed, "gate_detail": rec.gate_detail,
        "tokens_in": rec.tokens_in, "tokens_out": rec.tokens_out,
        "tokens_total": rec.tokens_in + rec.tokens_out,
        "n_steps": rec.n_steps, "wall_ms": rec.wall_ms, "stop_reason": rec.stop_reason,
        "n_ghost": len(rec.ghost_flags), "n_failures": len(rec.failures),
    }])
    store.merge_rels("Trial", "OF_TASK", "Task", [{"start": rec.id, "end": rec.task_id}])
    store.merge_rels("Trial", "USED_ARM", "Arm", [{"start": rec.id, "end": rec.arm}])

    step_rows = [{
        "id": f"{rec.id}/step/{s.idx}", "tool": rec.tool, "trial": rec.id, "idx": s.idx,
        "command": s.command[:2000],
        "exit_code": s.exit_code if s.exit_code is not None else -1,
        "stdout_bytes": s.stdout_bytes, "timed_out": s.timed_out,
        "stderr_head": s.stderr_head, "subcommands": s.facts.subcommands,
    } for s in rec.steps]
    store.merge_nodes("Step", step_rows)
    store.merge_rels("Trial", "HAS_STEP", "Step",
                     [{"start": rec.id, "end": r["id"]} for r in step_rows])

    # sequence-level failures (timeouts, retry spirals, error loops, gate)
    fail_rows = [{
        "id": f"{rec.id}/fail/{i}", "tool": rec.tool, "trial": rec.id, "kind": f.kind,
        "summary": f.summary[:300],
    } for i, f in enumerate(rec.failures)]
    store.merge_nodes("Failure", fail_rows)
    store.merge_rels("Trial", "HIT", "Failure",
                     [{"start": rec.id, "end": r["id"]} for r in fail_rows])

    blame_counts = write_step_blame(store, surface, rec.id, step_rows)
    total_failures = (
        len(rec.failures)
        + blame_counts["ghost_failures"]
        + blame_counts["misplaced_failures"]
    )
    store.write(
        "MATCH (t:Trial {id:$id}) SET t.n_ghost = $ng, t.n_failures = $nf",
        {"id": rec.id, "ng": blame_counts["ghost_failures"], "nf": total_failures},
    )
