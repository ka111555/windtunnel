# 02. Relate Graph Schema & Core Algorithms

> **Core Distinction:** Unlike flat JSONL log aggregators or SQL tables where every diagnostic needs custom Python glue, Windtunnel joins the **static tool surface** directly to **dynamic execution traces** in a single embedded `.rl` store (`18` node labels, `27` relationship types declared in `ONTOLOGY`, `25` active in `data/windtunnel.rl`), letting one Cypher traversal map a failing LLM trial to its upstream CLI maintainer commit.

---

## 1. The Two-Half Ontology (`windtunnel/graph/schema.py`)

[`windtunnel/graph/schema.py`](../../windtunnel/graph/schema.py) enforces `17` uniqueness constraints (`_UNIQUE_ID` — all node labels except `Failure`), `8` range indexes (`Flag.tool`, `Command.tool`, `Trial.arm`, `Trial.model`, `Trial.passed`, `Task.split`, `Trap.kind`, `Failure.kind`), `4` `384`-d cosine vector indexes, and `2` full-text indexes (`DocChunk.text`, `SkillLine.text`). Note two subtle engineering details straight from the code: `RAN` and `READ` are defined in `ONTOLOGY` as reserved edges (`27` defined vs `25` active on disk), and `compiler.py` writes `(Patch)-[:TARGETS]->(Task)` (`43` edges) even though the `ONTOLOGY` docstring describes `TARGETS` as `(Patch)->(Trap|Failure)`:

```text
=== HALF 1: STATIC TOOL SURFACE ===                     === HALF 2: DYNAMIC FLIGHT RECORD ===
(Tool) -[:HAS_SURFACE]-> (Surface)                      (Task) <--[:OF_TASK]- (Trial) -[:USED_ARM]-> (Arm)
  |                                                                             |         \
  +-[:HAS_COMMAND]-> (Command) -[:EXITS_WITH]-> (ExitCode)                 [:HAS_STEP]    [:HIT]
  |                     |                                                       v            v
  |                [:HAS_FLAG]                                               (Step)       (Failure)
  |                     v                                                       |            |
  +-[:HAS_MCP_TOOL]-> (MCPTool)                                            [:INVOKED]        |
  +-[:HAS_SKILL_LINE]-> (SkillLine)                                          /     \         |
  +-[:HAS_DOC]-> (DocChunk)                                                 v       v        v
                        ^                                             (Flag)   (GhostFlag)<-[:BLAMES]
                        |                                                        |    \
               [:DEFINED_IN] / [:LAST_CHANGED_IN]                         [:PASSED_TO] [:MISTAKEN_FOR]
                        |                                                        v       v
                     (Commit)                                               (Command / Flag)
                                                                                 ^
=== BRIDGE: PREDICTIONS & EVOLUTION PROVENANCE ===                               |
(Trap) -[:ABOUT]-> (Flag|Command|...)    (Trap) -[:PREDICTED]-> (Failure)        |
(Generation) -[:PRODUCED]-> (Patch) -[:ADDS]-> (SkillLine)                       |
(Patch) -[:TARGETS]-> (Task)             (Patch) -[:PROVEN_BY]-> (Trial {passed:true})
```

> [!TIP]
> **Critical Relate Schema Design Pattern (`_VECTOR_FILTERS`):** In `schema.py`, the vector index DDL for `Flag` is **`FOR (n:Flag) ON (n.embedding) WITH [n.tool, n.command]`**. Including `n.command` inside the HNSW filter list allows Cypher `SEARCH f IN (VECTOR INDEX flag_vec FOR $q WHERE f.tool = $t AND f.command IN [$sub, '(global)'] LIMIT 14)` to pre-filter candidates inside the index scan rather than post-filtering after global KNN retrieval — preventing a ghost typed during `relate query` from ever matching a flag belonging only to `relate push`.

---

## 2. Static Trap Detection (`windtunnel/analyze/traps.py`)

Running `detect_all()` executes six detectors **before a single inference token is spent**:

