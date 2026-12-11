"""The `windtunnel` command line.

    windtunnel scan       --tool relate        ingest the tool surface + detect traps
    windtunnel fly        --tool relate ...    run agent trials into the graph
    windtunnel trial      TASK --arm A --model M --live   watch one agent fly, live
    windtunnel blame      --tool relate        link trap predictions, print fix targets
    windtunnel evolve     --tool relate ...    run the self-improving skill compiler
    windtunnel prove      --tool relate ...    score the evolved skill on held-out tasks
    windtunnel reanalyze  --tool relate        re-derive step blame for recorded flights
    windtunnel check | repair                  find / fix structural damage in the graph
    windtunnel export     --tool relate        write web/data/{graph.cypher,report.json}
    windtunnel pipeline   --tool relate        scan -> evolve -> prove -> export, end to end
    windtunnel providers                       show configured LLM APIs and auto-resolved models
    windtunnel schema                          print the Windtunnel Relate graph ontology
    windtunnel query      "MATCH (n) RETURN ..."   run Cypher against the graph

The relate binary is $RELATE_BIN or `relate` on PATH.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .paths import REPO, relate_bin

DEFAULT_STORE = str(REPO / "data" / "windtunnel.rl")


def _store(path: str, *, read_only: bool = False):
    from .graph import Store

    return Store(path, read_only=read_only, apply_schema=not read_only)


def _resolve_cli_model(model: str, role: str) -> str:
    from .llm.models import resolve_model

    chosen = resolve_model(model, role=role)
    if chosen != model:
        print(f"[windtunnel] {role} model '{model}' unavailable for current keys -> using '{chosen}'")
    return chosen


def cmd_scan(a) -> None:
    from .analyze.traps import detect_all
    from .ingest.build import build_tool

    store = _store(a.store)
    print("ingesting", a.tool, "...")
    print(
        "  surface:",
        build_tool(store, a.tool, corpus_root=str(REPO / "corpus"), with_git=not a.no_git),
    )
    print("  traps:", detect_all(store, a.tool))
    store.close()


def cmd_fly(a) -> None:
    from .harness.fly import FlyPlan, fly
    from .llm.router import LLMRouter

    store = _store(a.store)
    models = [_resolve_cli_model(m.strip(), "small") for m in a.models.split(",") if m.strip()]
    plan = FlyPlan(
        tool=a.tool,
        arms=a.arms.split(","),
        models=models,
        seeds=a.seeds,
        split=a.split,
        generation=a.generation,
    )
    evolved = None
    if "evolved_skill" in plan.arms:
        evolved = (REPO / "data" / "skills" / f"{a.tool}.evolved.md").read_text()
    recs = fly(
        store,
        LLMRouter(),
        plan,
        relate_bin=relate_bin(),
        evolved_skill=evolved,
        max_workers=a.workers,
    )
    passed = sum(r.passed for r in recs)
    print(f"{len(recs)} trials written (generation {a.generation}), {passed} passed")
    store.close()


def cmd_trial(a) -> None:
    from .harness.live import run_live

    model = _resolve_cli_model(a.model, "small")
    run_live(a.task, a.arm, model, store_path=a.store, record=a.record)


def cmd_blame(a) -> None:
    from .analyze.blame import fix_targets, ghost_leaderboard, link_predictions, scorecard

    store = _store(a.store)
    card = link_predictions(store, a.tool)
    if a.generation is not None:
        card = scorecard(store, a.tool, a.generation)
    print("scorecard:", json.dumps(card, indent=1))
    print("\nfix targets:")
    for t in fix_targets(store, a.tool, a.split):
        print(f"  [{t.kind}] {t.label} fails={t.failed_trials} — {t.detail}")
    print("\nghost leaderboard:")
    for g in ghost_leaderboard(store, a.tool):
        print(" ", g)
    store.close()


def cmd_evolve(a) -> None:
    from .evolve.compiler import evolve
    from .llm.router import LLMRouter

    store = _store(a.store)
    compiler = _resolve_cli_model(a.compiler, "compiler")
    eval_models = [_resolve_cli_model(m.strip(), "small") for m in a.eval.split(",") if m.strip()]
    evolve(
        store,
        LLMRouter(),
        a.tool,
        relate_bin=relate_bin(),
        compiler_model=compiler,
        eval_models=eval_models,
        generations=a.gens,
        seeds=a.seeds,
    )
    store.close()


def cmd_prove(a) -> None:
    from .evolve.prove import prove
    from .llm.router import LLMRouter

    store = _store(a.store)
    frontier = _resolve_cli_model(a.frontier, "frontier")
    small = _resolve_cli_model(a.small, "small")
    out = prove(
        store,
        LLMRouter(),
        a.tool,
        relate_bin=relate_bin(),
        frontier=frontier,
        small=small,
        seeds=a.seeds,
        max_workers=a.workers,
    )
    print(json.dumps(out["headline"], indent=2, default=str))
    store.close()


def cmd_reanalyze(a) -> None:
    from .analyze.flight import reanalyze

    store = _store(a.store)
    print(reanalyze(store, a.tool))
    store.close()


def cmd_check(a) -> None:
    from .graph.maintenance import check

    store = _store(a.store, read_only=True)
    print(check(store))
    store.close()


def cmd_repair(a) -> None:
    from .graph.maintenance import check, rebuild_vector_indexes, repair

    store = _store(a.store)
    print("repaired:", repair(store))
    print("rebuilt indexes:", rebuild_vector_indexes(store))
    print("now:", check(store))
    store.close()


def cmd_export(a) -> None:
    from .graph.export import export_cypher, export_report

    store = _store(a.store, read_only=True)
    web = REPO / "web" / "data"
    web.mkdir(parents=True, exist_ok=True)
    n = export_cypher(store, web / "graph.cypher")
    export_report(store, a.tool, web / "report.json", frontier=a.frontier, small=a.small)
    print(f"exported {n} nodes -> {web}/graph.cypher, report.json")
    store.close()


def cmd_query(a) -> None:
    store = _store(a.store, read_only=True)
    rows = store.query(a.cypher)
    for r in rows[:a.limit]:
        print(r)
    print(f"({len(rows)} rows)")
    store.close()


def cmd_pipeline(a) -> None:
    from .pipeline import run_pipeline

    frontier = _resolve_cli_model(a.frontier, "frontier")
    small = _resolve_cli_model(a.small, "small")
    stumbler = _resolve_cli_model(a.stumbler, "stumbler")
    run_pipeline(
        a.tool,
        store_path=a.store,
        relate_bin=relate_bin(),
        frontier=frontier,
        small=small,
        stumbler=stumbler,
        gens=a.gens,
        seeds=a.seeds,
        with_git=not a.no_git,
    )


def cmd_providers(_a) -> None:
    from .llm.models import available_models, available_providers, resolve_model
    from .llm.providers import PROVIDERS

    info = {
        "providers": {
            name: {
                "available": prov.available(),
                "env": [prov.key_env] + ([prov.url_env] if prov.url_env else []),
            }
            for name, prov in PROVIDERS.items()
        },
        "available_providers": available_providers(),
        "available_models": available_models(),
        "auto_roles": {
            role: resolve_model("auto", role=role)
            for role in ("frontier", "small", "stumbler", "compiler")
        },
    }
    print(json.dumps(info, indent=2))


def cmd_schema(_a) -> None:
    from .graph.schema import ONTOLOGY

    print(json.dumps(ONTOLOGY, indent=2))




def cmd_onboard(args: argparse.Namespace) -> None:
    from windtunnel.onboard import onboard_cli

    summary = onboard_cli(args.cmd_name, Path(args.store), max_subcommands=args.max_subcommands)
    if args.out_skill:
        Path(args.out_skill).write_text(summary["skill_md"])
    print(json.dumps({k: v for k, v in summary.items() if k != "skill_md"}, indent=2))


def cmd_mcp(args: argparse.Namespace) -> None:
    from windtunnel.mcp_guardrail import serve_stdio

    serve_stdio(Path(args.store))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="windtunnel",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--store", default=os.environ.get("WT_STORE", DEFAULT_STORE))
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan")
    s.add_argument("--tool", default="relate")
    s.add_argument("--no-git", action="store_true")
    s.set_defaults(fn=cmd_scan)

    s = sub.add_parser("fly")
    s.add_argument("--tool", default="relate")
    s.add_argument("--arms", default="raw_docs,shipped_skill,evolved_skill")
    s.add_argument("--models", default="nemotron-lightning")
    s.add_argument("--seeds", type=int, default=1)
    s.add_argument("--split", default=None)
    s.add_argument("--generation", type=int, default=0)
    s.add_argument("--workers", type=int, default=4)
    s.set_defaults(fn=cmd_fly)

    s = sub.add_parser("trial")
    s.add_argument("task")
    s.add_argument("--arm", default="shipped_skill")
    s.add_argument("--model", default="nemotron-lightning")
    s.add_argument("--live", action="store_true", help="stream the agent's moves (always on)")
    s.add_argument("--record", default=None, help="also write the event stream to this JSON file")
    s.set_defaults(fn=cmd_trial)

    s = sub.add_parser("blame")
    s.add_argument("--tool", default="relate")
    s.add_argument("--split", default="train")
    s.add_argument(
        "--generation",
        type=int,
        default=None,
        help="score traps only against this generation's trials",
    )
    s.set_defaults(fn=cmd_blame)

    s = sub.add_parser("evolve")
    s.add_argument("--tool", default="relate")
    s.add_argument("--compiler", default="nemotron-ultra")
    s.add_argument("--eval", default="nemotron-lightning")
    s.add_argument("--gens", type=int, default=3)
    s.add_argument("--seeds", type=int, default=2)
    s.set_defaults(fn=cmd_evolve)

    s = sub.add_parser("prove")
    s.add_argument("--tool", default="relate")
    s.add_argument("--frontier", default="nemotron-ultra")
    s.add_argument("--small", default="nemotron-lightning")
    s.add_argument("--seeds", type=int, default=2)
    s.add_argument("--workers", type=int, default=4)
    s.set_defaults(fn=cmd_prove)

    s = sub.add_parser("reanalyze")
    s.add_argument("--tool", default="relate")
    s.set_defaults(fn=cmd_reanalyze)

    s = sub.add_parser("check")
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("repair")
    s.set_defaults(fn=cmd_repair)

    s = sub.add_parser("export")
    s.add_argument("--tool", default="relate")
    s.add_argument("--frontier", default="nemotron-ultra")
    s.add_argument("--small", default="nemotron-lightning")
    s.set_defaults(fn=cmd_export)

    s = sub.add_parser("query")
    s.add_argument("cypher")
    s.add_argument("--limit", type=int, default=50)
    s.set_defaults(fn=cmd_query)

    s = sub.add_parser("pipeline")
    s.add_argument("--tool", default="relate")
    s.add_argument("--frontier", default="nemotron-ultra")
    s.add_argument("--small", default="nemotron-lightning")
    s.add_argument("--stumbler", default="nemotron-bolt")
    s.add_argument("--gens", type=int, default=3)
    s.add_argument("--seeds", type=int, default=2)
    s.add_argument("--no-git", action="store_true")
    s.set_defaults(fn=cmd_pipeline)

    s = sub.add_parser("providers")
    s.set_defaults(fn=cmd_providers)

    s = sub.add_parser("onboard", help="Zero-code auto-onboarding for any installed CLI")
    s.add_argument("--cmd", dest="cmd_name", required=True, help="Installed CLI command, e.g. git, ruff, gh")
    s.add_argument("--max-subcommands", type=int, default=8)
    s.add_argument("--out-skill", default=None, help="Optional path to write compiled starter SKILL.md")
    s.set_defaults(fn=cmd_onboard)

    s = sub.add_parser("mcp", help="Run live MCP Pre-Flight Guardrail JSON-RPC stdio server")
    s.set_defaults(fn=cmd_mcp)

    s = sub.add_parser("schema")
    s.set_defaults(fn=cmd_schema)

    args = p.parse_args(argv)
    args.fn(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
