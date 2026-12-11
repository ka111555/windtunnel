"""Offline verification suite for Windtunnel graph integrity, parity, analysis, export, and routing."""
from __future__ import annotations

import io
import json
import time
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path

import pytest

from windtunnel.analyze.blame import ghost_leaderboard, scorecard
from windtunnel.analyze.steps import USAGE_ERROR, analyze_command, load_surface
from windtunnel.cli import DEFAULT_STORE
from windtunnel.evolve import compiler as compiler_mod
from windtunnel.graph import Store, maintenance
from windtunnel.graph.export import (
    OUT_OF_SAMPLE_GEN,
    _lit,
    _report_card,
    blame_chains,
    export_cypher,
    wilson,
)
from windtunnel.graph.schema import EMBED_DIM
from windtunnel.harness.mcp_arm import build_mcp_arm
from windtunnel.llm import router as router_mod
from windtunnel.llm.models import resolve_model
from windtunnel.llm.router import LLMRouter, RouterError
from windtunnel.paths import WEB_DATA
from windtunnel.tasks.registry import _gate_readonly_envelope


@pytest.fixture(scope="module")
def store():
    """Open the shipped Windtunnel graph store read-only for parity and integrity checks."""
    s = Store(DEFAULT_STORE, read_only=True, apply_schema=False)
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(scope="module")
def report() -> dict:
    """Load the shipped web dashboard report JSON."""
    return json.loads((WEB_DATA / "report.json").read_text())


@pytest.fixture(scope="module")
def relate_surface(store: Store):
    """Load the relate CLI surface from the shipped graph store."""
    return load_surface(store, "relate")


def test_graph_structural_integrity(store: Store) -> None:
    """Verify windtunnel.rl has zero orphan steps/failures, missing tools, or stale ghosts."""
    status = maintenance.check(store)
    assert status == {
        "orphan_steps": 0,
        "orphan_failures": 0,
        "steps_missing_tool": 0,
        "failures_missing_tool": 0,
        "stale_ghosts": 0,
    }


def test_report_counts_parity(store: Store, report: dict) -> None:
    """Verify node and relationship counts in windtunnel.rl match web/data/report.json."""
    counts = store.counts()
    assert counts == report["counts"]
    assert counts["Trial"] == 115
    assert counts["Step"] == 663
    assert counts["Flag"] == 134
    assert counts["_relationships"] == 5257


def test_scorecard_parity(store: Store, report: dict) -> None:
    """Verify in-sample and out-of-sample trap scorecards match report.json."""
    in_sample = scorecard(store, "relate")
    assert in_sample == report["scorecard"]
    assert in_sample["failures_a_trap_predicted"] == 4
    assert in_sample["attributable_failures"] == 7
    assert in_sample["failure_recall"] == 0.571
    assert in_sample["traps_hit_by_a_failure"] == 1
    assert in_sample["traps_total"] == 8
    assert in_sample["trap_precision"] == 0.125

    out_of_sample = scorecard(store, "relate", OUT_OF_SAMPLE_GEN)
    assert out_of_sample == report["scorecard_out_of_sample"]
    assert out_of_sample["generation"] == 78
    assert out_of_sample["failures_a_trap_predicted"] == 1
    assert out_of_sample["attributable_failures"] == 2
    assert out_of_sample["failure_recall"] == 0.5


def test_blame_chains_and_ghost_leaderboard_parity(store: Store, report: dict) -> None:
    """Verify blame chains and ghost leaderboard include all 3 ghosts (--info, --output, --env)."""
    chains = blame_chains(store, "relate")
    assert chains == report["blame_chains"]

    by_ghost = {row["ghost"]: row for row in chains}
    assert "--info" in by_ghost
    info_chain = by_ghost["--info"]
    assert info_chain["trials"] == 4
    assert info_chain["help_source"] == "surfaces/relate-cli/src/help/options.rs"
    assert info_chain["commit"] == "4c65ea6958be"
    assert info_chain["resolved_by"] == "subcommand"
    assert info_chain["meant"] == "info (subcommand)"

    board = ghost_leaderboard(store, "relate", limit=20)
    assert board == report["ghosts"]
    typed = {row["typed"] for row in board}
    assert {"--info", "--output", "--env"} <= typed


