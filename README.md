<p align="center">
  <img src="web/og-card.png" alt="WINDTUNNEL — git blame for AI agents powered by Relate by Neo4j" width="100%" />
</p>

<p align="center">
  <strong>Zero-Key Browser WASM · 1,722 Nodes · 5,257 Edges · Sub-5 ms Causal Blame · Dual-SDK BYOK</strong>
</p>

# Windtunnel

**`git blame` for AI-agent failures: measure, trace, and repair how coding agents use a developer tool, on a [Relate](https://relatedb.ai) graph.**

> **How we use Relate:** We fused **Tool Surface** (`Command`, `Flag`, `DocChunk`, `Commit`...) and **Flight Record** (`Trial`, `Step`, `GhostFlag`, `Patch`, `Generation`) into a single embedded Relate schema so one multi-hop Cypher traversal joins a runtime crash directly to the exact maintainer commit — running identically in Python/CLI and offline in browser WASM (`1,722` nodes, sub-5ms queries, zero keys).

Companies spent twenty years instrumenting UX for humans. Today the primary users of CLIs, SDKs, MCP servers, and `SKILL.md` files are AI coding agents, and they fail silently on ambiguous flags, bloated schemas, and textbook-style skills. Windtunnel is a flight recorder and evolutionary compiler for **Agent Experience (AX)**: it runs real coding agents against a tool, records every command in a Relate graph (`1,722` nodes, `5,257` relationships), traces each failure to the exact flag, doc chunk, or upstream commit that caused it, rewrites the tool's `SKILL.md`, and proves the fix on held-out tasks.

The showcase corpus is **Relate 1.4.0** itself. Every metric below comes from pointing Windtunnel at the database powering it.

---



## Verify It's 100% Real (Zero Hardcoding — Live Proof)

<p align="center">
  <img src="web/assets/live-proof-demo.gif" alt="Windtunnel Live Relate WASM Proof — 100% real openCypher queries in browser WASM" width="100%" />
</p>

Every headline number, causal blame chain, and node card in Windtunnel is **computed live from `data/windtunnel.rl`** (via `relate-db==1.4.0` in Python and `@relate/relate-wasm` in the browser)—**never** mocked or hardcoded.

### 60-Second Judge Verification Protocol

1. **Run the anti-hardcoding live mutation & topology test suite (23/23 tests, ~1.3s):**
   ```bash
   pytest -v tests/test_live_proof.py tests/test_windtunnel.py && windtunnel check && ruff check .
   ```
   `tests/test_live_proof.py` copies `data/windtunnel.rl` to a temp file, executes a live `CREATE` mutation inserting a brand-new `GhostFlag`, confirms node count increments live (`1,722 -> 1,724`), and queries it back in `<5 ms`.

2. **Run an arbitrary openCypher query in browser Relate WASM (cannot be pre-baked):**
   Open `http://localhost:8000` (or the live GitHub Pages site), click **Cypher Studio**, paste any custom query, and press `Ctrl/Cmd + Enter`:
   ```cypher
   MATCH (g:GhostFlag)
   RETURN g.text AS ghost_flag, g.subcommand AS cmd, g.fix AS compiled_fix
   ORDER BY g.text
   ```
   Result: **3 live rows (`--env`, `--info`, `--output`) in `~1.2 ms` directly from browser WASM.**

3. **Click any headline metric (`100% (10/10)`, `-68% tokens`, `+33.3 pts`):**
   Every badge opens the **Live Relate WASM Verification Drawer**, displaying the exact openCypher query (`MATCH (t:Trial {generation:99}) ... round(avg(t.tokens_total), 0)`) and live rows (`16315` vs `51437` avg tokens) computed on the spot.

### Rigorous Proof Test Matrix

| Verification Layer | Command / Check | Verified Result |
|---|---|---|
| **Live `.rl` Graph Topology** | `test_live_relate_graph_exact_topology` | `1,722` nodes · `18` labels · `5,257` edges · `<5 ms` |
| **Anti-Hardcoding Live Mutation** | `test_live_mutation_proves_zero_hardcoding` | Live `CREATE` increments `1,722 -> 1,724` and queries back immediately |
| **Held-Out Gen 99 Recomputation** | `test_live_held_out_gen99_recomputed_from_graph` | `10/10` (`100%`, `16,315` tok) vs `6/9` (`66.7%`, `51,437` tok, `-68.3%`) |
| **6-Hop Causal Blame Proof** | `test_live_6hop_causal_blame_commit_4c65ea69` | `--info` -> `Command: info` -> `options.rs` -> `Commit 4c65ea6958be` |
| **Browser Relate WASM E2E** | Headless Chromium on simulated `/windtunnel/` Pages subpath | `5/5` live WASM proofs passed · `0` page errors · `0` 404s |
| **Structural & Code Hygiene** | `pytest -v` · `windtunnel check` · `ruff check .` | **23/23 passed** · `0` orphans/stale ghosts · `0` lint errors |

---

## Why Only Relate Can Do This

Most agent observability stacks bolt together Postgres (logs), Pinecone (vectors), a separate Neo4j cluster (graph), and a custom Python backend. **Windtunnel collapses the entire stack into one embedded `.rl` file (`data/windtunnel.rl`)**:

| Capability | Traditional Stack | Windtunnel on Relate |
|---|---|---|
| **Deployment** | Docker + Postgres + Vector DB + API server | **Single `.rl` file** (`relate-db==1.4.0`), zero server |
| **Causal Blame** | SQL joins across disconnected log tables | **One 6-hop Cypher traversal** (`Trial -> Step -> GhostFlag -> Flag -> Source -> Commit`) |
| **Hallucinated Flag Resolution** | Separate vector DB sync pipeline | **In-graph HNSW (`bge-small-en-v1.5`)** in the exact same store |
| **Judge Verification** | Read static screenshots or trust benchmark JSON | **Identical `@relate/relate-wasm` engine in browser** (`<5 ms` live re-queries, zero keys) |

---

## Try It in 3 Commands (Zero API Keys)

Windtunnel ships with the full `1,722`-node Relate store (`data/windtunnel.rl`) and browser WebAssembly bundle (`web/`), so judges can verify every metric offline with zero API keys:

```bash
git clone https://github.com/ka111555/windtunnel.git && cd windtunnel
python3 -m http.server 8000 -d web
# Open http://localhost:8000 — Relate WASM hydrates 1,722 nodes in ~2s
```

To verify the embedded Python store, tests, and graph integrity locally:

```bash
pip install -e ".[dev]"
windtunnel check && pytest -q
```

> **GitHub Pages Ready:** Pushing to `main` automatically deploys `web/` via `.github/workflows/pages.yml` so anyone can explore the live Relate WASM Mission Control in one click.

---

## The headline

On held-out tasks the compiler never saw (`generation = 99`), a **30B small model with Windtunnel's evolved skill beats a Frontier model reading raw docs on both correctness and token cost:**

| setup | pass rate | 95% Wilson CI | tokens / task | steps |
|---|---|---|---|---|
| **small (30B) + evolved skill** | **100% (10/10)** | [0.722, 1.0] | **16.3k** (`16,315`) | 4.5 |
| frontier model + raw docs | 80% (8/10) | [0.49, 0.943] | 18.9k (`18,880`) | 4.3 |
| small (30B) + shipped skill | 66.7% (6/9) | [0.354, 0.879] | 51.4k (`51,437`) | 7.6 |
| small (30B) + raw docs | 70% (7/10) | [0.397, 0.892] | 32.9k (`32,913`) | 7.2 |

> *Sample-size note (`6/9` on `small + shipped skill`):* All 5 held-out tasks were targeted at 2 seeds each (`n = 10`); one second-seed run on `relate/L2-top-contributor` did not complete during recording, so `data/windtunnel.rl` holds 9 recorded trials for that cell (`n = 2` on the other four tasks, `n = 1` on `L2-top-contributor`). We report the exact raw denominator (`6/9`) directly from the graph without dropping or imputing any trial.

The shipped Relate skill is **worst on cost**: a `17.4 KB` (`17,417` chars, `17,493` bytes) manual re-sent every turn. The compiler shrank it to **`6.2 KB`** (`6,225` chars, `6,267` bytes), lifted training pass rate from `50%` to `87.5%` (`88%`), and cut training tokens by `63%`.

```text
gen 0  shipped skill   ██████████            50% pass   59.6k tok   17.4 KB
gen 3  evolved skill   █████████████████▌    88% pass   22.0k tok    6.2 KB   ✓ accepted
```

---

## What it does: six stages, one graph

1. **scan**: ingest a tool's surface (CLI `--help`, `agent-context`, MCP schemas, `SKILL.md`, docs, git commits) into a Relate graph, embedding flags, MCP tools, doc chunks, and skill lines with `bge-small-en-v1.5`.
2. **traps**: before running a single token, Cypher and vector rules flag `8` static agent traps on Relate: `7` same-command `confusable_flags` pairs at cosine `>= 0.84` (e.g., `--pretty ~ --json` at `0.886`, `--query-timeout-max-secs ~ --query-timeout-secs` at `0.883`, `--approve ~ --re-approve` at `0.841`) plus `1` `convention_gap` trap (`--info`, where `info` is a subcommand), alongside checks for undocumented flags, missing examples, and MCP schema bloat.
3. **fly**: a scrubbed sandbox harness drives the real CLI binary. Every command becomes a `Step`; every stumble becomes a `Failure`; every invented flag becomes a `GhostFlag` resolved via subcommand rules, recorded model intent (`data/ghost_resolutions.json`), or vector `SEARCH`.
4. **blame**: one graph traversal joins `Trial -> Step -> GhostFlag -> Command/Flag -> Help Source -> Commit`, and `scorecard` scores static trap predictions against observed failures.
5. **evolve**: a compiler model rewrites `SKILL.md` from train-split friction grounded in retrieved `DocChunk` rows, re-flies train tasks, and accepts a generation only if pass rate rises or holds steady at fewer tokens.
6. **prove**: evaluates the evolved skill on held-out tasks (`gen 99`) and links surviving `Patch` nodes to validating trials via `PROVEN_BY`.

---

## Try it in 60 seconds

### The Tunnel (browser, no install)

The dashboard loads the **real Relate engine compiled to WebAssembly** over the committed graph (`1,722` nodes, `5,257` relationships), so every query runs client-side:

```bash
cd web && python3 -m http.server 8099      # then open http://localhost:8099
```

For static hosting, `.github/workflows/pages.yml` deploys `web/` to GitHub Pages (`Settings -> Pages -> GitHub Actions`). When publishing on GitHub, add the mandatory **`relate`** repository topic tag (`Settings -> About -> Topics -> relate`) so Relate ecosystem indexes pick it up.

Dashboard workspaces included (`Overview`, `Blame graph`, `Flight replay`, `Traps & vectors`, `Cypher studio`, with Daylight and Dark themes):

- **Overview & Held-Out Matrix**: `gen 99` pass rates, plotted `95%` Wilson confidence interval whiskers, average tokens, and step counts across `raw_docs`, `shipped_skill`, and `evolved_skill`.
- **Self-Improving Skill Compiler Chart**: `gen 0` (`17.4 KB`, `50%`) through `gen 3` (`6.2 KB`, `87.5%`).
- **Interactive Relate Blame Graph**: click any `Trial`, `GhostFlag` (`--info`, `--output`, `--env`), target `Command`/`Flag`, upstream `Commit` (`4c65ea6958be` by `Michael Hunger`), or `gen 3` `Patch` (`PROVEN_BY` 20 held-out passes) to inspect live Relate WASM properties and jump straight into Cypher queries.
- **Side-by-Side CLI Flight Debugger**: replays `relate/L3-vector-cities` on `nemotron-lightning` with `All steps`, `Failures only`, and interactive `Step through` / `Auto play` timeline controls (`shipped_skill` **FAIL** at `81,372` tokens / `12` steps vs `evolved_skill` **PASS** at `36,093` tokens / `9` steps).
- **Traps Scorecard & Live Ghost Vector Search**: compares `confusable_flags` (`0/7` hits) against `convention_gap` (`--info`: **`4/7` (`57.1%`)** overall, **`1/2` (`50.0%`)** out-of-sample in `gen 78`) and embeds hypothetical flags in-browser (`Xenova/bge-small-en-v1.5`) over `VECTOR INDEX flag_vec`.
- **Cypher Studio**: executes preset and custom openCypher queries in sub-10ms browser WASM against all `1,722` nodes with live `Table view` / raw `JSON envelope` switcher, one-click `Copy JSON`, engine telemetry (`parse_ms`, `plan_ms`, `execute_ms`, `plan_cache`), and Relate structured error diagnostics with caret (`^`) pointers.

### Query the committed graph with the Relate CLI

```bash
relate --database data/windtunnel.rl --read-only --mode table \
  "MATCH (a:Flag)-[r:CONFUSABLE_WITH]->(b:Flag) RETURN a.name, b.name, round(r.sim,3) AS sim ORDER BY sim DESC"
```

Ten worked Cypher queries are in [METHOD.md](METHOD.md#ten-questions-for-the-graph).

---

## How it uses Relate

- **Use case:** Flight recorder, 6-hop causal blame engine, and self-improving `SKILL.md` compiler for AI coding agents using CLIs and MCP tools.
- **Mode:** **Single file** (`data/windtunnel.rl` via embedded `relate-db==1.4.0` in Python/CLI) + **in-browser WebAssembly** (`@relate/relate-wasm` hydrating `web/data/graph.cypher` on static GitHub Pages with zero backend).
- **Why this mode:** Collapsing execution logs, 384-dim `bge-small-en-v1.5` HNSW vectors, documentation chunks, git history, and held-out trial metrics into one portable `.rl` file eliminates Postgres + Pinecone + Neo4j server ops and lets any judge clone the repo or open one browser tab to re-run every openCypher query locally in `<5 ms` with zero API keys.
- **What the graph models:** **18 node labels (`1,722` nodes) and `5,257` relationships** fusing two domains in one schema: the **Tool Surface** (`Tool`, `Surface`, `Command`, `Flag`, `MCPTool`, `DocChunk`, `SkillLine`, `Commit`, `Trap`) and the **Flight Record** (`Generation`, `Arm`, `Task`, `Trial`, `Step`, `ExitCode`, `Failure`, `GhostFlag`, `Patch`).

## Multi-CLI Generalization, Live MCP Guardrail & Zero-Code Onboarding

Beyond the `relate` 1.4.0 showcase corpus (`data/windtunnel.rl`), Windtunnel ships four production capabilities verified in `tests/test_live_proof.py` (**23/23 passing**):

1. **3 Real CLIs in One Embedded Relate Store (`data/multi_cli.rl` — `1,827` nodes):** `relate` (`14` cmds / `134` flags) + `git` (`9` cmds / `15` flags) + `ruff` (`7` cmds / `64` flags) coexist in one `.rl` file for cross-tool openCypher queries:
   ```cypher
   MATCH (t:Tool)-[:HAS_COMMAND]->(c:Command)
   OPTIONAL MATCH (c)-[:HAS_FLAG]->(f:Flag)
   RETURN t.name AS tool, count(DISTINCT c) AS commands, count(DISTINCT f) AS flags
   ORDER BY tool
   ```
2. **Zero-Code Auto-Onboarding (`windtunnel onboard --cmd <any-cli>`):** Introspects any installed CLI (`git`, `ruff`, `gh`, `docker`, etc.) without writing a `ToolSpec`, ingests its surface + cross-CLI convention traps into Relate, and compiles a starter `SKILL.md`.
3. **Live MCP Pre-Flight Guardrail (`windtunnel mcp`):** Runs a stdio JSON-RPC 2.0 MCP server (`check_command`, `query_traps`, `blame_flag`) so coding agents pre-flight check shell commands against Relate in `<3 ms` before crashing on hallucinated flags.
4. **PR Agent-Trap Guard Action + Browser One-Click Export:** `.github/workflows/windtunnel-pr-guard.yml` comments on PRs whenever CLI/doc changes introduce new traps, and the live browser `--help` / `SKILL.md` scanner exports both a compiled `SKILL.md` and live-ingested Relate `.cypher` statements in one click.

---

## Where the data lives

- **Committed embedded Relate store:** [`data/windtunnel.rl`](data/windtunnel.rl) (`18 MB`, `1,722` nodes, `5,257` relationships — inspectable directly with `relate --database data/windtunnel.rl --read-only`, `windtunnel check`, or `pytest -v`).
- **Browser WebAssembly graph export:** [`web/data/graph.cypher`](web/data/graph.cypher) (auto-hydrated client-side by `web/vendor/relate-wasm/relate_bg.wasm` on [ka111555.github.io/windtunnel](https://ka111555.github.io/windtunnel/) or `python3 -m http.server 8000 -d web`).
- **Recorded transcripts & evolved skills:** [`web/data/flights/`](web/data/flights/), [`web/data/report.json`](web/data/report.json), and [`data/skills/`](data/skills/).

### Graph Architecture Details

The graph is the analytical mechanism, not a passive log store. Nodes split into the **tool surface** (`Tool, Surface, Command, Flag, ExitCode, MCPTool, SkillLine, DocChunk, Commit`) and the **flight record** (`Task, Arm, Trial, Step, Failure, GhostFlag, Trap, Patch, Generation`). Blame edges connect both halves so one query explains a failure end to end:

```cypher
MATCH (t:Trial {passed:false})-[:HAS_STEP]->(:Step)-[:INVOKED]->(g:GhostFlag)
      -[:MISTAKEN_FOR]->(x)
RETURN g.text AS agent_typed, coalesce(x.name, '') AS meant, count(DISTINCT t) AS trials
ORDER BY trials DESC
```

Relate fits because it is embedded (zero server setup), supports Cypher 25 with a first-class vector `SEARCH` clause for ghost-flag matching and doc grounding, and ships a WebAssembly engine running the same schema in the browser. The graph is committed in two forms: [`data/windtunnel.rl`](data/windtunnel.rl) for CLI/Python access and [`web/data/graph.cypher`](web/data/graph.cypher) for browser WASM hydration. Full schema DDL lives in [`windtunnel/graph/schema.py`](windtunnel/graph/schema.py) and [METHOD.md](METHOD.md).

---

## When NOT to Use Relate (Architectural Boundaries)

- **Single-writer lock per `.rl` file:** Relate allows one writer per database file at a time. Windtunnel runs agent sandboxes concurrently in worker threads (`windtunnel/harness/fly.py`) and serializes all graph writes onto the main thread, opening concurrent readers with `--read-only`. Multi-process concurrent ingestion should not write directly to a shared `.rl` store.
- **In-RAM index bounds (keep large blobs outside `.rl`):** Relate holds graph indexes and vectors in memory. Windtunnel stores full timed flight transcripts on disk (`web/data/flights/*.json`), caps browser-seed strings at `400` chars (`TEXT_CAP = 400`), and exports only `Flag` embeddings into `web/data/graph.cypher` while keeping compact step, flag, failure, and blame metadata in `.rl`.
- **Sandboxed CLI execution vs pure Cypher:** Cypher queries cannot execute subprocesses, enforce wall-clock command timeouts, or verify artifacts on disk. Tool dispatch, environment scrubbing, and deterministic gates stay in Python (`windtunnel/harness/` and `windtunnel/tasks/registry.py`), while Relate stores and queries the resulting graph structure.

---

## Reproduce it (BYOK & Zero-Key Paths)

**Zero API key needed to evaluate:** The browser WASM dashboard (`web/`), in-browser ghost vector search (`Xenova/bge-small-en-v1.5`), committed [`data/windtunnel.rl`](data/windtunnel.rl) graph, `windtunnel check`, `windtunnel blame`, and `pytest` all run locally with zero LLM keys.

To re-run live agent trials, skill evolution, or held-out proofs, Windtunnel uses **Bring Your Own Key (BYOK)** read strictly from environment variables (see [`.env.example`](.env.example); zero keys are stored or logged):

| Provider | Exact Env Variable(s) | Configured Model IDs (`windtunnel/llm/models.py`) | Role |
| :--- | :--- | :--- | :--- |
| **NVIDIA NIM** | `NVIDIA_API_KEY` | `nvidia/nemotron-3.5-lightning-30b-a3b`, `nvidia/nemotron-3-ultra-550b-a55b`, `nvidia/nemotron-3.5-bolt-e4b` | Headline small, frontier, compiler, and stumbler |
| **Cloudflare Workers AI** | `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` | `@cf/openai/gpt-oss-120b`, `@cf/openai/gpt-oss-20b`, `@cf/qwen/qwen3.8-27b` | Cross-model failover pool |
| **Groq** | `GROQ_API_KEY` | `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b` | Cross-model failover pool |
| **Google Gemini** | `GEMINI_API_KEY` | `gemini-3.5-flash-lite` | Extra model family |

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e .
./scripts/fetch_wasm.sh          # vendor the Relate WASM engine for the dashboard

# Optional BYOK env vars for live agent flights (copy .env.example or export directly)
export NVIDIA_API_KEY=...
export RELATE_BIN=$(command -v relate)
windtunnel pipeline --tool relate        # scan -> evolve -> prove -> stumble -> blame -> export
```

Any single configured provider works out of the box: `windtunnel providers` inspects active keys and auto-resolved roles, `windtunnel schema` prints the Relate DDL, and any CLI command accepts either a registry alias or a direct `<provider>:<model_id>` override (e.g., `groq:openai/gpt-oss-120b`, `gemini:gemini-3.5-flash-lite`, `cf:@cf/qwen/qwen3.8-27b`). Every LLM request routes through [`windtunnel/llm/router.py`](windtunnel/llm/router.py) with sliding-window pacing, fast-fail when unconfigured, and 429/timeout failover. Across the committed dataset, the harness recorded **`663` agent steps (~`670` total model calls including ghost intent resolution and compiler calls) across `115` trials** (`46` train/gen 3 + `21` flight/gen 55 + `43` stumble/gen 77 + `228` OOS/gen 78 + `325` held-out/gen 99) with zero task failures from rate limits.

### Scan your own tool (no API key needed)

```bash
windtunnel scan --tool duckdb            # after adding a ToolSpec in windtunnel/ingest/corpus.py
relate --database data/windtunnel.rl --read-only "MATCH (t:Trap) RETURN t.kind, t.detail"
```

---

## Repo layout

```text
windtunnel/
  llm/        multi-provider router + model registry (BYOK failover)
  graph/      Relate schema, Store wrapper, integrity check/repair, browser exporter
  ingest/     CLI/MCP/skill/docs/git -> graph, with bge-small embeddings
  analyze/    static traps, step/flight analyzer, intent resolver, blame scorecard
  harness/    sandbox, tool-calling agent loop, arms, live flight recorder, fly orchestrator
  evolve/     self-improving skill compiler + held-out proof runner
  tasks/      frozen train/held-out task suite and deterministic gates
  cli.py      `windtunnel` CLI; pipeline.py runs scan -> export end to end
corpus/relate/  frozen surface inputs (CLI help, MCP, SKILL.md, docs, git cache, GNU conventions)
data/           committed .rl store, ghost_resolutions.json, and gen1-gen3/evolved skills
web/            Relate-WASM dashboard (The Tunnel) + flights/ replay JSON + report.json
tests/          unit and graph contract tests (see .github/workflows/ci.yml & pages.yml)
```

---

## Honesty

Every figure in this repository comes from recorded transcripts and the committed graph and can be recomputed with Cypher. Training (`4` tasks) and held-out (`5` tasks) splits never overlap. Negative results, including why same-command `confusable_flags` scored `0/7` while `convention_gap` (`--info`) achieved `57.1%` overall recall (`50.0%` out-of-sample in `gen 78`), are documented in [FAILURES.md](FAILURES.md). Method, task definitions, and thresholds are in [METHOD.md](METHOD.md).

---

## AI-Assisted Development & Verification Disclosure

- **AI-assisted authorship:** Codebase development was assisted by **Kiro Agent**, followed by an independent final audit of the dashboard UI, test suite, and documentation numbers against [`data/windtunnel.rl`](data/windtunnel.rl) and [`web/data/report.json`](web/data/report.json).
- **BYOK secrets discipline:** Provider credentials are supplied exclusively at runtime via environment variables (`NVIDIA_API_KEY`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `GROQ_API_KEY`, `GEMINI_API_KEY`). Zero keys are committed to git or written to logs or transcripts (`windtunnel/llm/providers.py`).
- **Verification commands:**
  - `pytest -v` (unit and graph schema/export checks)
  - `ruff check .` (lint verification)
  - `windtunnel check` (verifies `0` orphan steps/failures, `0` missing `tool` properties, `0` stale `GhostFlag` nodes)
  - `python scripts/check_dashboard.py` (boots Relate WASM and validates rendered panels in headless Chromium)

MIT licensed. Built for the Relate by Neo4j Hackathon 2026.

---

## Product Capabilities, Third-Party Tools & AI Disclosure

- **Relate by Neo4j Capabilities Used:** Embedded Python library (`relate-db==1.4.0`), persistent `.rl` graph store (`data/windtunnel.rl`), openCypher multi-hop traversals (`Trial -> Step -> GhostFlag -> Flag/Command -> DocChunk -> Commit`), in-graph HNSW vector similarity search (`bge-small-en-v1.5`), and client-side WebAssembly (`@relate/relate-wasm`) for live sub-5 ms browser verification.
- **Third-Party Tools & Libraries:** Python 3.11+, `fastembed==0.9.1`, `numpy`, Playwright & Chromium (UI verification), `pytest`, `ruff`, plus optional Dual-SDK / LiteLLM support (`litellm`, `openai`, `anthropic`) and a zero-backend browser Dual-SDK BYOK adapter supporting OpenAI-compatible (`/chat/completions`), Claude/Anthropic-compatible (`/messages`), NVIDIA NIM, Groq, Gemini, Cloudflare Workers AI, and keyless local Ollama/vLLM endpoints.
- **AI Tools & Credits:** Built by **one human mind** · with **Gemini** & **Kiro**. Benchmark flight trials were executed across NVIDIA NIM (`nemotron-3.5-bolt-e4b`, `nemotron-3.5-lightning-30b-a3b`, `nemotron-3-ultra`), Groq, Cloudflare Workers AI, and Gemini; all metrics in `web/data/report.json` and `data/windtunnel.rl` are deterministically re-queryable via Relate WASM without any API key.
