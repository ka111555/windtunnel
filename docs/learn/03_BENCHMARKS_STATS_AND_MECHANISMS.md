# 03. Benchmarks, Cohorts & Why `gen 1`/`gen 2` Failed

> **Empirical Headline:** Windtunnel does not guess that smaller skills help. Across **`115` logged trials (`663` CLI steps, `3,527,981` total tokens)**, **`97.6%` (`3,442,691`)** of all tokens spent were *input tokens*. Because a `SKILL.md` system prompt is resent on every single tool turn, Relate's shipped **`17.4 KB`** manual acts as a catastrophic token multiplier (`51.4k` tok/task on 30B) while still hiding vector syntax behind an unreachable external file link (`references/vector.md`), causing **both `30B` and `Frontier model` models to fail `0/4` (`0%`) on held-out `L3-vector-cities`**.

---

## 1. All 5 Recorded Trial Cohorts in `data/windtunnel.rl`

| Cohort (`generation`) | Split | Purpose | Models & Arms Tested | Trials (`Passed`) | Steps |
| :---: | :--- | :--- | :--- | :---: | :---: |
| **`gen 3`** | `train` | Accepted winning round of skill evolution | `nemotron-lightning` (`30B`) on `evolved_skill` (`2` seeds x `4` train tasks) | **`8` (`7`)** (`87.5%`) | `46` |
| **`gen 55`** | `heldout` | Timestamped live-streaming transcripts (`flights/*.json`) | `nemotron-lightning` (`shipped_skill` vs `evolved_skill` on `L3-vector-cities`) | **`2` (`1`)** | `21` |
| **`gen 77`** | `heldout` | Weak-model stumble pass (`nemotron-bolt 4B`) | `nemotron-bolt` (`4B`) across `raw_docs` & `shipped_skill` (`1` seed x `5` tasks) | **`10` (`3`)** | `43` |
| **`gen 78`** | `both` | Out-of-sample trap prediction validation (flown after `--info` trap written) | `nemotron-lightning` (`30B`) + `nemotron-bolt` (`4B`) across `raw_docs` & `shipped_skill` | **`36` (`15`)** | `228` |
| **`gen 99`** | `heldout` | **Official Held-Out Proof Matrix (`PROVE_GEN = 99`)** | `nemotron-ultra` (`Frontier model`) + `nemotron-lightning` (`30B`) x `3` arms x `2` seeds | **`59` (`49`)** | `325` |
| **Total** | — | Single unified Relate store (`1,722` nodes, `5,257` rels) | **`73` Failures** (`40` gate, `21` error loop, `7` ghost, `4` retry spiral, `1` timeout) | **`115` (`75`)** | **`663`** |

*(Note: Candidate `Trial` nodes from `gen 0`, `gen 1`, and `gen 2` were wiped between training rounds by `reset_flight()` in `compiler.py`, while their `Generation` aggregate nodes and evolved `SkillLine` nodes remain committed in `data/windtunnel.rl` for lineage inspection.)*

---

## 2. Held-Out Matrix (`generation = 99`) — Complete Table & CI Math

Confidence intervals in `graph/export.py` use the two-sided **Wilson score interval (`z = 1.96`, 95%)** rather than naive Wald (`p +/- 1.96*sqrt(p(1-p)/n)`), because Wald collapses to `[1.0, 1.0]` when `k/n = 10/10`:

```python
d = 1 + z*z/n
center = (p + z*z/(2*n)) / d
half = z * ((p*(1-p)/n + z*z/(4*n*n)) ** 0.5) / d
```