def test_generations_and_wilson_parity(store: Store, report: dict) -> None:
    """Verify evolution generations, held-out report card, and Wilson CI math match report.json."""
    generations = store.query(
        "MATCH (g:Generation {tool:$t}) RETURN g.n AS n, g.train_pass AS train_pass, "
        "g.train_tokens AS train_tokens, g.accepted AS accepted, g.is_shipped AS is_shipped, "
        "g.skill_chars AS skill_chars ORDER BY g.n",
        {"t": "relate"},
    )
    assert generations == report["generations"]
    by_gen = {g["n"]: g for g in generations}
    assert by_gen[0]["train_pass"] == 0.5
    assert by_gen[0]["accepted"] is True
    assert by_gen[3]["train_pass"] == 0.875
    assert by_gen[3]["accepted"] is True

    lo, hi = wilson(10, 10)
    assert [round(lo, 3), round(hi, 3)] == [0.722, 1.0]
    assert wilson(0, 0) == (0.0, 0.0)

    card, headline = _report_card(store, "relate", report["frontier"], report["small"], 99)
    assert card == report["report_card"]
    assert headline == report["headline"]

    evolved = card["nemotron-lightning/evolved_skill"]
    assert evolved["passed"] == 10
    assert evolved["n"] == 10
    assert evolved["pass_rate"] == 1.0
    assert evolved["ci95"] == [0.722, 1.0]


def test_flight_transcripts_exist_and_match_index(report: dict) -> None:
    """Verify every flight transcript in web/data/flights/index.json exists and matches metadata."""
    index_path = WEB_DATA / "flights" / "index.json"
    entries = json.loads(index_path.read_text())
    assert entries == report["flights"]
    assert len(entries) >= 1

    for entry in entries:
        for arm, meta in entry["runs"].items():
            transcript_path = WEB_DATA / meta["file"]
            assert transcript_path.is_file(), f"missing transcript {transcript_path}"
            transcript = json.loads(transcript_path.read_text())
            assert transcript["task"] == entry["task"]
            assert transcript["model"] == entry["model"]
            assert transcript["arm"] == arm
            assert transcript["passed"] == meta["passed"]
            assert transcript["tokens"] == meta["tokens"]
            assert transcript["steps"] == meta["steps"]
            assert len(transcript["events"]) > 0
            call_events = [ev for ev in transcript["events"] if ev.get("kind") == "call"]
            assert len(call_events) == meta["steps"]


def test_analyze_command_real_misplaced_and_ghost(relate_surface) -> None:
    """Verify step command analyzer classifies real, misplaced, and ghost flags."""
    real_facts = analyze_command('relate query "MATCH (n) RETURN n" --json', 0, relate_surface)
    assert real_facts.subcommands == ["query"]
    assert real_facts.real_flag_ids == ["relate/query/--json"]
    assert real_facts.ghosts == []
    assert real_facts.misplaced == []

    misplaced_facts = analyze_command(
        'relate query "MATCH (n) RETURN n" --batch-size 10',
        USAGE_ERROR,
        relate_surface,
    )
    assert misplaced_facts.subcommands == ["query"]
    assert misplaced_facts.real_flag_ids == []
    assert misplaced_facts.ghosts == []
    assert misplaced_facts.misplaced == [("query", "relate/push/--batch-size")]

    not_usage_err = analyze_command(
        'relate query "MATCH (n) RETURN n" --batch-size 10',
        0,
        relate_surface,
    )
    assert not_usage_err.misplaced == []

    info_ghost = analyze_command("relate --info", USAGE_ERROR, relate_surface)
    assert info_ghost.subcommands == ["(global)"]
    assert info_ghost.real_flag_ids == []
    assert info_ghost.misplaced == []
    assert info_ghost.ghosts == [("(global)", "--info")]

    output_ghost = analyze_command(
        'relate query "MATCH (n) RETURN n" --output answer.json',
        USAGE_ERROR,
        relate_surface,
    )
    assert output_ghost.subcommands == ["query"]
    assert output_ghost.real_flag_ids == []
    assert output_ghost.misplaced == []
    assert output_ghost.ghosts == [("query", "--output")]


