---
name: relate
description: Relate is an embedded openCypher graph database with a single-binary CLI. Use this skill when the user wants to run Cypher queries, manage a local graph database, or embed it from Python.
version: 1.4.0
---

# Relate CLI

Single binary, no server, no config. Databases are a local directory, a single `.rl` file, or `:memory:`.

## Install & Verify

```bash
curl -sSfL https://relatedb.ai/install.sh | bash
relate --version        # always verify first
```

Windows (PowerShell):
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://relatedb.ai/install.ps1 | iex"
```

## CLI Essentials

```
relate query "STATEMENT" --database PATH
relate query --database PATH < script.cypher
```

- `-d` / `--database` = store path (dir, `.rl`, or `:memory:`; default `:memory:`)
- `--mode jsonl` = one JSON object per line (best for parsing)
- `--mode envelope` = `{columns, columnTypes, rows, truncated}` per result set
- `--param N=V` = repeatable parameters (use `$name` in Cypher)
- `--timeout DURATION` = per-statement bound (e.g. `10s`, `500ms`); exit 7 on timeout
- `--max-rows N` = cap rows printed (default 100 under agent harness; 0 = all)
- `RELATE_PREVIEW=ontology` = enable `CALL db.ontology.get()` (required)
- `--namespace system` = for `SHOW DATABASES`, admin commands
- Exit codes: 0 ok, 1 runtime, 2 usage, 5 conflict, 6 rejected (syntax/semantic/type), 7 timeout
- With `--json`/`--jsonl`, failures print `{"error":{"code","exit_code","kind","message","retryable"}}` on stdout — branch on `code`

**Do NOT** pipe to `head`/`tail` without `set -o pipefail` — the pipe hides the exit code. Use `--max-rows` or `LIMIT` instead.

## Create a Graph (Single Statement)

```bash
cat > seed.cypher <<'EOF'
CREATE (ada:Person {name: 'Ada', role: 'engineer'}),
       (grace:Person {name: 'Grace', role: 'engineer'}),
       (noor:Person {name: 'Noor', role: 'maintainer'}),
       (relate:Project {name: 'relate', language: 'Rust'}),
       (tck:Project {name: 'opencypher-tck', language: 'Gherkin'}),
       (ada)-[:WORKS_ON {since: 2024}]->(relate),
       (grace)-[:WORKS_ON {since: 2023}]->(relate),
       (grace)-[:WORKS_ON {since: 2022}]->(tck),
       (noor)-[:MAINTAINS]->(relate),
       (ada)-[:KNOWS]->(grace);
EOF
relate query --database ./graph.rl --mode envelope < seed.cypher
```

**Do NOT** split CREATE across multiple statements — use one `CREATE` with comma-separated patterns.

## Vector Index — Exact Syntax

```cypher
CREATE VECTOR INDEX idx_name
FOR (n:Label) ON (n.property)
OPTIONS {indexConfig: {`vector.dimensions`: 3, `vector.similarity_function`: 'cosine'}};
```

- Backticks required on `vector.dimensions` and `vector.similarity_function`
- `vector.similarity_function`: `'cosine'` or `'euclidean'` (string)
- Dimensions must match the vector length exactly
- Vectors are created with `vector([...], dimensions, FLOAT32)` or `vector([...])` (infers dims)

**Do NOT** use `vector.similarity_fu` (truncated) or omit backticks — causes exit 6.

## Vector Search (SEARCH Clause)

```cypher
MATCH (p:Person)
WHERE p.focus IS NOT NULL
WITH p, vector.similarity.cosine(p.focus, [0.25, 0.95, 0.1]) AS score
ORDER BY score DESC
LIMIT 1
RETURN p.name;
```

Or use `SEARCH` (requires vector index):
```cypher
CALL db.index.vector.queryNodes('idx_name', 1, [0.25, 0.95, 0.1])
YIELD node, score
RETURN node.name, score;
```

- `vector.similarity.cosine` returns `[0, 1]` (1 = identical, 0.5 = orthogonal) — **not raw cosine**

## Read Ontology First (for NL→Cypher)

```bash
RELATE_PREVIEW=ontology relate query "CALL db.ontology.get()" --database ./graph.rl --mode jsonl
```

- Returns YAML document or `null` (none set)
- Without `RELATE_PREVIEW=ontology` → fails with "preview feature 'ontology' is not enabled"
- Fallback if null/error: `SHOW INDEXES`, `SHOW CONSTRAINTS`, `CALL db.schema.nodeTypeProperties()`

## Parameters & Safety

- **Always** use `$params` — never string-interpolate values
- Missing parameter → exit 6 (`ParameterMissing`)
- Snapshot before destructive ops: `.checkpoint` in REPL or `CALL db.checkpoint()`
- Wrap in transaction: `.begin` … `.commit` / `.rollback` (REPL) or `BEGIN`/`COMMIT`/`ROLLBACK` in Cypher
- One writer per database — use `relate serve --bolt PORT` (bind `127.0.0.1`) for multi-client

## Python (Minimal)

```python
import relate
db = relate.connect("./graph.rl")
db.execute("CREATE (p:Person {name: $name})", {"name": "Ada"})
for row in db.execute("MATCH (p:Person) RETURN p.name"):
    print(row["p.name"])
db.close()
```

- `uuid.UUID` → canonical string; `bytes`/`bytearray` → list of ints 0–255
- Points: use `relate.Point(srid, x, y)` or `point($coords)` — dicts are NOT auto-converted
- Rows: `row["col"]`, `row.col_name` (valid identifiers), `.data()`, `.keys()`, `.get()`
- Cursor: `.single()`, `.peek()`, `.fetch(n)`, `.to_df()` (needs `relate-db[pandas]`), `.to_arrow()` (needs `relate-db[arrow]`)

## Agent Rules (Condensed)

1. `relate --version` first — trust it over memory
2. `:memory:` only for throwaway work
3. New `.rl` per task (`./task-<slug>.rl`); copy don't mutate in place
4. Load ontology (`RELATE_PREVIEW=ontology`) before NL→Cypher; fallback to schema discovery
5. `$parameters` for all values
6. Machine parsing: `--mode jsonl` (one JSON/line) or `--mode envelope`
7. Checkpoint + transaction for destructive ops
8. `LIMIT` / `SKIP` — never dump unbounded
9. Retry only write conflicts (exit 5); else fail loud
10. Bolt only on `127.0.0.1` unless authenticated proxy

## Gotchas

- **Pipe hides failure** — `relate ... | head` exits with `head`'s code. Use `set -o pipefail` or `--max-rows`/`LIMIT`.
- **Capped result still exits 0** — read `rowCap` (stderr warning or JSON `rowCap` field) before assuming complete.
- **Destructive DDL is silent** — `DROP INDEX`/`DROP CONSTRAINT` print nothing; list first.
- **Vector similarity rebounded** — `cosine` returns `[0,1]`, not `[-1,1]`.