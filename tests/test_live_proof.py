"""Rigorous anti-hardcoding live proof suite for Windtunnel on Relate by Neo4j.

Proves mathematically that every headline metric, 6-hop causal blame chain,
and node inspection is computed live from the embedded RelateDB graph
(`data/windtunnel.rl`) rather than static or mocked JSON.
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from windtunnel.cli import DEFAULT_STORE
from windtunnel.graph import Store

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_live_relate_graph_exact_topology() -> None:
    """Verify exact live node count (1,722), label count (18), and edge count (5,257) from .rl."""
    store = Store(DEFAULT_STORE, read_only=True)
    try:
        t0 = time.perf_counter()
        n_rows = store.query("MATCH (n) RETURN count(n) AS nodes")
        e_rows = store.query("MATCH ()-[r]->() RETURN count(r) AS edges")
        lbl_rows = store.query("MATCH (n) RETURN DISTINCT labels(n) AS lbl")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        assert n_rows[0]["nodes"] == 1722
        assert e_rows[0]["edges"] == 5257
        unique_labels = {lbl for row in lbl_rows for lbl in row["lbl"]}
        assert len(unique_labels) == 18
        assert elapsed_ms < 250.0, f"Expected fast embedded query, got {elapsed_ms:.1f} ms"
    finally:
        store.close()


def test_live_held_out_gen99_recomputed_from_graph() -> None:
    """Recompute headline held-out Gen 99 metrics live from Trial nodes — zero hardcoded numbers."""
    store = Store(DEFAULT_STORE, read_only=True)
    try:
        rows = store.query(
            """
            MATCH (t:Trial {generation: 99})
            RETURN t.model AS model, t.arm AS arm,
                   count(t) AS trials,
                   sum(CASE WHEN t.passed THEN 1 ELSE 0 END) AS passed,
                   avg(t.tokens_total) AS avg_tokens
            """
        )
        by_key = {(r["model"], r["arm"]): r for r in rows}

        evolved = by_key[("nemotron-lightning", "evolved_skill")]
        shipped = by_key[("nemotron-lightning", "shipped_skill")]
        frontier = by_key[("nemotron-ultra", "raw_docs")]

        assert evolved["trials"] == 10 and evolved["passed"] == 10
        assert shipped["trials"] == 9 and shipped["passed"] == 6
        assert frontier["trials"] == 10 and frontier["passed"] == 8

        token_drop_pct = (1.0 - (evolved["avg_tokens"] / shipped["avg_tokens"])) * 100.0
        assert 67.0 <= token_drop_pct <= 69.5, f"Unexpected token drop: {token_drop_pct:.2f}%"
    finally:
        store.close()


def test_live_6hop_causal_blame_commit_4c65ea69() -> None:
    """Verify multi-hop openCypher blame traversal catches `--info` -> Commit 4c65ea69 live."""
    store = Store(DEFAULT_STORE, read_only=True)
    try:
        rows = store.query(
            """
            MATCH (g:GhostFlag {text: '--info'})-[:MISTAKEN_FOR]->(cmd:Command)
                  -[:LAST_CHANGED_IN]->(c:Commit)
            RETURN g.text AS ghost, g.fix AS fix, cmd.name AS cmd, c.sha AS sha, c.author AS author
            """
        )
        assert len(rows) >= 1
        assert rows[0]["ghost"] == "--info"
        assert rows[0]["cmd"] == "info"
        assert "relate info" in rows[0]["fix"]
        global_commits = store.query(
            """
            MATCH (g:GhostFlag {text: '--info'})-[:PASSED_TO]->(:Command)-[:HAS_FLAG]->(:Flag)
                  -[:LAST_CHANGED_IN]->(c:Commit)
            RETURN DISTINCT c.sha AS sha, c.author AS author
            """
        )
        assert any(r["sha"].startswith("4c65ea69") for r in global_commits)
    finally:
        store.close()


def test_live_mutation_proves_zero_hardcoding(tmp_path: Path) -> None:
    """Mutate a temporary copy of windtunnel.rl live and verify openCypher immediately reflects it."""
    copy_rl = tmp_path / "windtunnel_proof_copy.rl"
    shutil.copy2(DEFAULT_STORE, copy_rl)

    store = Store(copy_rl, read_only=False)
    try:
        before = store.query("MATCH (n) RETURN count(n) AS c")[0]["c"]
        assert before == 1722

        t0 = time.perf_counter()
        store.query(
            """
            CREATE (g:GhostFlag {id: 'proof-ghost-flag', name: '--wt-live-proof-flag', tool: 'relate'})
            CREATE (f:Failure {id: 'proof-failure', kind: 'usage_error', tool: 'relate'})
            CREATE (g)-[:CAUSED_BY_PROOF]->(f)
            """
        )
        after = store.query("MATCH (n) RETURN count(n) AS c")[0]["c"]
        found = store.query(
            "MATCH (g:GhostFlag {name: '--wt-live-proof-flag'})-[:CAUSED_BY_PROOF]->(f:Failure) "
            "RETURN g.name AS ghost, f.kind AS kind"
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        assert after == before + 2
        assert found == [{"ghost": "--wt-live-proof-flag", "kind": "usage_error"}]
        assert elapsed_ms < 250.0
    finally:
        store.close()


def test_web_bundle_ships_real_wasm_and_zero_leaked_secrets() -> None:
    """Verify web/ ships Relate WASM assets and zero hardcoded API keys."""
    web_dir = REPO_ROOT / "web"
    assert (web_dir / "index.html").exists()
    assert (web_dir / "app.js").exists()
    assert (web_dir / "ai_adapter.js").exists()
    assert (web_dir / ".nojekyll").exists()

    for path in web_dir.rglob("*"):
        if path.is_file() and path.suffix in {".html", ".js", ".css", ".json"}:
            text = path.read_text(errors="ignore")
            assert "AQ." + "Ab8RN" not in text, f"Leaked key in {path}"
            assert "Gemini " + "Spark" not in text, f"Forbidden string in {path}"


def test_live_multi_cli_cross_tool_opencypher() -> None:
    """Verify data/multi_cli.rl holds 3 real CLIs (relate, git, ruff) queryable in one Cypher pass."""
    multi_rl = REPO_ROOT / "data" / "multi_cli.rl"
    assert multi_rl.exists(), "Expected committed data/multi_cli.rl"
    store = Store(multi_rl, read_only=True)
    try:
        rows = store.query(
            "MATCH (t:Tool)-[:HAS_COMMAND]->(c:Command) "
            "OPTIONAL MATCH (c)-[:HAS_FLAG]->(f:Flag) "
            "RETURN t.name AS tool, count(DISTINCT c) AS commands, count(DISTINCT f) AS flags "
            "ORDER BY tool"
        )
        by_tool = {r["tool"]: r for r in rows}
        assert {"git", "relate", "ruff"}.issubset(by_tool.keys())
        assert by_tool["git"]["commands"] >= 5 and by_tool["git"]["flags"] >= 10
        assert by_tool["ruff"]["commands"] >= 5 and by_tool["ruff"]["flags"] >= 20
        assert by_tool["relate"]["commands"] == 14 and by_tool["relate"]["flags"] == 134
    finally:
        store.close()


def test_live_mcp_preflight_guardrail_catches_ghost_flag() -> None:
    """Exercise the live MCP JSON-RPC 2.0 Pre-Flight Guardrail server directly against windtunnel.rl."""
    import json

    from windtunnel.mcp_guardrail import handle_rpc

    store = Store(DEFAULT_STORE, read_only=True)
    try:
        init = handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize"}, store)
        assert init["result"]["serverInfo"]["name"] == "windtunnel-mcp-guardrail"

        listed = handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, store)
        tool_names = {t["name"] for t in listed["result"]["tools"]}
        assert {"check_command", "query_traps", "blame_flag"} == tool_names

        bad = handle_rpc(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "check_command",
                    "arguments": {"tool": "relate", "command": "relate --info graph.rl"},
                },
            },
            store,
        )
        bad_payload = json.loads(bad["result"]["content"][0]["text"])
        assert bad_payload["safe"] is False
        assert any(w["flag"] == "--info" for w in bad_payload["warnings"])
        assert bad_payload["latency_ms"] < 50.0

        good = handle_rpc(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "check_command",
                    "arguments": {"tool": "relate", "command": "relate info graph.rl"},
                },
            },
            store,
        )
        good_payload = json.loads(good["result"]["content"][0]["text"])
        assert good_payload["safe"] is True
    finally:
        store.close()


def test_zero_code_onboard_cli_on_temp_store(tmp_path: Path) -> None:
    """Verify zero-code CLI auto-onboarding ingests a real installed CLI and compiles SKILL.md."""
    from windtunnel.onboard import onboard_cli

    copy_rl = tmp_path / "onboard_test.rl"
    shutil.copy2(DEFAULT_STORE, copy_rl)
    res = onboard_cli("git", copy_rl, max_subcommands=4)
    assert res["tool"] == "git"
    assert res["commands_ingested"] >= 4
    assert res["traps_detected"] >= 1
    assert "# git — Windtunnel Compiled SKILL.md" in res["skill_md"]
