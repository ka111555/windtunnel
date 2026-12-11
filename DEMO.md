# Demo script (2 minutes)

A tight screen-share for the submission video. Have the dashboard open (`cd web && python3 -m http.server 8099` -> `http://localhost:8099`) and a terminal ready.

## 0:00 - 0:18 (18s): Overview & live WASM graph
> "AI coding agents waste tokens and fail silently on long manuals. Windtunnel records every command into one Relate graph. On held-out tasks, a 30B model using our 6.2KB compiled skill hits 100% (10/10) at 16.3k tokens, beating a Frontier model on raw docs."

Show the **Overview** workspace as `Relate WASM: live (1,722 nodes)` lights up, switch `--info`, `--output`, and `--env` in Causal Trace Preview, and scroll to the Wilson CI range table (`66.7%` shipped vs `100%` evolved).

## 0:18 - 0:37 (19s): Interactive Blame Graph Explorer
Open **Blame graph** from the left rail. Click `GhostFlag --info`, `info (subcommand)`, and upstream `Commit 4c65ea6958be` (`Michael Hunger`), then switch to **Skill patch provenance**.
> "In Blame Graph, clicking any node queries Relate WebAssembly directly in milliseconds, tracing `--info` through `options.rs` to Michael Hunger's commit and linking `gen 3` patches across 20 held-out passes via `PROVEN_BY`."

## 0:37 - 0:55 (18s): Cypher Studio & Dark Mode
Open **Cypher studio**, click presets (`Held-out pass rate (gen 99)`, `Patch provenance targets`, `Failing steps & exits`), and toggle **Dark mode** (`1–9 ms` in browser).

## 0:55 - 1:13 (18s): Side-by-Side CLI Flight Debugger (`L3-vector-cities`)
Open **Flight replay**. Click **Failures only**, then **Step through** -> **Auto play** across `shipped_skill` (`81,372` tokens, **FAIL**) vs `evolved_skill` (`36,093` tokens, **PASS** in 9 steps).

## 1:13 - 1:32 (19s): Traps & Live Ghost Vector Search
Open **Traps & vectors**. Show `convention_gap` (`4/7` = `57.1%` overall, `1/2` = `50%` out-of-sample `gen 78`) vs `confusable_flags` (`0/7`), then click `--output-format` (`--markdown cosine 0.8541`) and `--db` (`--database`) live in browser `bge-small` + Relate WASM `flag_vec`.

## 1:32 - 1:50 (18s): CLI Reproducibility & Close
Run offline CLI checks in terminal (`pytest`, `windtunnel check`, `windtunnel query`).
> "Measure, trace, compile: agent experience as an engineering discipline, on Relate."

---

### Terminal B-roll (optional, if showing the CLI)
```bash
relate --database data/windtunnel.rl --read-only --mode table \
  "MATCH (t:Trial {generation:99}) RETURN t.model, t.arm,
     round(avg(CASE WHEN t.passed THEN 1.0 ELSE 0.0 END),2) AS pass,
     round(avg(t.tokens_total)) AS tokens ORDER BY pass DESC"
```
Shows the same held-out report card straight from [`data/windtunnel.rl`](data/windtunnel.rl).