| Trap Kind | Mechanism & Exact Threshold | Relate 1.4.0 Count | Key Empirical Finding |
| :--- | :--- | :---: | :--- |
| **`confusable_flags`** | Matrix cosine `V @ V.T` across same-command flags (excluding `ALIAS_OF` pairs). Cutoff **`0.84`**. | **`7`** (`0` runtime hits) | Top pair: `[serve] --body-deadline-secs ~ --header-deadline-secs` (`0.920`), `[query] --pretty ~ --json` (`0.886`), `[extension] --approve ~ --re-approve` (`0.841`) |
| **`convention_gap`** | Scans GNU Coding Standards long options (`corpus/_conventions/gnu_long_options.txt`, `354` lines) absent from Relate flags: matches against subcommand names OR entry `(global)`/`query` flags at `>= 0.84` | **`1`** (`4` runtime hits) | Predicted **`--info`** because `info` is a Relate subcommand (`severity: 1.0`, `predicted_ghost: '--info'`). Achieved **`57.1%`** overall recall and **`50.0%`** out-of-sample in `gen 78`! |
| **`no_example`** | `MATCH (c:Command) WHERE c.has_example = false AND c.name <> '(global)'` | **`0`** | Every Relate command help page shipped worked examples |
| **`undocumented_flag`** | `MATCH (f:Flag) WHERE NOT (f)-[:DEFINED_IN]->()` (excluding `--help`, `--version`) | **`0`** | Every CLI flag appeared in at least one doc chunk or skill line |
| **`undocumented_exit_code`** | Nonzero `ExitCode.kind` / `exit N` absent from combined `DocChunk` + `SkillLine` text | **`0`** | All nonzero Relate codes (`1, 2, 5, 6, 7`) are documented |
| **`mcp_bloat`** | `MCPTool.schema_tokens >= 250` (`MCP_BLOAT_TOKENS = 250`) | **`0`** | Largest Relate MCP tool is `write_cypher` at **`188`** tokens (`750` chars) |

### Why `0.84` Cosine (And Why Not `0.90` or `0.75`)?
- On `BAAI/bge-small-en-v1.5` over normalized CLI flag descriptions (`"<flag words>: <summary>"`), the 99th percentile of same-command pairs sits near **`~0.80`**.
- Setting `0.90` would miss obvious semantic twins like `[query] --pretty ~ --json` (**`0.886`**) and `[serve] --query-timeout-max-secs ~ --query-timeout-secs` (**`0.883`**), leaving only `--body-deadline-secs ~ --header-deadline-secs` (`0.920`).
- Dropping below `~0.82` drags in `--json ~ --jsonl` (`~0.81`) and creates noise. Crucially, the exact **`0.84`** cutoff was **not re-tuned** after seeing runtime flights; `confusable_flags` stayed honestly reported at **`0/7`** hits.

---

## 3. Command Parsing & 4-Stage Ghost Resolution (`steps.py`, `ghost.py`, `flight.py`, `intent.py`)

### Step Classification Logic (`harness/ghost.py` + `analyze/steps.py`)
1. `extract_invocations()` uses `shlex.split` and splits at shell separators (`|`, `&&`, `||`, `;`, `>`, `>>`, `<`, `2>`, `2>&1`) so downstream flags to `grep` or `jq` are **never** misattributed to `relate`.
2. Tracks the subcommand (first non-flag token matching known subcommands, else `"(global)"`).
3. Every `--flag` token is classified deterministically into one of three buckets:
   - **Real flag (`Step -[:INVOKED]-> Flag`):** Present on the active subcommand or `(global)`.
   - **Misplaced flag (`Failure {kind:'misplaced_flag'} -[:BLAMES]-> Flag`):** Real on some *other* subcommand AND the CLI exited with `USAGE_ERROR = 2` (`exit_code == 2` is required as proof, not a heuristic). Verified by unit test: `relate query ... --batch-size 10` at exit `2` blames `relate/push/--batch-size`, while at exit `0` it does not.
   - **Ghost flag (`Step -[:INVOKED]-> GhostFlag`, `Failure -[:BLAMES]-> GhostFlag`):** Not present in `Flag` nodes or the regex scrape of every `--[a-z][a-z0-9-]+` token in `corpus/relate/cli/*.txt` (this extra vocabulary guard prevents unparsed alias spellings from turning into false-positive ghosts!).

### Why Vectors Alone Fail on Ghosts — The 4-Stage Waterfall (`intent.py`)
As [`windtunnel/analyze/intent.py`](../../windtunnel/analyze/intent.py) explicitly documents, pure embedding similarity over 2-word flag strings fails badly when the tool has **no flag equivalent at all**: for example, **`bge-small` maps `--output` to `--markdown` at cosine `0.87`**, which is semantic nonsense (`--output answer.txt` meant shell redirection `> answer.txt`).

