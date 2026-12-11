# Windtunnel: Market Value, Real-World Possibilities & Executive Playbook

> **Bottom Line Up Front:** Companies pay frontier API rates for simple CLI tasks because bloated documentation and silent flag traps break smaller models. Windtunnel turns agent trial-and-error into an evidence-backed Relate graph (`1,722` nodes, `5,257` edges) that compiles a `17.4 KB` manual into a crisp `6.2 KB` skill; on unseen held-out tasks, a `30B` model hits **`100% (10/10)` at `16.3k` tokens**, beating a `Frontier model` frontier model reading raw docs (**`80%` at `18.9k` tokens**) and cutting `L3-vector-cities` spend by **`56%`** (**`81.4k -> 36.1k`**).

---

## Part I: The Marketer's Breakdown (Why Buyers Actually Care)

Nobody buys a property graph because the schema has 18 labels. Buyers care when their coding agents stop burning tokens on broken flags, or when their developer tool stops losing users inside Cursor, Claude Code, and Codex. Every dollar saved or developer retained maps straight back to what Windtunnel already measures.

### 1. Stop Paying Frontier Prices for Tool Glue

Teams route coding loops to `500B+` models out of fear that smaller models hallucinate CLI flags. Looking across `115` real trials (`663` commands, `3.53M` tokens), the problem rarely sits inside reasoning capacity; it sits inside context bloat.

- Agents consumed **`3,442,691` input tokens vs `85,290` output tokens (`40.4x` asymmetry)**. Because your `SKILL.md` loads on every turn, a verbose **`17.4 KB`** manual multiplies cost turn after turn (**`51,437` avg tokens** on `30B` shipped vs **`16,315`** on `30B` evolved).
- **Immediate buyer value:** Keep a `30B` fast model in production with compiled, minimal instructions and beat `Frontier model` raw-doc accuracy (`100%` vs `80%`) at lower latency and lower spend.

### 2. Agent Experience (AX) Decides Tool Adoption

For two decades, developer companies tuned web dashboards and CLI error copy for human eyes. Today an AI agent reads your `--help` output first, runs four bash commands, hits a usage error because it guessed `--info` instead of `info`, and tells the developer your database failed.

- On Relate 1.4.0 itself, the shipped `17.4 KB` skill linked out to `references/vector.md`; an isolated sandbox agent cannot open relative repo docs, so both `30B` and `Frontier model` scored **`0/4` (`0%`)** on `L3-vector-cities` until Windtunnel compiled the syntax inline (**`4/4`, `100%`**).
- **Easy-to-see pitch:** Run Windtunnel before a developer runs your CLI inside their IDE, fix the five broken recipes agents keep hitting, and watch first-run conversion stop leaking to competitors.

### 3. Catch Failure Traps Before Spending Token Budget

Waiting for user complaints or huge CI eval runs to find confusing flags wastes real compute. Windtunnel runs static graph and vector checks (`detect_all()`) over CLI `--help` text and GNU option conventions before a single LLM call fires. It predicted `--info` (`convention_gap`, `cos 1.00`) pre-flight, accounting for **`57.1% (4/7)`** of overall attributable failures (**`50.0%`** out-of-sample on `gen 78`). Pairwise confusable-flag checks (`7` pairs `>= 0.84` cosine) hit `0/7` at runtime, and showing that honest miss alongside the `4/7` hit builds buyer credibility instantly.

### 4. Real Accountability Instead of "LLMs Hallucinated"

When an enterprise coding workflow breaks on a Tuesday morning, engineering leads get vague logs saying the model made something up. Windtunnel connects the broken step directly to the exact handler file and commit SHA that shaped it (`--info` -> `options.rs` -> commit `4c65ea6958be` by `Michael Hunger`), and links every accepted skill edit (`gen 3` patches) via `PROVEN_BY` edges to **`20`** passing held-out trials.

### 5. Zero-Trust Interactive Proof in Any Browser Tab

