# 01. System Architecture & 6-Stage Pipeline

> **Core Thesis:** Windtunnel isolates **what documentation/skill context an agent receives** as the sole independent variable, executes real CLI commands inside scrubbed throwaway OS sandboxes, serializes graph writes into a single embedded `.rl` store on the main thread, and uses the graph itself to drive compilation, blame attribution, and browser WASM replay.

---

## 1. End-to-End Pipeline (`windtunnel/pipeline.py` & `cli.py`)

Calling `windtunnel pipeline --tool relate` executes six deterministic/logged stages from [`windtunnel/pipeline.py`](../../windtunnel/pipeline.py):

| Stage | CLI / Module Entry | Inputs | Graph & File Outputs | Needs API Key? |
| :--- | :--- | :--- | :--- | :---: |
| **1. `scan`** | `ingest/build.py` + `analyze/traps.py` | Frozen `corpus/relate/{cli,mcp,skill,docs,git}` + `corpus/_conventions/` | Surface nodes (`Flag`, `Command`, `DocChunk`, `SkillLine`, `Commit`, `MCPTool`) + `8` `Trap` nodes + `CONFUSABLE_WITH` edges | **No** (GitHub commits & BGE vectors cached locally) |
| **2. `evolve`** | `evolve/compiler.py` (`COMPILER="nemotron-ultra"`) | Train split (`4` tasks), `raw`/`shipped` baselines, retrieved `DocChunk` matches | Candidate skills `data/skills/relate.gen{1..3}.md` + winning `relate.evolved.md` + `Generation`, `Patch`, `PRODUCED`, `TARGETS`, `ADDS` | **Yes** (`NVIDIA_API_KEY`) |
| **3. `prove`** | `evolve/prove.py` (`PROVE_GEN = 99`) | Held-out split (`5` tasks, NEVER seen by compiler) x `3` arms x `2` models x `2` seeds | `59` `Trial` nodes (`gen 99`) + `Patch -[:PROVEN_BY]-> Trial` links | **Yes** |
| **4. stumble** | `pipeline.py` (`gen 77`) + manual `gen 78` | `nemotron-bolt` (`4B`) + `lightning` (`30B`) on `raw_docs` & `shipped_skill` | Captures real `GhostFlag` hallucinations (`--info`, `--output`, `--env`) & `error_loop` retries | **Yes** |
| **5. `blame`** | `analyze/steps.py`, `flight.py`, `intent.py`, `blame.py` | Raw `Step` commands + `data/ghost_resolutions.json` | `Step -[:INVOKED]-> GhostFlag`, `GhostFlag -[:MISTAKEN_FOR]-> Flag|Command`, `Trap -[:PREDICTED]-> Failure` scorecard | **No** if cached in `ghost_resolutions.json` |
| **6. `export`** | `graph/export.py` | Complete `data/windtunnel.rl` + `web/data/flights/*.json` | Reproducible `web/data/graph.cypher` (`81` lines, `2.28 MB`) + `web/data/report.json` (`12.8 KB`) | **No** |

Notice [`windtunnel/cli.py`](../../windtunnel/cli.py) also provides offline inspection commands (`windtunnel check`, `windtunnel repair`, `windtunnel reanalyze`, `windtunnel query "<cypher>"`, `windtunnel blame`) that operate 100% locally against [`data/windtunnel.rl`](../../data/windtunnel.rl).

---

## 2. How Each Subsystem Works Under the Hood

### A. Offline Surface Ingestion & CLI Parsing (`windtunnel/ingest/`)

Rather than trusting live doc URLs (which drift or fail in offline CI), Windtunnel freezes Relate `v1.4.0` under `corpus/relate/` via [`windtunnel/ingest/corpus.py`](../../windtunnel/ingest/corpus.py) (`ToolSpec` dataclass `RELATE`):

- **CLI Help Parser ([`cli_surface.py`](../../windtunnel/ingest/cli_surface.py)):** Regex state machine built for `clap`-style CLI output. It parses:
  - `_root.txt` (`global_flags`, subcommand index) and `_agent-context.txt` (`ExitCode` rows `0, 1, 2, 5, 6, 7`).
  - All per-command files (`14` commands including synthetic `(global)` -> **`134` `Flag` nodes**).
  - Subtlety handled in code: `_add_inline_negations()` materializes `--no-safe` when `--safe` mentions it inline, `_PAIR` handles `--safe, --no-safe` declarations, and `_ALIAS` creates `Flag -[:ALIAS_OF]-> Flag` (e.g., `--format -> --mode`) so alias pairs aren't falsely flagged as "confusable duplicates".
