# What didn't work

Honest negative results. A tool that measures Agent Experience should hold itself to the same standard, so here is what broke, underdelivered, or surprised us.

## Same-command confusable flags missed 100% of ghosts; convention gaps caught 57.1%

Two different static detectors behave very differently on Relate:

- **`confusable_flags` (`7` pairs, cosine >= 0.84):** Flagged same-command near-duplicates such as `[query] --pretty ~ --json` (`0.886`) and `[serve] --query-timeout-max-secs ~ --query-timeout-secs` (`0.883`). This detector had **`0%` (`0/7`) hit rate** against real trial failures (`0` traps hit, `0` failures predicted). Agents did not mix up two real flags on the same subcommand.
- **`convention_gap` (`1` trap: `--info`):** Compares GNU long options (`corpus/_conventions/gnu_long_options.txt`) against Relate's subcommands and entry flags. Because `info` is a subcommand (`relate info ...`) rather than a global flag, the detector predicted `--info` before trials ran. That prediction achieved **`4/7` (`57.1%`) overall failure recall** (`1/8` = `12.5%` trap precision across all `8` traps) and **`1/2` (`50.0%`) out-of-sample recall** in `gen 78` trials flown after the trap was written (`scorecard` and `scorecard_out_of_sample` in `web/data/report.json`).

The ghost flags agents actually invented were cross-command imports from other CLIs (`--info` on `(global)` in `4` trials, `--output` on `query` in `2` trials, `--env` on `query` in `1` trial). Same-command cosine similarity still adds no predictive signal on a clean surface like Relate, and both numbers are kept and reported rather than tuning thresholds after seeing the flights.

## A 4B model is too weak to benefit from a better skill

`nemotron-3.5-bolt-e4b` (4B) enters `error_loop` retry spirals instead of adapting to CLI stderr output, and invented `--output` on `relate query` across `2` trials. A shorter or clearer skill does not rescue a model that repeats failing commands, so the headline comparison uses `nemotron-lightning` (30B), which acts on guidance. The 4B model is kept only as the `gen 77` stumble pass (`10` trials, `43` steps) that captures ghost flags and retry loops.

## The evolver's first two generations made the skill worse

Generations 1 and 2 over-trimmed: they cut tokens to `33.8k` and `43.0k` (`5,724` and `5,921` chars) but dropped training pass rate to `25%` and `37.5%` (`38%`), below the `50%` (`59.6k` tokens, `17.4 KB` / `17,417` chars) baseline, and were rejected by the accept-only-if-it-wins gate. Only generation 3 both raised training pass rate (`87.5%` / `88%`) and cut tokens (`22.0k`, `6.2 KB` / `6,225` chars, `6,267` bytes on disk). Hill-climbing from the best accepted skill, rather than the latest candidate, kept bad generations from poisoning subsequent rounds.

## Provider rate limits forced a rewrite of the model routing

The first evolve run collapsed under HTTP 429s: Groq's free tier caps throughput at `8k` tokens/minute, and Cloudflare Workers AI throttled under concurrent trials plus a compiler call. High-volume trial traffic moved to NVIDIA NIM (stable at concurrency <= 4), with Cloudflare and Groq kept as failover backends and `max_attempts=14` retries with per-backend sliding windows (`windtunnel/llm/router.py`).

## Running Relate in this sandbox needed a binary patch

The official `relate-linux-amd64` binary requires `glibc >= 2.35` for one symbol (`hypot`), while the sandbox runs `glibc 2.34`. Patching that single ELF version requirement allowed the real Relate 1.4.0 CLI binary to run directly rather than using a substitute. Both the Python client (`relate-db==1.4.0`) and the Relate WebAssembly build needed no patch.

## Relate has few static traps, which weakens the trap-contrast story

Pointed at Relate itself, the static scan finds `8` traps total: `7` confusable flag pairs (`>= 0.84`) and `1` convention-gap trap (`--info`), with `0` undocumented flags, `0` missing examples, `0` undocumented exit codes, and `0` bloated MCP schemas. That is a strong result for Relate, but it leaves the trap list relatively sparse. Running the same scan against a messier tool (such as `duckdb` or a large MCP server) would provide a stronger contrast.

## Small samples

Held-out pass rates come from `n=10` trials per cell (`n=9` for `nemotron-lightning` + `shipped_skill`, across `2` seeds per task). Wilson 95% intervals remain wide (for example `[0.722, 1.0]` for `30B + evolved_skill` vs `[0.49, 0.943]` for `Frontier model + raw_docs`), so these figures are directional and fully reproducible from the committed graph rather than a statistical-significance claim.

## Not yet done

- **MCP arm:** `windtunnel/harness/mcp_arm.py` is scaffolded, while the headline matrix evaluates the three CLI arms (`raw_docs`, `shipped_skill`, `evolved_skill`), leaving a direct CLI-vs-MCP token comparison incomplete.
- **Line-level git blame:** Provenance tracks file-level `LAST_CHANGED_IN` commits (such as `4c65ea6958be` on `surfaces/relate-cli/src/help/options.rs`), bounded by the unauthenticated 60-requests/hour GitHub REST API budget.
