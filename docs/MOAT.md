# Windtunnel: Core Technical Moats, Practical Utility & Real-World Edge

> **Bottom Line Up Front (BLUF):** Most agent eval suites stop at a flat pass/fail CSV. Windtunnel's moat is turning **agent tool failure** into a **verifiable, two-half causal property graph on Relate (`1,722` nodes, `5,257` relationships)** that compiles bloated manuals (**`17.4 KB -> 6.2 KB`**, **`-64%`**) via held-out proof gates—lifting a **`30B` small model** from **`66.7% (6/9)` @ `51.4k` tokens** to **`100% (10/10)` @ `16.3k` tokens (`gen 99`)**, beating a **`Frontier model` frontier model** on raw docs (**`80% (8/10)` @ `18.9k` tokens**).

---

## Executive Summary Card

| Pillar | What Competitors Typically Ship | Windtunnel's Moat (Verified in Code) |
| :--- | :--- | :--- |
| **Root-Cause Attribution** | Flat JSON logs & grep over stdout | Dual-half Relate graph joining runtime [`Failure`](../windtunnel/graph/schema.py#L42) -> [`GhostFlag`](../windtunnel/graph/schema.py#L36) -> [`Command`](../windtunnel/graph/schema.py#L29) -> upstream [`Commit`](../windtunnel/graph/schema.py#L35) |
| **Prompt / Skill Engineering** | Manual trial-and-error edits (`17.4 KB` bloat) | Closed-loop [`evolve()`](../windtunnel/evolve/compiler.py#L171-L235) compiler grounded in Relate HNSW `docchunk_vec` retrieval + strict train-only hill-climbing |
| **Overfitting Protection** | Tuning prompts directly against benchmark tasks | Separate `train` vs `heldout` (`PROVE_GEN = 99`) split with explicit [`PROVEN_BY`](../windtunnel/evolve/prove.py#L37-L46) verification edges |
| **Pre-Flight Trap Detection** | Discover failures only after burning API spend | Static GNU-convention & cosine (`>= 0.84`) detector [`detect_all()`](../windtunnel/analyze/traps.py#L42-L56) predicting [`--info`](../web/data/report.json#L265-L271) before 1 token runs |
| **Scoped Vector Matching** | Global vector search returning cross-command noise | Native filtered HNSW [`flag_vec`](../windtunnel/graph/schema.py#L92-L114) scoped `WHERE f.tool = $t AND f.command IN $scope` + 4-tier cascade |
| **Reproducibility & Auditability** | Cloud-only SaaS tied to proprietary live API keys | Pure offline [`reanalyze()`](../windtunnel/analyze/flight.py#L145-L171) + full browser [`@relate/relate-wasm`](../web/app.js#L1) & `Xenova/bge-small-en-v1.5` interactive studio |

---

## 1. The Core Moat: Dual-Half Provenance Graph ("`git blame` for AI Agents")

Traditional evaluation frameworks treat an agent's tool call as opaque text. [`windtunnel/graph/schema.py`](../windtunnel/graph/schema.py#L1-L79) models **two distinct worlds inside one embedded Relate `.rl` database** joined by deterministic blame edges:

1. **Tool Surface Half:** `Tool`, `Surface`, `Command`, `Flag` (`384-d` BGE embeddings), `ExitCode`, `MCPTool`, `SkillLine`, `DocChunk`, and git `Commit` nodes (`LAST_CHANGED_IN`).
2. **Agent Flight Half:** `Task`, `Arm`, `Trial`, `Step`, `Failure`, `GhostFlag`, static `Trap`, `Patch`, and `Generation` nodes.

Because `:INVOKED`, `:MISTAKEN_FOR`, `:PASSED_TO`, `:BLAMES`, `:LAST_CHANGED_IN`, and `:PROVEN_BY` connect both halves in a single queryable graph:
- One Cypher traversal traces a runtime CLI failure (`relate --database graph.rl --info`, **`4`** failing trials) directly to the exact subcommand handler ([`options.rs`](../web/data/report.json#L336)) and upstream git commit (**`4c65ea6958be`**, `Michael Hunger`).
- Every line of the evolved `6.2 KB` skill is embedding-attributed via [`_attribute()`](../windtunnel/evolve/compiler.py#L284-L295) to a `Patch` node (`ADDS`), linked to the training failure it fixed (`TARGETS`), and verified across **`20`** held-out passing trials (`PROVEN_BY`, **`10`** on `30B` + **`10`** on `Frontier model`).

---

## 2. Economic Moat: Defeating the `40.4x` Input-Token Asymmetry

Why do long `SKILL.md` manuals cripple coding agents financially and accuracy-wise?
Across **`115`** recorded trials (**`663`** CLI steps, **`3.53M`** total tokens):
- Agents consumed **`3,442,691` input tokens vs `85,290` output tokens (`40.4x` ratio, `97.6%` input)** because the skill/context file is re-sent on **every single tool turn**.
- Relate's shipped **`17,417`-char (`17.4 KB`)** manual caused `nemotron-lightning` (`30B`) to burn **`51,437` avg tokens (`7.6` steps)** and pass only **`66.7% (6/9)`**. Worst of all, on held-out `L3-vector-cities`, it externalized instructions into a relative file (`references/vector.md`) unreachable to an isolated bash agent—scoring **`0/4 (0%)`** across both `30B` and `Frontier model` on `raw_docs` & `shipped_skill` (ending at **`81,372` tokens / `7` syntax errors** in replay).

[`compiler.py`](../windtunnel/evolve/compiler.py#L28-L53) solves this structurally rather than heuristically:
- **Grounding in real docs, zero hallucinated flags:** [`_ground()`](../windtunnel/evolve/compiler.py#L95-L102) queries Relate's `docchunk_vec` HNSW index for the exact documentation sections matching each failing training task before calling the compiler LLM.
- **Strict regression rejection:** Every candidate generation is re-flown on training tasks and kept **only** if `gpass > best_pass` or `(gpass == best_pass and gtokens < best_tokens)` ([`compiler.py#L222`](../windtunnel/evolve/compiler.py#L222)). Both `gen 1` (**`25%`** pass) and `gen 2` (**`38%`** pass) regressions were automatically rejected; **`gen 3`** jumped to **`87.5%`** train pass while cutting skill size **`64%`** (**`17.4 KB -> 6.2 KB`**) and training spend **`63%`** (**`59.6k -> 22.0k`** tokens).
- **Small-model lift on unseen held-out tasks (`gen 99`):** On held-out tasks never seen during evolution, `nemotron-lightning (30B)` + `evolved_skill` hits **`100% (10/10)` at `16.3k` tokens**, beating `nemotron-ultra (Frontier model)` on `raw_docs` (**`80% (8/10)` at `18.9k` tokens**).

---

## 3. Pre-Flight Trap Prediction & Honest Precision/Recall Accounting

Shipping a prompt tweak without static traps means waiting for CI bills to reveal obvious CLI UX flaws. Before running a single model trial, [`windtunnel/analyze/traps.py`](../windtunnel/analyze/traps.py#L42-L56) detects **`6` structural failure modes** directly inside Relate:

| Detector | Mechanism / Threshold | Finding on Relate 1.4.0 |
| :--- | :--- | :--- |
| **Convention Gaps (`_convention_gaps`)** | Cross-references GNU Coding Standards options against real subcommands & `[global, query]` entry-point vector matches | Predicted `--info` (`cos 1.00`) -> **`4/7 (57.1%)`** overall failure recall, **`1/2 (50.0%)`** out-of-sample in `gen 78` |
| **Confusable Flags (`_confusable_flags`)** | Data-calibrated cosine **`>= 0.84`** over same-command `Flag` embeddings (excluding declared `ALIAS_OF` pairs) | Flagged **`7`** pairs (`--body-deadline-secs` ~ `--header-deadline-secs` `0.920`, `--pretty` ~ `--json` `0.886`); **`0/7`** runtime hits (honestly reported) |
| **MCP Bloat (`_mcp_bloat`)** | Flags JSON input schemas **`>= 250`** estimated tokens | Keeps context bloat quantifiable per `MCPTool` node |
| **Missing Examples / Undoc Flags & Exits** | Graph absence checks (`has_example = false`, `NOT (f)-[:DEFINED_IN]->()`, `ExitCode` text missing) | Pinpoints CLI gaps maintainers can fix upstream |

---

## 4. Scoped HNSW Filtering + Evidence-First Ghost Resolution

Naive vector search on short CLI tokens breaks quickly in practice—as documented directly in [`windtunnel/analyze/intent.py`](../windtunnel/analyze/intent.py#L3-L18), `--output` sits at **`cosine 0.87`** to `--markdown` under `bge-small`, which would misdiagnose what the agent actually wanted. Windtunnel avoids this trap in three ways:

1. **Pre-Filtered Relate Vector Index (`WITH [n.tool, n.command]`):** [`vector_index_ddl()`](../windtunnel/graph/schema.py#L104-L114) restricts HNSW search via `WHERE f.tool = $t AND f.command IN $scope` (`[subcommand, "(global)"]`), never leaking flags from unrelated subcommands ([`flight.py#L31-L37`](../windtunnel/analyze/flight.py#L31-L37)).
2. **Evidence-Based Misplaced-Flag Classification:** [`analyze_command()`](../windtunnel/analyze/steps.py#L74-L92) only blames a flag from another subcommand as `misplaced_flag` when the binary actually returned **`exit_code == 2` (`USAGE_ERROR`)**—hard runtime proof, not regex guesswork.
3. **4-Tier Resolution Cascade:**
   - **Rule:** If a `--ghost` matches a real subcommand name (`--info` -> `relate info`), resolve deterministically (`sim = 1.0`, `how = "subcommand"`).
   - **Committed Cache:** Reuse [`data/ghost_resolutions.json`](../windtunnel/analyze/intent.py#L26) for zero-key offline replay.
   - **Frontier Model Bounded Choice:** Prompt `nemotron-ultra` with exact `stderr` + top `k=14` scoped flags; constrain output strictly to `NONE` or one of those `14` verified candidates.
   - **Vector Fallback:** Nearest `flag_vec` match explicitly labeled low-confidence.

---

## 5. Offline Re-Analysis & Zero-Backend WASM Verification

- **Pure Function Step Separation:** [`reanalyze()`](../windtunnel/analyze/flight.py#L145-L171) drops only derived `:INVOKED` / `:BLAMES` / `GhostFlag` annotations and re-derives the blame graph straight from committed `Step` transcripts without re-running expensive LLM trials. Similarly, [`reattribute()`](../windtunnel/evolve/compiler.py#L298-L318) recomputes `Patch-[:ADDS]->SkillLine` cosine ownership offline.
- **Full Browser Parity (Not a Mock JSON UI):** [`web/app.js`](../web/app.js#L1245-L1334) loads `@relate/relate-wasm`, ingests the full [`graph.cypher`](../web/data/graph.cypher) (`1,722` nodes in batched `300`-statement transactions), executes arbitrary openCypher in `~1–9 ms`, and runs `Xenova/bge-small-en-v1.5` client-side in-browser to query `flag_vec` (`--output-format` -> `--markdown` `cosine 0.8541`). Offline test parity between `data/windtunnel.rl`, `web/data/report.json`, and `web/data/flights/` is continuously verified in [`tests/test_windtunnel.py`](../tests/test_windtunnel.py).

---

## 6. Operational Resilience & Real-World Utility Beyond One Benchmark

- **Multi-Provider Rate-Limit & Cooldown Router:** [`LLMRouter`](../windtunnel/llm/router.py#L64-L159) tracks per-backend `60s` sliding request/token windows (`_Window`), respects server `Retry-After` / `429` / `5xx` cooldowns, fails over dynamically across free-tier & production backends (NVIDIA NIM, Groq, Cloudflare, Gemini), and enforces non-leaking exception paths tested in [`test_router_failover_cooldown_and_no_secret_leak`](../tests/test_windtunnel.py).
- **Drop-In Scope Beyond Relate:** Everything in the ontology (`tool=$t`, `corpus/<tool>/{cli,mcp,skill,docs,git}`, [`tasks/registry.py`](../windtunnel/tasks/registry.py)) parameterizes by `--tool`. Any CLI utility that exposes `--help` text and verifiable exit states can run through `scan -> traps -> fly -> blame -> evolve -> prove -> export`.

---

## 7. Honest Boundaries (No Inflated Claims)

| Limit | Exact Observed Reality | Source |
| :--- | :--- | :--- |
| **Sample Size** | `n = 9` or `10` trials per `gen 99` cell; Wilson `95%` CI for `10/10` spans `[72%, 100%]` | [`report.json`](../web/data/report.json#L80-L157) |
| **Trap Hit Asymmetry** | `convention_gap` caught `4/7` failures; `confusable_flags` (`7` pairs) scored `0/7` runtime hits | [`report.json`](../web/data/report.json#L222-L242) |
| **Unimplemented Surface** | `build_mcp_arm()` raises `NotImplementedError` (`MCPTool` schemas are indexed for bloat traps only) | [`tests/test_windtunnel.py`](../tests/test_windtunnel.py) |
| **Model Ceiling Reality** | Compresses deterministic CLI mechanics; frontier reasoning remains capped by underlying task specs and single-tool scope | [`compiler.py`](../windtunnel/evolve/compiler.py#L11-L13) |