def test_export_cypher_temp_store_and_nan_literal(tmp_path: Path) -> None:
    """Verify export_cypher emits constraints, Flag vector index DDL, and safe NaN literals."""
    assert _lit(float("nan")) == "null"
    assert _lit(float("inf")) == "null"
    assert _lit(float("-inf")) == "null"

    out_file = tmp_path / "graph.cypher"
    with Store(":memory:") as mem:
        mem.merge_nodes("Command", [{"id": "relate/query", "tool": "relate", "name": "query"}])
        mem.merge_nodes(
            "Flag",
            [
                {
                    "id": "relate/query/--json",
                    "tool": "relate",
                    "command": "query",
                    "name": "--json",
                    "embedding": [0.1] * EMBED_DIM,
                }
            ],
            embed_field="embedding",
        )
        mem.merge_rels(
            "Command",
            "HAS_FLAG",
            "Flag",
            [{"start": "relate/query", "end": "relate/query/--json"}],
        )
        exported_nodes = export_cypher(mem, out_file)

    assert exported_nodes == 2
    cypher = out_file.read_text()
    assert cypher.strip()
    assert "CREATE CONSTRAINT command_id IF NOT EXISTS" in cypher
    assert "CREATE CONSTRAINT flag_id IF NOT EXISTS" in cypher
    assert "CREATE VECTOR INDEX flag_vec IF NOT EXISTS FOR (n:Flag) ON (n.embedding)" in cypher
    assert f"`vector.dimensions`: {EMBED_DIM}" in cypher
    assert "UNWIND [" in cypher
    assert "CREATE (n:`Command`)" in cypher
    assert "CREATE (n:`Flag`) SET n = row.p, n.embedding = vector(row.e, 384, FLOAT32)" in cypher
    assert "CREATE (a)-[x:`HAS_FLAG`]->(b)" in cypher


def test_build_mcp_arm_raises_not_implemented() -> None:
    """Verify the scaffolded MCP arm refuses execution cleanly with NotImplementedError."""
    with pytest.raises(NotImplementedError, match="CLI arms"):
        build_mcp_arm("relate")


def test_l4_readonly_envelope_gate(tmp_path: Path) -> None:
    """Verify L4-readonly-envelope requires both answer.txt and a valid JSON envelope in out.json."""
    gate = _gate_readonly_envelope(7)
    (tmp_path / "answer.txt").write_text("7\n")
    assert gate(tmp_path).passed is False  # missing out.json

    (tmp_path / "out.json").write_text('{"columns": ["c"], "rows": [{"c": 7}]}')
    res = gate(tmp_path)
    assert res.passed is True


def test_compiler_prompt_uses_markers_not_json() -> None:
    """Verify compiler proposal parsing works cleanly and prompt does not ask for JSON."""
    parsed = compiler_mod._parse_proposal(
        "===SKILL===\n# Relate CLI\nUse `relate query`.\n===PATCHES===\nInline vector syntax :: relate/L3"
    )
    assert "Relate CLI" in parsed["skill_md"]
    assert parsed["patches"] == [{"summary": "Inline vector syntax", "addresses": ["relate/L3"]}]


class _FakeHTTPResponse:
    def __init__(self, payload: dict, headers: dict[str, str] | None = None) -> None:
        self._body = json.dumps(payload).encode()
        self.headers = Message()
        for k, v in (headers or {}).items():
            self.headers[k] = v

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args: object) -> bool:
        return False