- **MCP Parser ([`mcp_surface.py`](../../windtunnel/ingest/mcp_surface.py)):** Parses JSON-RPC `tools/list` from `_raw_rw.txt` into `3` `MCPTool` nodes (`write_cypher` `188` tok / `750` chars, `read_cypher` `159` tok / `633` chars, `get_schema` `144` tok / `576` chars). Tokens are explicitly estimated as `ceil(len / 4)` in [`tokens.py`](../../windtunnel/ingest/tokens.py) to stay vendor-neutral.
- **Markdown Chunking & Skill Units ([`docs.py`](../../windtunnel/ingest/docs.py), [`skill.py`](../../windtunnel/ingest/skill.py)):** Splits `14` `relatedb.ai` pages + `18` `skill/references/*.md` files by Markdown headings (`321` `DocChunk` nodes). Splits `SKILL.md` into typed structural units (`heading`, `para`, `bullet`, keep-whole `code` blocks) -> `63` shipped units (`SkillLine` nodes) + evolved gen `1..3` units = `234` total `SkillLine` nodes.
- **Local ONNX Embeddings ([`embed.py`](../../windtunnel/ingest/embed.py)):** Uses **`fastembed==0.9.1`** running **`BAAI/bge-small-en-v1.5` (`384`-dim FLOAT32)**.
  - Imported lazily so commands that hit the cache do not load `onnxruntime`.
  - Every string's embedding is cached on disk by `SHA-1(text)` under `$WT_CACHE_DIR/embeddings/<2-hex>/<sha1>.json`, making repeated scans instantaneous and deterministic.
- **Upstream Git Provenance ([`gitlog.py`](../../windtunnel/ingest/gitlog.py)):** Fetches unauthenticated GitHub REST commits (pinned to `repo_ref="v1.4.0"` for `relatedb/relate` so newer upstream edits never get falsely blamed for frozen v1.4.0 text) and caches JSON payloads under `corpus/relate/git/` (`110` `Commit` nodes).

### B. Scrubbed Sandbox & Tool-Calling Harness (`windtunnel/harness/`)

- **Zero-Secret Subprocess Isolation ([`sandbox.py`](../../windtunnel/harness/sandbox.py)):**
  - Every trial creates an isolated temp directory `/tmp/wt_<10hex>_*`.
  - Environment allowlist `_ENV_ALLOW = {"LANG", "LC_ALL", "TERM", "TZ"}` strips all secrets (`NVIDIA_API_KEY`, `GROQ_API_KEY`, `CLOUDFLARE_API_TOKEN`, `GEMINI_API_KEY`, virtualenv vars, cargo paths) before spawning `/bin/sh`. Sets `PATH=<relate_bin_dir>:/usr/local/bin:/usr/bin:/bin` and `RELATE_TELEMETRY=off`.
  - Enforces **`timeout = 30.0s`** per command (returning exit code `124` on kill -> `timeout` failure) and truncates combined stdout+stderr above `MAX_OUTPUT = 8000` chars (`4000` head + `4000` tail).
- **Isolated Independent Variable ([`arms.py`](../../windtunnel/harness/arms.py)):**
  - All CLI arms use identical `_SYSTEM_BASE` and identical `BASH_TOOL` function schema. Only the injected context section swaps:
    1. `raw_docs`: `_root.txt` + `_agent-context.txt`
    2. `shipped_skill`: `corpus/relate/skill/SKILL.md` (`17,417` chars)
    3. `evolved_skill`: `data/skills/relate.evolved.md` (`6,225` chars)
    4. `mcp`: explicitly raises `NotImplementedError` in [`mcp_arm.py`](../../windtunnel/harness/mcp_arm.py) (see `FAILURES.md` — MCP has no bash/filesystem tool to write `answer.txt` reliably on file-output tasks without adding extra tools that break variable isolation).
