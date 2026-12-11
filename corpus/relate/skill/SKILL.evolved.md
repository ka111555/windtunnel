---
name: relate
description: Relate is an embedded openCypher graph database with a single-binary CLI. Use this skill when the user wants to run Cypher queries, manage a local graph database, or embed it from Python.
version: 1.4.0
---

# Relate CLI Quick Reference

## Installation & Version
```bash
curl -sSfL https://relatedb.ai/install.sh | bash
relate --version        # ALWAYS run first; trust it over memory
```

## Database Basics
- **Store**: directory, `.rl` file, or `:memory:` (ephemeral, vanishes on exit)
- **Default**: `:memory:` — use `.rl` files for persistent work
- **One writer per database** — single-process engine

## CLI Command Patterns
```bash
# Explicit form (preferred)
relate query "STATEMENT" --database ./file.rl

# Path-first form (also works)
relate --database ./file.rl "STATEMENT"

# Script from stdin
relate query --database ./file.rl < script.cypher

# Read-only (safe for concurrent reads)
relate query --database ./file.rl --read-only "STATEMENT"
```

**Key flags:**
- `-d` / `--database PATH` — store path (`.rl` file, dir, or `:memory:`)
- `--mode jsonl` — one JSON object per line (best for parsing)
- `--mode envelope` — `{columns, columnTypes, rows, truncated}` per result set
- `--param N=V` — repeatable, for `$N` parameters
- `--timeout DURATION` — e.g. `10s`, `500ms`; timeout exits code 7
- `--max-rows N` — cap rows per statement (0 = all); capped results still exit 0, check `rowCap` in output
- `--read-only` — open store read-only (allows concurrent readers)

**Exit codes:** 0=success, 1=runtime error, 2=usage error, 5=conflict/locked, 6=rejected (syntax/semantic/type), 7=timeout

**With `--json`/`--jsonl` failures also print:** `{"error":{"code","exit_code","kind","message","retryable"}}` on stdout — branch on `code`.

## Creating a Database & Nodes (Guardrails)

**DO:**
```bash
# Create .rl file by writing to it — no CREATE DATABASE command exists
relate query --database ./graph.rl "
  CREATE (a:Person {name: 'Ada'}),
         (g:Person {name: 'Grace'}),
         (n:Person {name: 'Noor'})
"
```

**DO NOT:**
- Use `:memory:` for persistent tasks
- Run `CREATE DATABASE` — it doesn't exist
- Use `relate clone` — it doesn't exist
- Pipe to `head`/`tail` without `set -o pipefail` — masks exit codes

## Vector Index & Search (Exact Syntax)

**Create index (copy exactly):**
```cypher
CREATE VECTOR INDEX idx_name
FOR (n:Label) ON (n.property)
OPTIONS {indexConfig: {`vector.dimensions`: 3, `vector.similarity_function`: 'cosine'}};
```
- Backticks required on `vector.dimensions` and `vector.similarity_function`
- `indexConfig` map is mandatory
- Dimensions = integer, similarity = `'cosine'` or `'euclidean'`

**Create vectors (exact function signature):**
```cypher
vector([0.9, 0.1, 0.2], 3, FLOAT32)  -- [values], dimensions, type (FLOAT32 only)
```

**Search (SEARCH clause):**
```cypher
MATCH (n:Label)
WHERE n.property IS NOT NULL
WITH n, vector.similarity.cosine(n.property, [0.25, 0.95, 0.1]) AS score
ORDER BY score DESC
LIMIT 1
RETURN n.name
```

## Ontology & Schema Discovery

**Load ontology (requires opt-in):**
```bash
RELATE_PREVIEW=ontology relate query "CALL db.ontology.get()" --database ./file.rl
```
- Returns YAML document or `null` (none set)
- Without `RELATE_PREVIEW=ontology`: fails with "preview feature 'ontology' is not enabled"

**Fallback schema discovery (no opt-in needed):**
```cypher
SHOW INDEXES;
SHOW CONSTRAINTS;
CALL db.schema.nodeTypeProperties();
CALL db.schema.relTypeProperties();
MATCH (n) UNWIND labels(n) AS l RETURN DISTINCT l;
MATCH ()-[r]->() RETURN DISTINCT type(r);
```

## Writing Cypher Safely

**Parameters (always use):**
```bash
relate query --database ./file.rl --param name=Alice "
  MERGE (p:Person {name: $name}) SET p.age = 31
"
```
- Every `$param` must be supplied — missing fails with `ParameterMissing`
- Never string-interpolate literals

**Transactions (REPL only):**
```bash
# In REPL: .begin ... .commit / .rollback
# One-shot: use explicit BEGIN/COMMIT/ROLLBACK statements
```

**Snapshot before destructive ops:**
```bash
relate query --database ./file.rl ".checkpoint"
```

## Output Modes for Agents

| Mode | Use Case |
|------|----------|
| `--mode jsonl` | Line-by-line parsing, one JSON per row |
| `--mode envelope` | Preserves column types, empty results, `rowCap` |
| `--json` | Compact JSON array (piped) or pretty with `--pretty` |
| `--mode toon` | Default for detected agent harnesses (compact table) |

**Critical:** Capped results (`--max-rows` or default 100 in agent mode) **still exit 0**. Check `rowCap` in output or stderr warning before assuming complete.

## Common Failure Patterns to Avoid

| Wrong | Right |
|-------|-------|
| `CREATE DATABASE` | Just write to `--database ./file.rl` |
| `:memory:` for persistent work | `--database ./task.rl` |
| `vector([0.1,0.2])` | `vector([0.1,0.2], 2, FLOAT32)` |
| `OPTIONS {vector.dimensions: 3}` | `OPTIONS {indexConfig: {`vector.dimensions`: 3, `vector.similarity_function`: 'cosine'}}` |
| `relate clone` | Doesn't exist — copy `.rl` file with `cp` |
| `CALL db.create()` | Doesn't exist |
| Piping without `pipefail` | `set -o pipefail` or use `--max-rows`/`LIMIT` |

## Python (Minimal)
```python
import relate
db = relate.connect("./file.rl")  # or ":memory:"
db.execute("CREATE (p:Person {name: $name})", {"name": "Alice"})
for row in db.execute("MATCH (p:Person) RETURN p.name"):
    print(row["p.name"])
db.close()
```
- Parameters: `uuid.UUID`→string, `bytes`→list, tuples→lists, dicts→maps (NOT points — use `relate.Point(srid, x, y)`)
- One writer process per database

## Agent Rules (Condensed)
1. `relate --version` first
2. Use `.rl` files, not `:memory:`, for persistent work
3. New `.rl` per experimental task; copy instead of mutating in place
4. Load ontology (`RELATE_PREVIEW=ontology`) before generating Cypher from NL; fallback to schema discovery
5. `$parameters` for all values
6. Use `--mode jsonl` or `--mode envelope` for parsing; check `rowCap` on capped results
7. `.checkpoint` before large destructive ops; wrap in transactions
8. `LIMIT` every unbounded query
9. Retry only write conflicts (exit 5); everything else fails loudly
10. Never expose Bolt beyond loopback without auth proxy