So `_resolve_ghost()` uses a strict 4-tier cascade:
1. **`subcommand` rule (deterministic, sim `1.0`):** `text.lstrip("-") in surface.commands` -> `--info` resolves directly to `Command` `info` (`"run the info subcommand"`).
2. **`ghost_resolutions.json` cache (deterministic offline replay):** Reuses previously validated resolutions without API calls.
3. **Frontier model (`nemotron-ultra`, allowed answer `"NONE"`):** Inspects exact shell command, stderr head, and top `14` filtered vector candidates from `flag_vec`; validated so `meant` must equal either `"NONE"` or one of the `14` real candidate names! This resolved `--output -> NONE ("redirect stdout > answer.txt")` and `--env -> NONE ("prefix RELATE_PREVIEW=ontology relate ...")`.
4. **Vector `SEARCH` `nearest` fallback:** Used only if offline and uncached, explicitly tagged `how = "nearest"`.

---

## 4. The Skill Compiler Loop (`evolve/compiler.py`) & Held-Out Proof (`prove.py`)

| Mechanism | Design Detail in `windtunnel/evolve/compiler.py` | Why It Matters |
| :--- | :--- | :--- |
| **Grounding in Real Docs** | `_ground()` queries `VECTOR INDEX docchunk_vec` with `embed_one(task_prompt)` (`k=2`) and injects `[doc] ## heading` excerpts alongside train stderr lines (`exit != 0`). | Prevents the compiler LLM from inventing nonexistent CLI flags when writing repair guardrails. |
| **Delimiter Serialization** | `_COMPILER_SYSTEM` outputs `===SKILL===\n...\n===PATCHES===\n<summary> :: <task_ids>` instead of JSON. | Escaping full multi-block Markdown with inline backticks and Cypher quotes inside JSON routinely corrupts LLM structured output. |
| **Strict Hill-Climbing Gate** | Accepts generation `g` **only** if `(gpass > best_pass + 1e-9)` or `(abs(gpass - best_pass) < 1e-9 and gtokens < best_tokens)`. Subsequent rounds always mutate **`best_skill`**, NOT the latest candidate! | Rejected `gen 1` (`25%`) and `gen 2` (`37.5%`) were quarantined so bad edits never poisoned `gen 3` (`87.5%`). |
| **Train-Split Quarantine** | `_evidence()` queries strictly `Trial {split:'train'}` (`4` tasks). `_reset_flight()` clears candidate trials between train rounds; `prove.py` runs `PROVE_GEN = 99` on `split:'heldout'` (`5` tasks). | Guarantees zero test leakage from held-out prompts or stderr into `relate.evolved.md`. |
| **Embedding Patch Attribution** | `_attribute()` diffs `split_skill_text` units vs `prev_skill`, embeds each new `SkillLine` and `Patch.summary`, and assigns `ADDS` via `np.argmax(U @ P.T)`. | Gives granular patch provenance (`Patch -[:ADDS]-> SkillLine` & `Patch -[:PROVEN_BY]-> Trial`), rather than attaching every line to Patch 0. |

---

## 5. Browser WASM Architecture (`web/app.js` & `graph/export.py`)

How does the browser run real Relate without a backend server?
1. [`graph/export.py`](../../windtunnel/graph/export.py) exports `data/windtunnel.rl` into [`web/data/graph.cypher`](../../web/data/graph.cypher) (`81` lines, `2.28 MB`): `17` `CREATE CONSTRAINT` statements + `CREATE VECTOR INDEX flag_vec` + `UNWIND [...] AS row CREATE (n:Label)` chunks (`NODE_BATCH = 150`, `REL_BATCH = 400`, `TEXT_CAP = 400`). Only `Flag` keeps its 384-d `vector(..., 384, FLOAT32)` array (`EMBED_LABELS = {"Flag"}`).
2. [`web/app.js`](../../web/app.js) boots `./vendor/relate-wasm/relate.js` (`relate_bg.wasm`, `7.17 MB`), instantiates `new RelateDb()`, and executes the `81`-statement `graph.cypher` seed in JS batches (yielding via `setTimeout(r, 0)` so the UI stays responsive, finishing in `~2.2s`).
3. Precomputed static tables load instantly from [`web/data/report.json`](../../web/data/report.json) (`12.8 KB`) with per-panel `safe(...)` error isolation, while the **Cypher Console** and **Live Ghost-Flag Search** (`Xenova/bge-small-en-v1.5` in ONNX/Transformers.js executing live `SEARCH f IN (VECTOR INDEX flag_vec FOR $q WHERE f.tool='relate' LIMIT 5)`) query the live `RelateDb` WASM instance directly in browser memory.