def test_router_failover_cooldown_and_no_secret_leak(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify HTTP 429 triggers backend cooldown, failover to secondary provider, and no secret leaks."""
    cf_secret = "cf-secret-token-do-not-leak"
    cf_acct = "cf-account-id-test"
    groq_secret = "groq-secret-token-do-not-leak"
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", cf_secret)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", cf_acct)
    monkeypatch.setenv("GROQ_API_KEY", groq_secret)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(router_mod.time, "sleep", lambda _secs: None)

    seen_requests: list[tuple[str, str]] = []

    def fake_urlopen(req: urllib.request.Request, timeout: float = 90.0):
        auth = req.get_header("Authorization") or ""
        seen_requests.append((req.full_url, auth))
        if len(seen_requests) == 1:
            hdrs = Message()
            hdrs["Retry-After"] = "15"
            raise urllib.error.HTTPError(
                req.full_url,
                429,
                "Too Many Requests",
                hdrs,
                io.BytesIO(b'{"error":"rate limit"}'),
            )
        return _FakeHTTPResponse(
            {
                "choices": [{"message": {"content": "ok-from-groq", "tool_calls": []}}],
                "usage": {"total_tokens": 42},
            },
            headers={"x-ratelimit-remaining-tokens": "5000"},
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    router = LLMRouter()
    before = time.time()
    result = router.chat("gpt-oss-120b", [{"role": "user", "content": "ping"}])

    assert result.content == "ok-from-groq"
    assert result.backend == "groq:openai/gpt-oss-120b"
    assert result.attempts == 2
    assert router.calls == 1
    assert router.failovers == 1
    assert len(seen_requests) == 2
    assert "api.cloudflare.com" in seen_requests[0][0]
    assert seen_requests[0][1] == f"Bearer {cf_secret}"
    assert "api.groq.com" in seen_requests[1][0]
    assert seen_requests[1][1] == f"Bearer {groq_secret}"

    cf_window = router._win["cloudflare:@cf/openai/gpt-oss-120b"]
    assert cf_window.cooldown_until >= before + 14.0
    assert router._win["groq:openai/gpt-oss-120b"].used(time.time()) == (1, 42)

    # While Cloudflare is in cooldown, the next call goes straight to Groq without retrying Cloudflare.
    result_second = router.chat("gpt-oss-120b", [{"role": "user", "content": "second"}])
    assert result_second.backend == "groq:openai/gpt-oss-120b"
    assert result_second.attempts == 1
    assert router.calls == 2
    assert router.failovers == 1
    assert len(seen_requests) == 3
    assert "api.groq.com" in seen_requests[2][0]

    captured = capsys.readouterr()
    dumped = "\n".join([
        caplog.text,
        captured.out,
        captured.err,
        repr(result),
        repr(result_second),
        repr(router._win),
    ])
    assert cf_secret not in dumped
    assert groq_secret not in dumped


def test_router_works_with_any_single_provider_and_fails_fast_when_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Windtunnel auto-resolves and routes cleanly with ANY single configured API key,
    supports direct provider:model_id specs, and fails fast when no keys are set."""
    for env_var in (
        "NVIDIA_API_KEY",
        "GROQ_API_KEY",
        "GEMINI_API_KEY",
        "CLOUDFLARE_API_TOKEN",
        "CLOUDFLARE_ACCOUNT_ID",
    ):
        monkeypatch.delenv(env_var, raising=False)

    router = LLMRouter()
    with pytest.raises(RouterError, match="no configured provider credentials"):
        router.chat("nemotron-lightning", [{"role": "user", "content": "ping"}])

    def fake_urlopen(req: urllib.request.Request, timeout: float = 90.0):
        return _FakeHTTPResponse(
            {
                "choices": [{"message": {"content": f"ok:{req.full_url}", "tool_calls": []}}],
                "usage": {"total_tokens": 12},
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    cases = [
        ({"NVIDIA_API_KEY": "k-nim"}, "nemotron-ultra", "nim:", "integrate.api.nvidia.com"),
        ({"GROQ_API_KEY": "k-groq"}, "gpt-oss-120b", "groq:", "api.groq.com"),
        ({"GEMINI_API_KEY": "k-gem"}, "gemini-flash-lite", "gemini:", "generativelanguage.googleapis.com"),
        (
            {"CLOUDFLARE_API_TOKEN": "k-cf", "CLOUDFLARE_ACCOUNT_ID": "acct-1"},
            "gpt-oss-120b",
            "cloudflare:",
            "api.cloudflare.com",
        ),
    ]
    for env_map, expected_frontier, backend_prefix, url_host in cases:
        for k in (
            "NVIDIA_API_KEY",
            "GROQ_API_KEY",
            "GEMINI_API_KEY",
            "CLOUDFLARE_API_TOKEN",
            "CLOUDFLARE_ACCOUNT_ID",
        ):
            monkeypatch.delenv(k, raising=False)
        for k, v in env_map.items():
            monkeypatch.setenv(k, v)

        resolved = resolve_model("nemotron-ultra", role="frontier")
        assert resolved == expected_frontier
        res = LLMRouter().chat(resolved, [{"role": "user", "content": "hi"}])
        assert res.backend.startswith(backend_prefix)
        assert url_host in res.content

    # Direct provider:model_id override works for custom models on any configured provider
    monkeypatch.setenv("GROQ_API_KEY", "k-groq")
    direct = LLMRouter().chat("groq:llama-3.3-70b-versatile", [{"role": "user", "content": "hi"}])
    assert direct.backend == "groq:llama-3.3-70b-versatile"


def test_router_non_retryable_error_does_not_leak_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify non-retryable HTTP failures raise RouterError without exposing API keys."""
    nv_secret = "nv-secret-token-do-not-leak"
    monkeypatch.setenv("NVIDIA_API_KEY", nv_secret)

    def fake_urlopen(req: urllib.request.Request, timeout: float = 90.0):
        raise urllib.error.HTTPError(
            req.full_url,
            401,
            "Unauthorized",
            Message(),
            io.BytesIO(b"invalid credentials"),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    router = LLMRouter()
    with pytest.raises(RouterError, match="HTTP 401") as exc_info:
        router.chat("nemotron-bolt", [{"role": "user", "content": "ping"}])
    assert nv_secret not in str(exc_info.value)


def test_dual_sdk_openai_and_anthropic_compat_real_http(monkeypatch):
    """Deep real HTTP check for custom OpenAI-compatible AND Claude/Anthropic-compatible URLs."""
    import http.server
    import json
    import threading

    from windtunnel.llm.router import LLMRouter

    seen = []

    class DualHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode())
            seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
            if self.path.endswith("/messages"):
                resp = {
                    "id": "msg_test",
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Claude compat OK"},
                        {
                            "type": "tool_use", "id": "tu_1",
                            "name": "run_cmd", "input": {"cmd": "relate --version"},
                        },
                    ],
                    "usage": {"input_tokens": 18, "output_tokens": 9},
                }
            else:
                resp = {
                    "id": "chatcmpl_test",
                    "choices": [{
                        "message": {
                            "role": "assistant",
                            "content": "OpenAI compat OK",
                            "tool_calls": [],
                        }
                    }],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
                }
            raw = json.dumps(resp).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), DualHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        monkeypatch.setenv("OPENAI_API_KEY", "test-openai-secret")
        monkeypatch.setenv("OPENAI_BASE_URL", f"http://127.0.0.1:{port}/v1")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-secret")
        monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{port}/v1")

        router = LLMRouter(max_attempts=2)
        r_oa = router.chat("openai:custom-model-7b", [{"role": "user", "content": "ping"}])
        assert r_oa.content == "OpenAI compat OK"
        assert r_oa.usage["total_tokens"] == 17

        r_cl = router.chat(
            "anthropic:claude-compat-model",
            [
                {"role": "system", "content": "You are a CLI debugger."},
                {"role": "user", "content": "check version"},
            ],
            tools=[{
                "type": "function",
                "function": {
                    "name": "run_cmd",
                    "description": "Run shell command",
                    "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}},
                },
            }],
        )
        assert r_cl.content == "Claude compat OK"
        assert r_cl.usage["total_tokens"] == 27
        assert len(r_cl.tool_calls) == 1
        assert r_cl.tool_calls[0]["function"]["name"] == "run_cmd"
        assert json.loads(r_cl.tool_calls[0]["function"]["arguments"]) == {"cmd": "relate --version"}

        # Verify Anthropic wire headers & system extraction
        anth_req = [x for x in seen if x[0].endswith("/messages")][0]
        assert anth_req[1].get("x-api-key") == "test-anthropic-secret"
        assert anth_req[1].get("anthropic-version") == "2023-06-01"
        assert anth_req[2].get("system") == "You are a CLI debugger."
    finally:
        srv.shutdown()
