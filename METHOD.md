# Method

How every number in this repository is produced, so it can be verified and reproduced.

## Corpus

The tool under test is **Relate 1.4.0** itself. Its surface is frozen under `corpus/relate/` so analysis runs reproducibly offline:

- `cli/`: `relate --help`, `relate agent-context`, and `relate <command> --help` for all 14 commands (`134` `Flag` nodes, `6` `ExitCode` nodes).
- `mcp/`: the `tools/list` response from `relate serve --mcp stdio` (`3` `MCPTool` nodes).
- `skill/`: the binary-embedded agent skill (`relate skill install`): `SKILL.md` (`17,417` chars, `17,493` bytes, `17.4 KB`) plus 18 reference files (`234` `SkillLine` nodes across generations).
- `docs/`: 14 agent-facing documentation pages fetched from `relatedb.ai` (`321` `DocChunk` nodes).
- `_conventions/`: `gnu_long_options.txt`, the GNU Coding Standards Table of Long Options used for convention-gap prediction.

Git provenance (`110` `Commit` nodes) is fetched over the GitHub REST API (unauthenticated, cached under `corpus/relate/git/`).

## The graph

Two halves meet at the blame edges. Full DDL is in [`windtunnel/graph/schema.py`](windtunnel/graph/schema.py). On disk, [`data/windtunnel.rl`](data/windtunnel.rl) holds **`1,722` nodes** and **`5,257` relationships**:

- **Surface:** `Tool` (`1`), `Surface` (`4`), `Command` (`14`), `Flag` (`134`), `ExitCode` (`6`), `MCPTool` (`3`), `SkillLine` (`234`), `DocChunk` (`321`), `Commit` (`110`).
- **Flight record:** `Task` (`9`), `Arm` (`3`), `Trial` (`115`), `Step` (`663`), `Failure` (`73`), `GhostFlag` (`3`), `Trap` (`8`), `Patch` (`17`), `Generation` (`4`).
- **Key edges:** `HAS_FLAG`, `DEFINED_IN`, `LAST_CHANGED_IN`, `CONFUSABLE_WITH`, `PASSED_TO`, `HAS_STEP`, `RAN`, `INVOKED`, `READ`, `HIT`, `BLAMES`, `MISTAKEN_FOR`, `ABOUT`, `PREDICTED`, `TARGETS`, `ADDS`, `PROVEN_BY`, `PRODUCED`.

Every `Flag`, `MCPTool`, `SkillLine`, and `DocChunk` carries a 384-dim `bge-small-en-v1.5` embedding, indexed with a Relate cosine `VECTOR INDEX`. The browser uses the same model (`Xenova/bge-small-en-v1.5` via `transformers.js`) so any flag typed into the dashboard is embedded compatibly with stored `Flag` vectors.