| Model | Arm | Passed / `n` | Pass Rate | `95%` Wilson CI | Avg Tokens | Avg Steps | Where It Failed (Task Breakdown) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **`nemotron-lightning` (`30B`)** | **`evolved_skill`** | **`10/10`** | **`100%`** | `[72.2%, 100%]` | **`16,315`** | `4.5` | Clean sweep across all 5 held-out tasks |
| **`nemotron-ultra` (`Frontier model`)** | **`evolved_skill`** | **`10/10`** | **`100%`** | `[72.2%, 100%]` | **`13,779`** | `4.1` | Clean sweep across all 5 held-out tasks |
| `nemotron-ultra` (`Frontier model`) | `raw_docs` | `8/10` | `80%` | `[49.0%, 94.3%]` | `18,880` | `4.3` | **`0/2` on `L3-vector-cities`** (`45.5k` avg tok) |
| `nemotron-ultra` (`Frontier model`) | `shipped_skill` | `8/10` | `80%` | `[49.0%, 94.3%]` | `39,122` | `5.6` | **`0/2` on `L3-vector-cities`** (`75.8k` avg tok) |
| `nemotron-lightning` (`30B`) | `raw_docs` | `7/10` | `70%` | `[39.7%, 89.2%]` | `32,913` | `7.2` | `0/2` `L3-vector-cities`, `1/2` `L2-depends-on` |
| `nemotron-lightning` (`30B`) | `shipped_skill` | `6/9` * | `66.7%` | `[35.4%, 87.9%]` | `51,437` | `7.6` | `0/2` `L3-vector-cities`, `1/2` `L2-depends-on` (`1/1` `L2-top-contributor`) |

> \* Why `n = 9` instead of `10` on `nemotron-lightning/shipped_skill`: On `relate/L2-top-contributor`, only `1` trial completed cleanly in `gen 99` (`53,598` tok, PASS); the second seed raised a trial-level runtime exception caught in `fly.py` and was never padded or fabricated (`6/9 = 66.7%` reported directly).

---

## 3. Forensic Autopsy: Why Shipped Skill Failed & Why `gen 1`/`gen 2` Regressed

