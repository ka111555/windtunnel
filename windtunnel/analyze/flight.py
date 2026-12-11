"""Write step-level blame into the graph, for live trials and recorded ones.

`write_step_blame` turns the facts of one step (analyze.steps) into graph
structure:

  (Step)-[:INVOKED]->(Flag)                         real flags it passed
  (Step)-[:INVOKED]->(GhostFlag)-[:MISTAKEN_FOR]->(Command|Flag)
  (Trial)-[:HIT]->(Failure {kind:'ghost_flag'})-[:BLAMES]->(GhostFlag)
  (Trial)-[:HIT]->(Failure {kind:'misplaced_flag'})-[:BLAMES]->(Flag)

`reanalyze` re-derives all of that for every recorded step from its stored
command and exit code, so improving the analyzer improves old flights too.
"""
from __future__ import annotations

from ..graph import Store
from ..ingest.embed import embed_one
from . import intent
from .steps import Surface, analyze_command, load_surface

STEP_KINDS = ("ghost_flag", "misplaced_flag")


def ghost_id(tool: str, subcommand: str, text: str) -> str:
    return f"{tool}/ghost/{subcommand}/{text}"


def _candidates(store: Store, surface: Surface, subcommand: str, text: str, k: int = 14) -> list[dict]:
    """The real flags an agent could have meant: the subcommand's own flags
    plus global options, ranked by embedding similarity to the ghost."""
    vec = embed_one(text.lstrip("-").replace("-", " "))
    scope = [subcommand, "(global)"] if subcommand != "(global)" else ["(global)"]
    return store.query(
        "MATCH (f:Flag) SEARCH f IN (VECTOR INDEX flag_vec FOR $q "
        "WHERE f.tool = $t AND f.command IN $scope LIMIT $k) SCORE AS s "
        "RETURN f.id AS id, f.name AS name, f.summary AS summary, round(s, 4) AS sim "
        "ORDER BY s DESC", {"q": vec, "t": surface.tool, "scope": scope, "k": k})


def _resolve_ghost(store: Store, surface: Surface, subcommand: str, text: str,
                   example: dict, resolutions: dict, allow_model: bool) -> dict:
    """What the agent meant by a ghost flag (see analyze.intent for the order)."""
    name = text.lstrip("-")
    if name in surface.commands:
        return {"label": "Command", "end": f"{surface.tool}/{name}", "sim": 1.0, "how": "subcommand",
                "intent": f"run the `{name}` subcommand",
                "fix": f"`{name}` is a subcommand: `{surface.tool} {name} ...`, not `--{name}`"}
    cands = _candidates(store, surface, subcommand, text)
    by_name = {c["name"]: c for c in cands}
    key = intent.key(surface.tool, subcommand, text)
    res = resolutions.get(key)
    if res is None and allow_model:
        res = intent.resolve_with_model(surface.tool, subcommand, text, example.get("command", ""),
                                        example.get("stderr", ""), cands)
        if res:
            resolutions[key] = res
    if res:
        out = {"how": "model", "intent": res["intent"], "fix": res["fix"], "by": res["by"]}
        if res["meant"] != "NONE" and res["meant"] in by_name:
            c = by_name[res["meant"]]
            return {"label": "Flag", "end": c["id"], "sim": c["sim"], **out}
        return {"label": None, **out}  # the tool has no equivalent
    if cands:
        c = cands[0]
        return {"label": "Flag", "end": c["id"], "sim": c["sim"], "how": "nearest",
                "intent": "", "fix": ""}
    return {}


