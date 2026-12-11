"""The self-improving skill compiler.

One generation: read the failures the current skill still produces on the
training tasks, ground a revision in the tool's own docs (so new guardrails are
correct, not invented), ask a strong "compiler" model for a revised SKILL.md,
re-fly it on the training tasks, and keep it only if it does better — higher
pass rate, or the same pass rate for fewer tokens. Every accepted change is
recorded as a Patch that targets the failures it addresses, so each line of the
evolved skill traces back to the evidence that motivated it.

The loop learns only from training tasks. Held-out tasks are never shown to the
compiler and are scored separately by prove.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..graph import Store
from ..harness.fly import FlyPlan, fly, reset_flight
from ..ingest.embed import embed_one
from ..ingest.skill import split_skill_text
from ..llm.router import LLMRouter
from ..paths import CORPUS, SKILLS

SKILL_DIR = SKILLS

_COMPILER_SYSTEM = (
    "You improve the SKILL.md that teaches an AI coding agent to use a "
    "command-line tool. You are given the current skill, and evidence of how "
    "agents still fail or stumble when they follow it: the task, the exact "
    "commands they ran, the exit codes, and grounded excerpts from the tool's "
    "real documentation. Produce a REVISED SKILL.md that (1) adds short, "
    "correct guardrails that would prevent the observed failures — prefer "
    "concrete command recipes and explicit 'do NOT' notes over prose — using "
    "only syntax supported by the documentation excerpts, (2) trims redundant "
    "or low-value text so the skill costs fewer tokens, and (3) keeps the "
    "correct existing guidance. Keep it tight: a token budget, not a textbook.\n\n"
    "Trim HARD. The agent only drives the command-line tool, so DELETE every "
    "section that is not needed for that: other-language client guides "
    "(Python, Node.js, Java, Go, .NET, Swift, C, WebAssembly), selection/"
    "navigation tables, and long prose. The skill is reloaded on every turn, "
    "so its size is multiplied by the number of turns; aim to make the revised "
    "skill well under half the size of the current one while keeping the CLI "
    "recipes correct and adding the targeted guardrails.\n\n"
    "Output EXACTLY this structure and nothing else. Do not wrap it in code "
    "fences. The skill is raw markdown between the markers:\n"
    "===SKILL===\n"
    "<the full revised SKILL.md here>\n"
    "===PATCHES===\n"
    "<one line per change: a short summary, then ' :: ', then comma-separated "
    "task ids it addresses>"
)


def _parse_proposal(text: str) -> dict:
    """Parse the delimiter format into {skill_md, patches}. Robust to a long
    markdown skill with backticks, quotes and newlines (which JSON is not)."""
    text = text.strip()
    if "===SKILL===" not in text:
        raise ValueError("no ===SKILL=== marker in compiler output")
    after = text.split("===SKILL===", 1)[1]
    if "===PATCHES===" in after:
        skill, patch_block = after.split("===PATCHES===", 1)
    else:
        skill, patch_block = after, ""
    skill = skill.strip()
    # strip an accidental leading/trailing code fence
    skill = re.sub(r"^```[a-z]*\n", "", skill)
    skill = re.sub(r"\n```$", "", skill).strip()
    patches = []
    for line in patch_block.strip().splitlines():
        line = line.strip().lstrip("-* ").strip()
        if not line:
            continue
        if "::" in line:
            summary, addr = line.split("::", 1)
            ids = [a.strip() for a in re.split(r"[,\s]+", addr.strip()) if a.strip()]
        else:
            summary, ids = line, []
        patches.append({"summary": summary.strip(), "addresses": ids})
    return {"skill_md": skill, "patches": patches}


@dataclass
class GenResult:
    n: int
    skill_path: str
    train_pass: float
    train_tokens: float
    accepted: bool
    patches: list[dict] = field(default_factory=list)


def _ground(store: Store, tool: str, task_prompt: str, k: int = 2) -> list[str]:
    """Top doc chunks for a task prompt, to ground a guardrail in real syntax."""
    q = embed_one(task_prompt)
    rows = store.query(
        "MATCH (d:DocChunk) SEARCH d IN (VECTOR INDEX docchunk_vec FOR $q WHERE d.tool=$t LIMIT $k) "
        "SCORE AS s RETURN d.heading AS heading, d.text AS text ORDER BY s DESC",
        {"q": q, "t": tool, "k": k})
    return [f"## {r['heading']}\n{r['text'][:900]}" for r in rows]


def _evidence(store: Store, tool: str) -> tuple[str, list[str]]:
    """Build the evidence block for the compiler, grounded in docs.

    Evidence is friction on the training tasks: tasks that fail, and — just as
    important for a token budget — the stumbles agents recover from (failing
    commands, ghost flags, retry spirals) that cost turns and tokens even when
    the trial ultimately passes. Addressing these cuts tokens without losing
    pass rate.
    """
    tasks = store.query(
        "MATCH (t:Trial {tool:$t, split:'train'})-[:OF_TASK]->(task:Task) "
        "RETURN DISTINCT task.id AS id, task.title AS title, task.prompt AS prompt",
        {"t": tool})
    lines: list[str] = []
    grounded: set[str] = set()
    addressed: list[str] = []
    for task in tasks:
        fails = store.scalar(
            "MATCH (t:Trial {task:$id, split:'train', passed:false}) RETURN count(t)",
            {"id": task["id"]}) or 0
        bad_steps = store.query(
            "MATCH (t:Trial {task:$id, split:'train'})-[:HAS_STEP]->(s:Step) "
            "WHERE s.exit_code <> 0 "
            "RETURN DISTINCT s.command AS cmd, s.exit_code AS code LIMIT 5", {"id": task["id"]})
        kinds = store.query(
            "MATCH (t:Trial {task:$id, split:'train'})-[:HIT]->(f:Failure) "
            "RETURN f.kind AS kind, count(*) AS n ORDER BY n DESC", {"id": task["id"]})
        if not fails and not bad_steps and not kinds:
            continue  # this task runs clean; nothing to teach
        addressed.append(task["id"])
        status = "FAILS" if fails else "passes but agents stumble"
        lines.append(f"### Task: {task['title']} (id: {task['id']}) — {status}")
        lines.append(f"Goal: {task['prompt']}")
        if kinds:
            lines.append("Friction: " + ", ".join(f"{k['kind']}×{k['n']}" for k in kinds))
        for b in bad_steps:
            lines.append(f"  - exit {b['code']}: {b['cmd'][:140]}")
        for g in _ground(store, tool, task["prompt"] or task["title"]):
            if g not in grounded:
                grounded.add(g)
                lines.append(f"[doc] {g}")
        lines.append("")
    return "\n".join(lines), addressed


def propose(router: LLMRouter, model: str, current_skill: str, evidence: str) -> dict:
    user = (
        f"# Current SKILL.md\n\n{current_skill}\n\n"
        f"# How agents still fail with this skill\n\n{evidence}\n\n"
        "Now output the revised SKILL.md using the ===SKILL=== and ===PATCHES=== markers specified above."
    )
    res = router.chat(model, [
        {"role": "system", "content": _COMPILER_SYSTEM},
        {"role": "user", "content": user},
    ], max_tokens=7000, temperature=0.3)
    data = _parse_proposal(res.content)
    if not data["skill_md"].strip():
        raise ValueError("compiler returned no skill_md")
    return data


def _metrics(records) -> tuple[float, float]:
    n = len(records) or 1
    return sum(r.passed for r in records) / n, sum(r.tokens_in + r.tokens_out for r in records) / n


def evolve(
    store: Store, router: LLMRouter, tool: str, *,
    relate_bin: str, compiler_model: str, eval_models: list[str],
    generations: int = 3, seeds: int = 1,
) -> list[GenResult]:
    SKILL_DIR.mkdir(parents=True, exist_ok=True)
    shipped = (CORPUS / tool / "skill" / "SKILL.md").read_text()

    from ..tasks import tasks_for
    expected = len(tasks_for(tool, "train")) * len(eval_models) * seeds

    # Generation 0: the shipped skill, measured on train as the baseline.
    reset_flight(store, tool)
    base_plan = FlyPlan(tool=tool, arms=["shipped_skill"], models=eval_models, seeds=seeds, split="train")
    base_recs = fly(store, router, base_plan, relate_bin=relate_bin)
    if len(base_recs) < expected:
        raise RuntimeError(
            f"baseline run incomplete: {len(base_recs)}/{expected} trials ran "
            f"(likely provider errors). Aborting rather than reporting a false baseline.")
    base_pass, base_tokens = _metrics(base_recs)
    history = [GenResult(0, str(CORPUS / tool / "skill" / "SKILL.md"), base_pass, base_tokens, True)]
    _record_generation(store, tool, 0, base_pass, base_tokens, True, [], shipped, is_shipped=True)
    print(f"gen0 (shipped): train_pass={base_pass:.2f} avg_tokens={base_tokens:.0f}")

    best_skill = shipped
    best_pass, best_tokens = base_pass, base_tokens
    # Snapshot evidence from the best accepted generation so rejected candidates
    # never poison the next generation's compiler prompt.
    best_evidence, best_addressed = _evidence(store, tool)

    for g in range(1, generations + 1):
        if not best_evidence.strip():
            print(f"gen{g}: no remaining train failures to address; stopping")
            break
        try:
            proposal = propose(router, compiler_model, best_skill, best_evidence)
        except Exception as e:  # noqa: BLE001
            print(f"gen{g}: compiler failed ({e}); stopping")
            break
        new_skill = proposal["skill_md"]
        path = SKILL_DIR / f"{tool}.gen{g}.md"
        path.write_text(new_skill)

        # Re-fly the candidate on train (evolved_skill arm uses this text).
        reset_flight(store, tool)
        plan = FlyPlan(tool=tool, arms=["evolved_skill"], models=eval_models, seeds=seeds,
                       split="train", generation=g)
        recs = fly(store, router, plan, relate_bin=relate_bin, evolved_skill=new_skill)
        if len(recs) < expected:
            print(f"gen{g}: run incomplete ({len(recs)}/{expected} trials); rejecting this generation")
            history.append(GenResult(g, str(path), 0.0, 0.0, False, proposal["patches"]))
            continue
        gpass, gtokens = _metrics(recs)
        accepted = (gpass > best_pass + 1e-9) or (abs(gpass - best_pass) < 1e-9 and gtokens < best_tokens)
        print(f"gen{g}: train_pass={gpass:.2f} avg_tokens={gtokens:.0f} -> "
              f"{'ACCEPT' if accepted else 'reject'} (best {best_pass:.2f}/{best_tokens:.0f})")
        _record_generation(store, tool, g, gpass, gtokens, accepted, proposal["patches"],
                           new_skill, addressed=best_addressed, prev_skill=best_skill)
        history.append(GenResult(g, str(path), gpass, gtokens, accepted, proposal["patches"]))
        if accepted:
            best_skill, best_pass, best_tokens = new_skill, gpass, gtokens
            best_evidence, best_addressed = _evidence(store, tool)

    out = SKILL_DIR / f"{tool}.evolved.md"
    out.write_text(best_skill)
    (CORPUS / tool / "skill" / "SKILL.evolved.md").write_text(best_skill)
    print(f"\nbest evolved skill: train_pass={best_pass:.2f} avg_tokens={best_tokens:.0f} -> {out}")
    return history


def _record_generation(store: Store, tool: str, n: int, train_pass: float, train_tokens: float,
                       accepted: bool, patches: list[dict], skill_text: str, *,
                       addressed: list[str] | None = None, prev_skill: str | None = None,
                       is_shipped: bool = False) -> None:
    gid = f"{tool}/gen/{n}"
    store.merge_nodes("Generation", [{
        "id": gid, "tool": tool, "n": n, "train_pass": round(train_pass, 4),
        "train_tokens": round(train_tokens, 1), "accepted": accepted,
        "is_shipped": is_shipped, "skill_chars": len(skill_text),
    }])
    if is_shipped or not patches:
        return
    # New skill units become evolved SkillLine nodes; a Patch ADDS them and
    # TARGETS the tasks it addressed.
    prev_units = {u.text.strip() for u in split_skill_text(prev_skill or "")}
    new_units = split_skill_text(skill_text)
    added = [u for u in new_units if u.text.strip() not in prev_units]

    patch_rows, adds, targets, prod = [], [], [], []
    sl_rows = []
    for i, p in enumerate(patches):
        pid = f"{gid}/patch/{i}"
        patch_rows.append({"id": pid, "tool": tool, "generation": n,
                           "summary": p.get("summary", "")[:400]})
        prod.append({"start": gid, "end": pid})
        for task_id in p.get("addresses", []) or (addressed or []):
            targets.append({"start": pid, "end": task_id})
    # Attribute each added skill line to the patch whose summary it is most
    # similar to (embedding cosine), so provenance points at the change that
    # actually introduced the line rather than lumping every line on patch 0.
    owner = _attribute(added, patches)
    for j, u in enumerate(added):
        sid = f"{gid}/skillline/{j}"
        sl_rows.append({"id": sid, "tool": tool, "ordinal": j, "text": u.text[:1000],
                        "section": u.section, "variant": "evolved", "generation": n})
        if patches:
            adds.append({"start": f"{gid}/patch/{owner[j]}", "end": sid})

    store.merge_nodes("Patch", patch_rows)
    store.merge_nodes("SkillLine", sl_rows)
    store.merge_rels("Generation", "PRODUCED", "Patch", prod)
    store.merge_rels("Patch", "ADDS", "SkillLine", adds)
    store.merge_rels("Patch", "TARGETS", "Task", targets)


def _attribute(units, patches: list[dict]) -> list[int]:
    """Index of the most similar patch summary for each added skill unit."""
    if not units or not patches:
        return [0] * len(units)
    import numpy as np

    from ..ingest.embed import embed
    U = np.array(embed([u.text[:1000] for u in units]))
    P = np.array(embed([p.get("summary", "") or "patch" for p in patches]))
    U /= np.linalg.norm(U, axis=1, keepdims=True) + 1e-9
    P /= np.linalg.norm(P, axis=1, keepdims=True) + 1e-9
    return [int(i) for i in np.argmax(U @ P.T, axis=1)]


def reattribute(store: Store, tool: str) -> int:
    """Re-run line-to-patch attribution for every recorded generation (used to
    upgrade graphs written when every added line was attached to patch 0)."""
    moved = 0
    for g in store.query("MATCH (g:Generation {tool:$t}) WHERE g.n > 0 RETURN g.n AS n", {"t": tool}):
        gid = f"{tool}/gen/{g['n']}"
        patches = store.query(
            "MATCH (:Generation {id:$g})-[:PRODUCED]->(p:Patch) RETURN p.id AS id, p.summary AS summary "
            "ORDER BY p.id", {"g": gid})
        lines = store.query(
            "MATCH (s:SkillLine {tool:$t, variant:'evolved', generation:$n}) "
            "RETURN s.id AS id, s.text AS text ORDER BY s.ordinal", {"t": tool, "n": g["n"]})
        if not patches or not lines:
            continue
        units = [type("U", (), {"text": r["text"]})() for r in lines]
        owner = _attribute(units, [{"summary": p["summary"]} for p in patches])
        store.write("MATCH (:Generation {id:$g})-[:PRODUCED]->(:Patch)-[r:ADDS]->() DELETE r", {"g": gid})
        rows = [
            {"start": patches[o]["id"], "end": ln["id"]}
            for o, ln in zip(owner, lines, strict=True)
        ]
        store.merge_rels("Patch", "ADDS", "SkillLine", rows)
        moved += len(lines)
    return moved