### Case Study A: `relate/L3-vector-cities` (`shipped` `81,372` tok FAIL vs `evolved` `36,093` tok PASS)
Inspecting the exact transcripts in `web/data/flights/` + `corpus/relate/skill/SKILL.md` reveals **why even the `Frontier model` frontier model got `0/4` without the evolved skill**:
1. **The Indirection Trap in Shipped `SKILL.md` (line 24):** `corpus/relate/skill/SKILL.md` spends its opening `330` lines (`17,493` bytes) listing installation scripts for PowerShell/Rust, Neo4j `pull`/`push`, git-to-graph, and 8 client SDK tables (C, .NET, Java, Go, WASM, Swift, Node, Python), while delegating vector search to **`references/vector.md`** ([frozen copy](../../corpus/relate/skill/references/vector.md)) — an external file unreachable inside a pure `bash` sandbox!
2. **Exit-6 Syntax & Silent Bare-List Spiral (`shipped_skill`, 12 steps, 81.4k tok FAIL):**
   - Step 2 created `City` nodes with plain lists `[0.9, 0.1, 0.0]` instead of `vector([0.9, 0.1, 0.0], 3, FLOAT32)` (which fails `_gate_vector`'s `valueType(n.coord) STARTS WITH 'VECTOR'` check!).
   - Steps 3, 5, 6, 7, 11, 12 each hit **exit code 6 (`syntax/type error`)**: guessing Neo4j-style `WITH cosine`, invalid inline `SEARCH ... IN VECTOR idx COSINE ...`, `CALL db.indexes()` (`ProcedureNotFound`), and passing a non-boolean float into `WHERE vector.similarity.cosine(...)`. Hit the `12`-turn cap without writing `answer.txt`.
3. **Resilience Under `evolved_skill` (9 steps, 36.1k tok PASS):**
   - `relate.evolved.md` (`6,225` chars) inlined the exact `vector([0.9, 0.1, 0.2], 3, FLOAT32)` constructor, mandatory `` OPTIONS {indexConfig: {`vector.dimensions`: 3, `vector.similarity_function`: 'cosine'}} `` backtick map, and `vector.similarity.cosine(...)` ranking pattern.
   - **Subtle real-world POSIX shell rescue on Steps 3–5:** Even with exact Cypher syntax, Steps 3–4 failed with `/bin/sh: line 1: vector.dimensions: command not found` because `/bin/sh` evaluated `` `vector.dimensions` `` inside double quotes `"..."` as shell backtick command substitution! On Step 5, the model immediately recovered using `cat > /tmp/init.cypher << 'EOF'` + stdin redirection `< /tmp/init.cypher`, then verified `FLOAT32` storage and wrote `Paris` to `answer.txt`.

### Case Study B: Evolution Forensics (`gen 0 -> gen 1 -> gen 2 -> gen 3`)

Inspecting [`data/skills/relate.gen1.md`](../../data/skills/relate.gen1.md), [`relate.gen2.md`](../../data/skills/relate.gen2.md), and [`relate.evolved.md`](../../data/skills/relate.evolved.md) explains why the strict acceptance gate (`best_skill` rollback) saved the run:

| Generation | Size | Train Pass | Train Avg Tokens | Verdict | Exact Technical Cause Verified in Skill Artifacts |
| :---: | :---: | :---: | :---: | :---: | :--- |
| **`gen 0`** | `17,417` chars (`63` lines) | `50.0%` | `59,577.4` | **ACCEPTED** (baseline) | Full shipped `SKILL.md`: massive token tax (`59.6k`), vector recipes missing inline (`references/vector.md` link). |
| **`gen 1`** | `5,724` chars (`46` lines) | `25.0%` | `33,810.8` | **REJECTED** | Over-aggressive compression dropped essential CLI recipes while injecting brittle heuristics like `WHERE score > 0.5` (line 92) and keeping dead reference links (lines 151–156). Pass collapsed to `25%`. |
| **`gen 2`** | `5,921` chars (`59` lines) | `37.5%` | `43,010.5` | **REJECTED** | Regressed further because line 91 **hallucinated Neo4j's legacy `CALL db.index.vector.queryNodes(...)` procedure**, which does not exist in Relate 1.4.0! Discarded cleanly; compiler reset to `best_skill` (`gen 0`). |
| **`gen 3`** | **`6,225` chars (`66` lines)** | **`87.5%`** | **`22,032.5`** | **ACCEPTED** | Rebuilt from `gen 0`: stripped all 8 client SDKs & install bloat, purged invalid procedures, inlined exact `DO` / `DO NOT` table (`CREATE DATABASE`, `relate clone`, `vector(...)`, `indexConfig`), `-63%` train tokens, `+37.5` pts pass! |

---

## 4. Negative Results & Limitations (`FAILURES.md` Honesty)

1. **`confusable_flags` (`0/7` hits) vs `convention_gap` (`4/7 = 57.1%` overall, `1/2 = 50%` out-of-sample `gen 78`):** Agents never confused two existing flags on the same Relate subcommand (`--pretty ~ --json`). Every real ghost flag came from importing **external Unix conventions** onto Relate's entry points (`--info` x`4`, `--output` x`2`, `--env` x`1`), proving cross-tool prior interference dominates same-tool flag similarity on clean CLIs.
2. **4B Model Capability Floor (`nemotron-bolt`):** Below ~`30B` capacity, better skills cannot cure instruction-following blindness — `nemotron-bolt` repeatedly entered `error_loop` (3+ identical failing exits) and hallucinated `--output` across trials, so it is scoped solely to the `gen 77` stumble generator.
3. **Sample Size & Unfinished Surfaces:** `n = 9–10` per held-out cell gives wide CIs (so gains are strongly directional across all comparisons, not narrow `p < 0.01` separations), `mcp_arm.py` remains intentionally unimplemented for file-writing parity tasks, and GitHub commit provenance is file-level (`LAST_CHANGED_IN`) rather than line-level due to the unauthenticated `60 req/hr` API limit.