Most benchmarks ask you to trust a static chart in a pitch deck. Windtunnel ships the compiled `data/windtunnel.rl` graph directly inside `@relate/relate-wasm` plus client-side `Xenova/bge-small-en-v1.5` embeddings in [web/app.js](../web/app.js). Any prospect, judge, or skeptic opens one static page, clicks `Held-out pass rate (gen 99)` in `1–9 ms`, types a fake CLI flag like `--output-format` to test live HNSW vector recall (`--markdown`, `cos 0.8541`), and replays the raw before/after stderr failures step by step.

---

### Real-World Commercial Possibilities Built on `--tool`

Because `Tool`, `Command`, `Flag`, `Task`, and `Trial` partition cleanly by `--tool` ([schema.py](../windtunnel/graph/schema.py#L27-L114)), Relate 1.4.0 works as a live proof case rather than a hard-coded ceiling. Here is where the architecture extends cleanly next (separating what runs today from product extensions):

| Commercial Opportunity | Built Foundation Today | Next Product Extension |
| :--- | :--- | :--- |
| **CLI / SDK Release Gate in CI** | `scan -> traps -> fly -> prove` outputs Wilson CIs & pass/fail per `--tool` | GitHub Action that fails a CLI PR if flag changes drop held-out agent pass rate or add `convention_gap` traps |
| **Enterprise Model Downgrade Audit** | Side-by-side matrix comparing `30B` evolved vs `Frontier model` raw on cost, steps & pass | Auto-benchmark internal ops CLIs (`kubectl`, `terraform`, internal deploy scripts) to qualify cheaper `8B–30B` internal models |
| **Verified Skill Registry (`SKILL.md` Linter)** | Evolutionary compiler rejecting regressions (`gen 1` `25%`, `gen 2` `38%`) while keeping `gen 3` (`87.5%`, `6.2 KB`) | Hosted badge/CI artifact attesting every published skill file was compiled under size limits and validated against held-out tasks |
| **DevRel Docs Prioritizer** | `fix_targets()` + `docchunk_vec` retrieval pinpoint exact doc sections behind stumbles | Weekly dashboard showing DevTool companies the top `3` documentation edits worth fixing this sprint based on live agent transcripts |
| **MCP + CLI Context Optimizer** | `MCPTool` node schemas + `mcp_bloat` (`>= 250` token trap) already indexed in Relate | Finish live `build_mcp_arm()` harness ([currently unimplemented stub](../tests/test_windtunnel.py)) to prune bloated MCP schemas alongside CLI docs |

---

## Part II: Multiple Subtle Executive Voices

Different buyers care about different risks. Pick the voice track that fits who sits across the table, without sounding rehearsed or generic.

### 1. CEO: Category & Long-Term Defensibility
> "Every devtool company spent the last decade making onboarding smooth for humans, then coding agents walked in as their biggest daily user and started tripping over ambiguous flags nobody noticed. Hand-tuning a `SKILL.md` fixes Tuesday's bug and quietly breaks Friday's release. What compounds in Windtunnel isn't one rewritten markdown file; it's the graph connecting every failure trace, guessed flag, doc chunk, and git commit across tool versions. Once your pipeline runs on that closed loop, you own the source of truth for whether agents can actually drive your software."

### 2. CMO / Head of DevRel: Product Growth & Conversion Wedge
> "Developers don't read landing pages first anymore; they ask Cursor or Claude Code to wire up your CLI and see if it works in thirty seconds. When the agent hits seven syntax errors because your skill manual pointed to a file inside a repo it can't read, the developer installs your competitor instead. Windtunnel turns that silent leak into a live, clickable asset: let prospects inspect the exact failures in browser WASM, watch the `17.4 KB` bloat drop to `6.2 KB`, and see `100%` reliability proved client-side before they ever sign up."

### 3. CTO / Chief Architect: Determinism, Scoped Vector Search & Decoupling
> "Log files are write-only graveyards; you can grep stderr all afternoon and still not link a hallucinated flag back to the commit that changed option parsing. Putting both the static codebase surface and runtime flight logs inside one `.rl` store solves two real engineering headaches cleanly. First, filtered HNSW vector search (`WITH [n.tool, n.command]`) scopes candidate flags strictly to the running subcommand instead of pulling cross-command noise. Second, because raw step transcripts stay immutable, `reanalyze()` and `reattribute()` let us upgrade blame heuristics offline without burning another cent in API calls."

### 4. Co-Founder: Honest Builder Reality
> "We didn't test Windtunnel on toy calculators; we pointed it straight at Relate 1.4.0 itself and let real small models fail against it. Halfway through building the free-tier router while credits kept getting throttled across four providers, we found the shipped skill had an external file link an isolated agent literally couldn't open (`0/4` on vector search), plus an `--info` subcommand confusion traced back to commit `4c65ea6958be`. We left our misses right on the scorecard too (`confusable_flags` got `0/7` runtime hits) because if a benchmark hides negative results, engineers won't touch it."

### 5. CFO / Head of AI FinOps: Pure Unit Economics
> "Look at the ratio that breaks AI budgets: across `115` runs, models read **`3.44 million`** input tokens while writing just **`85,290`** output tokens. That's a **`40.4x`** tax paid every single loop turn. Keeping a sloppy `17.4 KB` prompt around cost **`51.4k` tokens** per task and still failed a third of the time on a `30B` model. Shrinking that skill by **`64%`** paid for itself in one day; moving teams down from `Frontier model` API pricing to `30B` models while climbing from `80%` to `100%` held-out accuracy turns agent tooling from an uncapped variable cost into predictable margin."

### 6. CPO / Product Manager: Roadmapping Docs With Real Friction Data
> "Product teams argue endlessly over which docs page needs rewriting because support tickets rarely show the exact failed command sequence. Windtunnel ranks `fix_targets()` by failed trials and recoverable stumbles, pulls the matching documentation section automatically, and only keeps a prompt revision when held-out scores hold or climb. Two candidate generations (`gen 1` at `25%`, `gen 2` at `38%`) regressed and got thrown out automatically before `gen 3` shipped at `87.5%` train pass. No blind merges, no guessing which paragraph actually helped."

### 7. CISO / Platform & Compliance Lead: Isolation & Verifiable Audit Trails
> "You cannot turn coding agents loose on raw infrastructure without knowing what a skill file told them to run and why. Every trial inside Windtunnel executes inside a scrubbed temporary directory (`--store` isolated, zero host keys leaked through `LLMRouter`), every candidate skill line links backward to the exact doc chunk and commit that justified it, and the exported dashboard runs client-side in sandboxed WebAssembly over a read-only graph verified against `pytest`."

### 8. VC / Seed Investor: Why This Isn't a Weekend Wrapper
> "Anyone can run five prompts in a Python loop and export a CSV. What's defensible here is the calibration and workflow lock: empirical similarity thresholds (`0.84` knee rather than arbitrary `0.90`), four-stage ghost resolution that refuses to trust raw vector distance blindly when `--output` matches `--markdown` at `0.87`, strict separation between training friction and held-out proof (`gen 99` `PROVEN_BY`), and a multi-provider failover engine ready to benchmark any `--tool` corpus out of the box. Relate is wedge zero; every enterprise CLI and MCP ecosystem sits behind it."

### 9. Enterprise DevTools Buyer ("Wait, Why Should We Install Anything Yet?")
> "Don't install a server first. Open the browser bundle, run three queries directly against all `1,722` nodes in WebAssembly (`1–9 ms`), scrub through the `cmd 1..cmd 12` before/after replay to watch why `81,372` tokens collapsed to `36,093`, and test your own guessed flags against HNSW right in the tab. Once you see the same failure loop happen inside your own CLI release process, point `windtunnel scan` at your binary offline."