Structural invariants are checked with `windtunnel check` and repaired with `windtunnel repair` ([`windtunnel/graph/maintenance.py`](windtunnel/graph/maintenance.py)), verifying `0` orphan steps/failures, `0` steps/failures missing `tool`, and `0` stale `GhostFlag` nodes. To respect in-RAM index bounds in browser WASM, `windtunnel export` ([`windtunnel/graph/export.py`](windtunnel/graph/export.py)) caps long text properties at `400` chars (`TEXT_CAP = 400`), keeps `Flag` embeddings only in `web/data/graph.cypher`, and leaves full timed flight event streams in `web/data/flights/*.json`. See [README.md](README.md#when-not-to-use-relate-architectural-boundaries) for the single-writer and storage boundary rules.

## Static traps

[`windtunnel/analyze/traps.py`](windtunnel/analyze/traps.py) runs before any trial executes:

- **Confusable flags (`confusable_flags`):** within each command, flag pairs whose embeddings exceed cosine **0.84** (`7` pairs on Relate: `--body-deadline-secs ~ --header-deadline-secs` at `0.920`, `--ws-allow-origin ~ --bolt` at `0.898`, `--pretty ~ --json` on both `query` and `(global)` at `0.886`, `--query-timeout-max-secs ~ --query-timeout-secs` at `0.883`, `--ws-allow-origin ~ --origin` at `0.877`, and `--approve ~ --re-approve` at `0.841`). The `0.84` cutoff was chosen from the distribution (~`0.80` 99th percentile for same-command pairs): `0.90` would miss `--query-timeout-max-secs ~ --query-timeout-secs` (`0.883`), `--pretty ~ --json` (`0.886`), and `--approve ~ --re-approve` (`0.841`), while `--json ~ --jsonl` (~`0.81`) falls just below the threshold.
- **Convention gaps (`convention_gap`):** checks GNU long options (`corpus/_conventions/gnu_long_options.txt`) absent from Relate's flag table against Relate subcommand names and `(global)`/`query` flags at the same `0.84` threshold. On Relate, this flags `--info` (`info` is a subcommand, not an option) before any trial runs.
- **Missing examples / undocumented flags / undocumented exit codes / MCP bloat:** rule-based checks over the surface. On Relate these return `0` traps, contrasting with tools that leave options or exit codes undocumented.

## Blame, ghost resolution, and scorecard

[`windtunnel/analyze/steps.py`](windtunnel/analyze/steps.py), [`windtunnel/analyze/flight.py`](windtunnel/analyze/flight.py), [`windtunnel/analyze/intent.py`](windtunnel/analyze/intent.py), and [`windtunnel/analyze/blame.py`](windtunnel/analyze/blame.py) turn raw trial commands into graph blame:

1. **Ghost resolution:** When an agent passes an unknown flag, `write_step_blame` checks if it matches a subcommand (`--info` -> `info (subcommand)`), checks cached model intent resolutions in [`data/ghost_resolutions.json`](data/ghost_resolutions.json) (`--output`, `--env`), or falls back to cosine `SEARCH` on `flag_vec`.
2. **Blame chains:** Joins `Trial -> Step -> GhostFlag -> Command -> Commit` (`blame_chains` in `web/data/report.json`), linking `--info` (`4` trials), `--output` (`2` trials), and `--env` (`1` trial) to `surfaces/relate-cli/src/help/options.rs` and commit `4c65ea6958be` (`Michael Hunger`).
3. **Prediction scorecard:** `link_predictions` connects `Trap -[:PREDICTED]-> Failure` and measures recall and precision overall and out-of-sample on `gen 78` (`OUT_OF_SAMPLE_GEN = 78`, trials flown after `convention_gap` traps were written):
   - Overall (`7` attributable failures): `confusable_flags` `0/7` hits; `convention_gap` `4/7` (`57.1%` recall, `1/8` = `12.5%` trap precision).
   - Out-of-sample `gen 78` (`2` attributable failures): `confusable_flags` `0/7` hits; `convention_gap` `1/2` (`50.0%` recall, `1/8` = `12.5%` trap precision).

## The harness

Each trial runs in a throwaway directory with a scrubbed environment (no provider keys reach the agent's shell), the `relate` binary on `PATH`, and a per-command timeout (`30.0s`). The agent is a minimal, logged tool-calling loop ([`windtunnel/harness/agent.py`](windtunnel/harness/agent.py)) driven by the router; its tool is `bash` for CLI arms. Four arms isolate what the agent receives:

| arm | what the agent gets |
|---|---|
| `raw_docs` | the tool's raw `--help` and agent briefing |
| `shipped_skill` | the tool's shipped `SKILL.md` (`17.4 KB` / `17,417` chars) |
| `evolved_skill` | Windtunnel's evolved `SKILL.md` (`6.2 KB` / `6,225` chars) |
| `mcp` | the tool's MCP tools directly (scaffolded) |

Gates in [`windtunnel/tasks/registry.py`](windtunnel/tasks/registry.py) are deterministic and inspect the state on disk (the `.rl` store built or `answer.txt`), never agent prose. Vector tasks require `VECTOR`-typed property values and a `VECTOR` index so agents cannot pass by computing nearest neighbors in prose.

## Task suite

Nine tasks ([`windtunnel/tasks/registry.py`](windtunnel/tasks/registry.py)), split **train** (`4`) / **held-out** (`5`), levels L1 to L4: node creation, relationship modeling, vector search (persons, docs, cities), a dependency graph, and a read-only envelope-mode query. The evolver learns only from train tasks; held-out tasks (`generation = 99`) are scored separately.

## Evolve

In [`windtunnel/evolve/compiler.py`](windtunnel/evolve/compiler.py), each generation collects failures and stumbles on the **train** split, retrieves the top `DocChunk` matches via vector `SEARCH` to ground fixes in real documentation, asks the compiler model for a revised `SKILL.md` in delimiter format (`===SKILL===` / `===PATCHES===`), re-flies on train, and accepts only if the proposal achieves a higher pass rate or equal pass rate at fewer tokens. Accepted changes emit `Patch` nodes linked to targeted tasks (`TARGETS`) and added lines (`ADDS`).

Observed progression (`gen 0` to `gen 3`):

- `gen 0` (`shipped_skill`, accepted baseline): `50%` train pass, `59,577.4` (`59.6k`) tokens, `17,417` chars (`17.4 KB`, `17,493` bytes).
- `gen 1` (rejected): `25%` train pass, `33,810.8` (`33.8k`) tokens, `5,724` chars (`5.7 KB`).
- `gen 2` (rejected): `37.5%` train pass, `43,010.5` (`43.0k`) tokens, `5,921` chars (`5.9 KB`).
- `gen 3` (`evolved_skill`, accepted): `87.5%` (`88%`) train pass, `22,032.5` (`22.0k`) tokens, `6,225` chars (`6.2 KB`, `6,267` bytes on disk), a `63%` token cut.

## Prove

The held-out matrix (`generation = 99`, `59` trials, `325` steps) tests `raw_docs`, `shipped_skill`, and `evolved_skill` across `nemotron-ultra` (Frontier model) and `nemotron-lightning` (30B) at `2` seeds per task (`n=10` per cell; `n=9` for `nemotron-lightning/shipped_skill` because one second-seed run on `relate/L2-top-contributor` did not complete during recording—reported verbatim as `6/9` from `data/windtunnel.rl`). Surviving patches link `PROVEN_BY` to held-out passing trials (`20` held-out passes across the `7` `PROVEN_BY` patch summaries in `report.json`). Additional recorded cohorts in `data/windtunnel.rl`: `gen 3` (`8` trials, `46` steps), `gen 55` live flight replay on `relate/L3-vector-cities` (`2` trials, `21` steps), `gen 77` 4B stumble pass (`10` trials, `43` steps), and `gen 78` out-of-sample trap test (`36` trials, `228` steps).

## Models and the router

All model calls go through [`windtunnel/llm/router.py`](windtunnel/llm/router.py), mapping logical models ([`windtunnel/llm/models.py`](windtunnel/llm/models.py)) to provider backends with weight-biased selection, 60-second sliding request/token windows, and failover on 429/5xx/timeout:

| role | logical name | model weights | provider(s) |
|---|---|---|---|
| frontier | `nemotron-ultra` | `nemotron-3-ultra-Frontier model-a55b` | NVIDIA NIM |
| small (headline) | `nemotron-lightning` | `nemotron-3.5-lightning-30b-a3b` | NVIDIA NIM |
| compiler | `nemotron-ultra` | `nemotron-3-ultra-Frontier model-a55b` | NVIDIA NIM |
| stumbler (4B) | `nemotron-bolt` | `nemotron-3.5-bolt-e4b` | NVIDIA NIM |
| aux | `gpt-oss-120b/20b`, `qwen3.8-27b`, `gemini-flash-lite` | open / aux check models | Cloudflare / Groq / Gemini |

NVIDIA NIM handles primary load (clean at trial concurrency <= 4); Cloudflare and Groq back `gpt-oss` and `qwen` for cross-model checks. Across all recorded runs, the pipeline logged **`663` agent steps (~`670` total model calls including ghost intent and compiler calls) across `115` trials** (`46` train/gen 3 + `21` flight/gen 55 + `43` stumble/gen 77 + `228` OOS/gen 78 + `325` held-out/gen 99) with zero task failures attributable to rate limits.

## Ten questions for the graph

Run any query with `relate --database data/windtunnel.rl --read-only --mode table "<cypher>"`:

1. Confusable flag pairs: `MATCH (a:Flag)-[r:CONFUSABLE_WITH]->(b:Flag) RETURN a.name,b.name,round(r.sim,3) ORDER BY r.sim DESC`
2. Pass rate by model and arm (held-out): `MATCH (t:Trial {generation:99}) RETURN t.model,t.arm,round(avg(CASE WHEN t.passed THEN 1.0 ELSE 0.0 END),2) AS pass,round(avg(t.tokens_total)) AS tok ORDER BY pass DESC`
3. Ghost flags and what they meant: `MATCH (g:GhostFlag)-[m:MISTAKEN_FOR]->(x) RETURN g.text,coalesce(x.name,'') AS meant,m.how,round(m.sim,3) ORDER BY m.sim DESC`
4. Where agents burned tokens: `MATCH (t:Trial)-[:OF_TASK]->(k:Task) RETURN k.title,round(avg(t.tokens_total)) AS tok ORDER BY tok DESC`
5. Evolved skill lines and the tasks they target: `MATCH (p:Patch)-[:TARGETS]->(k:Task) RETURN p.summary,collect(k.title)`
6. MCP tool schema sizes: `MATCH (m:MCPTool) RETURN m.name,m.schema_tokens ORDER BY m.schema_tokens DESC`
7. A failing trial's steps: `MATCH (t:Trial {passed:false})-[:HAS_STEP]->(s:Step) RETURN t.task,s.idx,s.exit_code,s.command ORDER BY t.id,s.idx LIMIT 20`
8. Generations of the compiler: `MATCH (g:Generation) RETURN g.n,g.train_pass,g.train_tokens,g.accepted ORDER BY g.n`
9. Flags with no documentation: `MATCH (f:Flag) WHERE NOT (f)-[:DEFINED_IN]->() RETURN f.command,f.name`
10. Full blame chain: `MATCH (t:Trial {passed:false})-[:HAS_STEP]->(:Step)-[:INVOKED]->(g:GhostFlag)-[:MISTAKEN_FOR]->(x) RETURN g.text,coalesce(x.name,'') AS meant,count(DISTINCT t) AS trials ORDER BY trials DESC`