def write_step_blame(store: Store, surface: Surface, trial_id: str, steps: list[dict], *,
                     allow_model: bool = True) -> dict:
    """`steps`: dicts with id, command, exit_code (and stderr_head). Returns
    counts written. New ghosts are resolved with analyze.intent; set
    allow_model=False to use only recorded resolutions and the fallback."""
    tool = surface.tool
    invoked_flag, ghost_rows, ghost_inv, fail_rows, hit, blame_ghost, blame_flag = \
        [], {}, [], [], [], [], []
    for st in steps:
        facts = analyze_command(st["command"] or "", st.get("exit_code"), surface)
        for fid in facts.real_flag_ids:
            invoked_flag.append({"start": st["id"], "end": fid})
        for sub, text in facts.ghosts:
            gid = ghost_id(tool, sub, text)
            ghost_rows.setdefault(gid, {"id": gid, "tool": tool, "text": text, "subcommand": sub,
                                        "_example": {"command": st["command"] or "",
                                                     "stderr": st.get("stderr_head") or ""}})
            ghost_inv.append({"start": st["id"], "end": gid})
            fid = f"{st['id']}/ghost/{text}"
            fail_rows.append({"id": fid, "tool": tool, "trial": trial_id, "kind": "ghost_flag",
                              "summary": f"passed nonexistent flag {text} to `{sub}`"})
            hit.append({"start": trial_id, "end": fid})
            blame_ghost.append({"start": fid, "end": gid})
        for sub, flag_id in facts.misplaced:
            name = flag_id.rsplit("/", 1)[-1]
            owner = flag_id.split("/")[1]
            fid = f"{st['id']}/misplaced/{name}"
            fail_rows.append({"id": fid, "tool": tool, "trial": trial_id, "kind": "misplaced_flag",
                              "summary": f"passed {name} to `{sub}`; it belongs to `{owner}` "
                                         f"(usage error, exit 2)"})
            hit.append({"start": trial_id, "end": fid})
            blame_flag.append({"start": fid, "end": flag_id})

    store.merge_rels("Step", "INVOKED", "Flag", invoked_flag)
    if ghost_rows:
        new = [g for g in ghost_rows.values()
               if not store.scalar("MATCH (g:GhostFlag {id:$id}) RETURN count(g)", {"id": g["id"]})]
        resolutions = intent.load()
        before = len(resolutions)
        for g in new:
            example = g.pop("_example")
            target = _resolve_ghost(store, surface, g["subcommand"], g["text"], example,
                                    resolutions, allow_model)
            g["embedding"] = embed_one(g["text"].lstrip("-").replace("-", " "))
            g["intent"] = target.get("intent", "")
            g["fix"] = target.get("fix", "")
            g["resolved_by"] = target.get("how", "")
            g["_target"] = target
        for g in ghost_rows.values():
            g.pop("_example", None)
        if new:
            targets = [g.pop("_target") for g in new]
            store.merge_nodes("GhostFlag", new, embed_field="embedding")
            for g, target in zip(new, targets, strict=True):
                if target.get("label"):
                    store.merge_rels("GhostFlag", "MISTAKEN_FOR", target["label"],
                                     [{"start": g["id"], "end": target["end"],
                                       "sim": target["sim"], "how": target["how"]}],
                                     props=["sim", "how"])
        if len(resolutions) != before:
            intent.save(resolutions)
        # every ghost points at the subcommand it was passed to, so the chain
        # reaches that command's help text (and its commit) even when the tool
        # has no equivalent flag at all
        store.merge_rels("GhostFlag", "PASSED_TO", "Command", [
            {"start": g["id"], "end": f"{tool}/{g['subcommand']}"} for g in ghost_rows.values()])
    store.merge_rels("Step", "INVOKED", "GhostFlag", ghost_inv)
    store.merge_nodes("Failure", fail_rows)
    store.merge_rels("Trial", "HIT", "Failure", hit)
    store.merge_rels("Failure", "BLAMES", "GhostFlag", blame_ghost)
    store.merge_rels("Failure", "BLAMES", "Flag", blame_flag)
    return {"ghost_failures": len(blame_ghost), "misplaced_failures": len(blame_flag),
            "flag_invocations": len(invoked_flag)}


def reanalyze(store: Store, tool: str) -> dict:
    """Recompute step-level blame for every recorded step of a tool."""
    surface = load_surface(store, tool)
    # Drop what the old analyzer derived; the raw steps stay untouched.
    store.write("MATCH (:Trial {tool:$t})-[:HIT]->(f:Failure) WHERE f.kind IN $k DETACH DELETE f",
                {"t": tool, "k": list(STEP_KINDS)})
    store.write("MATCH (s:Step {tool:$t})-[r:INVOKED]->() DELETE r", {"t": tool})
    store.write("MATCH (g:GhostFlag {tool:$t}) DETACH DELETE g", {"t": tool})
    trials = store.query("MATCH (t:Trial {tool:$t}) RETURN t.id AS id", {"t": tool})
    totals = {"trials": len(trials), "ghost_failures": 0, "misplaced_failures": 0,
              "flag_invocations": 0}
    for t in trials:
        steps = store.query(
            "MATCH (:Trial {id:$id})-[:HAS_STEP]->(s:Step) "
            "RETURN s.id AS id, s.command AS command, s.exit_code AS exit_code, "
            "s.stderr_head AS stderr_head ORDER BY s.idx",
            {"id": t["id"]})
        out = write_step_blame(store, surface, t["id"], steps)
        for k in ("ghost_failures", "misplaced_failures", "flag_invocations"):
            totals[k] += out[k]
    # keep the per-trial counters on Trial in step with the new analysis
    store.write(
        "MATCH (t:Trial {tool:$t}) "
        "OPTIONAL MATCH (t)-[:HAS_STEP]->(:Step)-[:INVOKED]->(g:GhostFlag) "
        "WITH t, count(g) AS ng OPTIONAL MATCH (t)-[:HIT]->(f:Failure) "
        "WITH t, ng, count(f) AS nf SET t.n_ghost = ng, t.n_failures = nf", {"t": tool})
    return totals