- **Minimal Loop ([`agent.py`](../../windtunnel/harness/agent.py)):** Capped at **`max_turns = 12`**, **`max_tokens = 1200`** per completion, truncating tool results in chat history at `6000` chars, emitting real-time `"call"`, `"result"`, `"final"` callbacks used by [`live.py`](../../windtunnel/harness/live.py) to record timed JSON transcripts (`web/data/flights/*.json`).
- **Deterministic State-Based Gates ([`tasks/registry.py`](../../windtunnel/tasks/registry.py)):**
  - Never grades LLM prose. Opens `graph.rl` read-only via `relate-db` or parses `answer.txt`.
  - Crucially, `_gate_vector` checks THREE assertions via Cypher: `valueType(n.<prop>) STARTS WITH 'VECTOR'` (>= `3` nodes), `SHOW INDEXES YIELD type WHERE type = 'VECTOR'` (>= `1` index), and exact `answer.txt` match — stopping an agent from computing cosine similarity mentally in Python/prose and cheating!

### C. Single-Writer Threading Model (`harness/fly.py`)

```text
[Worker Thread 1] --(sandbox + LLM API)--> TrialRecord -\
[Worker Thread 2] --(sandbox + LLM API)--> TrialRecord --+--> [Main Thread] --> Store.merge_nodes/rels -> windtunnel.rl
[Worker Thread N] --(sandbox + LLM API)--> TrialRecord -/      (Single writer lock respected; concurrent reads use read_only=True)
```

Relate enforces a strict single-writer lock per store file (exit code `5` on concurrent write lock). Windtunnel runs slow network LLM calls and `30s`-bounded sandboxes concurrently in a `ThreadPoolExecutor(max_workers=4..6)`, returning pure immutable `TrialRecord` objects to the main thread, which performs batched `UNWIND` parameterized writes (`BATCH = 500` in [`graph/store.py`](../../windtunnel/graph/store.py)).

### D. Multi-Provider BYOK Router (`windtunnel/llm/`)

[`llm/providers.py`](../../windtunnel/llm/providers.py) + [`llm/models.py`](../../windtunnel/llm/models.py) + [`llm/router.py`](../../windtunnel/llm/router.py) separate **logical model weights** (e.g., `gpt-oss-120b`) from **serving providers** (`nim`, `cloudflare`, `groq`, `gemini`), all speaking OpenAI `/chat/completions`:

- **60-Second Sliding Accounting (`_Window`):** Tracks `(timestamp, total_tokens)` per backend, pruning events older than `60.0s`, checking advertised `rpm` (e.g. `40` on `nemotron-ultra`) and `tpm` (e.g. `8000` on Groq).
- **Proactive Header Throttling (`_note_headers`):** Inspects `x-ratelimit-remaining-tokens`; if below `est_tokens_per_call` (`2000`), cools that backend immediately until `retry-after` / reset.
- **Retryable Cooldown & Jitter Failover (`max_attempts = 14`):** Cools on HTTP `429` (`7s`), `503` (`4s`), `500/502/504` (`3s`), or backend-specific tool-call schema errors `400/422` (`30s`), failing over immediately to another eligible backend sorted by `-(weight + random() * 0.25)`. Non-retryable `401/403/404` raise `RouterError` immediately without leaking API keys.

---

## 3. When NOT to Use Relate (Architectural Boundaries)

Knowing Relate's hard systems limits is what separates senior architecture from hype:

1. **Multi-process concurrent writes:** Do not open one `.rl` file writable across worker threads/processes. Windtunnel keeps worker threads stateless and channels all writes through one main-thread `Store`.
2. **Large blobs & dense vectors in browser WASM32:** WASM linear memory bounds what browsers can hydrate safely. [`windtunnel/graph/export.py`](../../windtunnel/graph/export.py) strips `DocChunk`, `SkillLine`, and `MCPTool` vectors during browser seed generation (`EMBED_LABELS = {"Flag"}`), caps string properties at **`TEXT_CAP = 400`**, batches statements (`NODE_BATCH = 150`, `REL_BATCH = 400`), and stores verbose step transcripts externally in `web/data/flights/*.json`.
3. **Sandboxed execution & OS process lifecycle:** Cypher cannot enforce `30s` process timeouts, scrub OS environment variables, or intercept POSIX exit codes; execution stays in Python, while Relate acts as the structured analytical graph.
