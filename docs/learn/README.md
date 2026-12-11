# Windtunnel Engineering Mastery Hub (`docs/learn/`)

> **Bottom Line Up Front:** Windtunnel is **`git blame` for AI coding agents**, built on an embedded **[Relate](https://relatedb.ai) (`1,722` nodes, `5,257` relationships)** graph and pointed at **Relate 1.4.0** itself. Across `115` sandboxed agent trials (`663` CLI steps, `3.53M` total tokens), Windtunnel compresses Relate's bloated **`17.4 KB`** shipped `SKILL.md` into a **`6.2 KB`** evidence-grounded skill that lifts a **`30B`** small model from **`66.7% (6/9)` @ `51.4k` tokens** to **`100% (10/10)` @ `16.3k` tokens** on held-out tasks (`gen 99`), beating a **`Frontier model`** frontier model reading raw docs (**`80% (8/10)` @ `18.9k` tokens**).

---

## Quick Study Path (Pick by Time Available)

| Time Budget | Files to Read | What You Will Master |
| :--- | :--- | :--- |
| **10 min (Crash Recovery)** | This page + [04_JUDGE_QA_AND_LIVE_DEFENSE.md](04_JUDGE_QA_AND_LIVE_DEFENSE.md) | The 20-second pitch, top headline numbers, live WASM distinction, and the top 20 hard judge questions |
| **25 min (Systems & Graph Depth)** | Add [01_ARCHITECTURE_AND_PIPELINE.md](01_ARCHITECTURE_AND_PIPELINE.md) + [02_RELATE_GRAPH_AND_ALGORITHMS.md](02_RELATE_GRAPH_AND_ALGORITHMS.md) | 6-stage pipeline, Relate schema (`18` labels / `27` defined rel types, `25` active on disk), `0.84` cosine threshold math, `L3-vector-cities` mechanism, BYOK router |
| **40 min (Total Mastery)** | Also read [03_BENCHMARKS_STATS_AND_MECHANISMS.md](03_BENCHMARKS_STATS_AND_MECHANISMS.md) | Every cohort (`gen 3/55/77/78/99`), the `40.4x` input-token asymmetry, Wilson CIs, `gen 1/2` failures, and honest limits |

---

## The 20-Second Architecture Summary

```text
[1. scan]   Frozen corpus (CLI help, MCP, SKILL.md, Docs, GitHub API)
               --> 18-label Relate graph + 384-d BAAI/bge-small-en-v1.5 vectors
[2. traps]  Pre-flight Cypher + vector checks BEFORE 1 token is spent
               --> 7 confusable_flags (cos >= 0.84) + 1 convention_gap (--info)
[3. fly]    Parallel scrubbed bash sandboxes + main-thread serialized DB writes
               --> 115 Trials -> 663 Steps -> 73 Failures -> 3 GhostFlags
[4. blame]  4-stage ghost resolution (subcommand -> cache -> frontier LLM -> SEARCH)
               --> Joins Failure -> GhostFlag -> Command -> upstream Commit (4c65ea6958be)
[5. evolve] Train-only compiler loop grounded in vector-retrieved DocChunk rows
               --> Rejects regressions (gen 1, gen 2), accepts gen 3 (17.4 KB -> 6.2 KB)
[6. prove]  Held-out matrix (gen 99, 59 trials) + PROVEN_BY edges + browser WASM export
```

---

## Core Metrics to Keep on Your Fingertips

| Dimension | Verified Metric | Exact Code / Data Provenance |
| :--- | :--- | :--- |
| **Graph Scale** | **`1,722` nodes / `5,257` edges** (`18` node labels) | [`data/windtunnel.rl`](../../data/windtunnel.rl) via `store.counts()` |
| **Headline Win (Held-out `gen 99`)** | **`30B + evolved`: `100%` (`10/10`), `16.3k` tok** vs **`Frontier model + raw`: `80%` (`8/10`), `18.9k` tok** | [`web/data/report.json`](../../web/data/report.json) `report_card` |
| **Shipped Skill Failure Mode** | **`30B + shipped`: `66.7%` (`6/9`), `51.4k` tok** (`17,417` chars re-sent every turn) | [`corpus/relate/skill/SKILL.md`](../../corpus/relate/skill/SKILL.md) |
| **Compiler Gain (Train `gen 0 -> 3`)** | **`50% -> 87.5%` pass**, **`59.6k -> 22.0k` tok (`-63%`)**, **`17.4 KB -> 6.2 KB`** | [`windtunnel/evolve/compiler.py`](../../windtunnel/evolve/compiler.py) |
| **Why Small Prompt Dominates Cost** | **`3,442,691` input tokens vs `85,290` output tokens (`40.4x`, `97.6%` input)** | Live Cypher aggregation over `115` `Trial` nodes |
| **Root Cause on `L3-vector-cities`** | Both `30B` and `Frontier model` got **`0/4` (`0%`)** on `raw_docs` + `shipped_skill` vs **`4/4` (`100%`)** on `evolved_skill` | [`web/data/flights/`](../../web/data/flights/index.json) |
| **Trap Prediction Scorecard** | `confusable_flags`: **`0/7` (`0%`)** vs `convention_gap` (`--info`): **`4/7` (`57.1%`)** overall, **`1/2` (`50.0%`)** in `gen 78` | [`windtunnel/analyze/blame.py`](../../windtunnel/analyze/blame.py) |
| **Origin Blame Chain** | `--info` (`4` trials), `--output` (`2`), `--env` (`1`) -> `options.rs` -> commit **`4c65ea6958be`** (`Michael Hunger`) | `blame_chains` in [`web/data/report.json`](../../web/data/report.json) |
| **Browser Engine** | Real `@relate/relate-wasm` (`7.17 MB`) + client `Xenova/bge-small-en-v1.5` over `web/data/graph.cypher` | [`web/app.js`](../../web/app.js), [`web/index.html`](../../web/index.html) |

---

## Guide Index

1. [**Commercial Value, Possibilities & Executive Voices (`docs/COMMERCIAL_MOAT_AND_VOICES.md`)**](../COMMERCIAL_MOAT_AND_VOICES.md): Buyer-first marketing case, concrete expansion paths on `--tool`, and 9 subtle executive tracks (CEO, CMO, CTO, Co-Founder, CFO, CPO, CISO, VC, Enterprise Buyer).
2. [**Technical Moat & Architecture Edge (`docs/MOAT.md`)**](../MOAT.md): Why Windtunnel's two-half Relate provenance graph, pre-flight traps, scoped `flag_vec` filtering, and pure `reanalyze()` loop create a genuine engineering moat.
3. [**01. System Architecture & 6-Stage Pipeline**](01_ARCHITECTURE_AND_PIPELINE.md): Sandbox scrubbing, single-writer concurrency model, `bge-small` caching, `LLMRouter` sliding-window failover, and Relate storage boundaries.
4. [**02. Relate Graph Schema & Core Algorithms**](02_RELATE_GRAPH_AND_ALGORITHMS.md): Full two-half ontology, filtered HNSW vector index design, why `0.84` cosine was chosen, 4-stage ghost resolution, compiler hill-climbing, and `PROVEN_BY` provenance.
5. [**03. Benchmarks, Cohorts & Why `gen 1`/`gen 2` Failed**](03_BENCHMARKS_STATS_AND_MECHANISMS.md): Exact breakdown of all `5` cohorts (`gen 3, 55, 77, 78, 99`), task-level failure forensics, Wilson `95%` intervals, and every honest negative result.
6. [**04. Judge Q&A & Live Technical Defense**](04_JUDGE_QA_AND_LIVE_DEFENSE.md): 20 tough technical questions aligned to all 8 Neo4j judges, AI-assisted engineering framing, and WASM vs JSON clarity.
