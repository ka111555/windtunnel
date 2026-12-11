---
name: relate
description: Relate is an embedded openCypher graph database with a single-binary CLI. Use this skill when the user wants to run Cypher queries or manage a local graph database.
version: 1.4.0
---

# Relate CLI

Single binary, no server. Databases: directory, `.rl` file, or `:memory:`.

## Install & Verify

```bash
curl -sSfL https://relatedb.ai/install.sh | bash
relate --version        # always verify first
```

## Core CLI Patterns

```bash
# Explicit form (preferred)
relate query "RETURN 1" --database ./mydata

# Read ontology first (requires opt-in)
RELATE_PREVIEW=ontology relate query "CALL db.ontology.get()" --database ./mydata

# Script from stdin
relate query --database ./db < script.cypher

# Machine output modes
--mode jsonl      # one JSON object per line (best for parsing)
--mode envelope   # {columns, columnTypes, rows, truncated} per result set
--json            # JSON array (compact when piped, --pretty to indent)
--csv / --markdown / --toon / --mode table
```

**Key flags:** `-d/--database PATH`, `--param N=V` (repeatable), `--timeout DURATION` (e.g. `10s`), `--max-rows N` (0 = all), `--namespace NAME`, `-c/--command`.

**Exit codes:** 0 success, 1 runtime, 2 usage, 5 conflict, 6 rejected (syntax/semantic/type), 7 timeout. With `--json`/`--jsonl`, failures print `{"error":{"code","exit_code","kind","message","retryable"}}` on stdout — branch on `code`.

**Pipe safety:** `set -o pipefail`. A capped result exits 0; check `rowCap` in output or stderr warning before treating rows as complete.

## Cypher Essentials

### Read
```cypher
MATCH (n:Person {name: 'Alice'}) RETURN n;
MATCH (a)-[:KNOWS*1..3]->(b) RETURN a, b;
MATCH p = (a)-[:KNOWS]->(b) RETURN nodes(p), length(p);
OPTIONAL MATCH (p)-[:LIVES_IN]->(c) RETURN p, c;
```

### Write
```cypher
CREATE (a:Person {name: 'Alice', age: 30})
MERGE (p:Person {name: $name})
SET p.age = 31, p += {city: 'Berlin'}
REMOVE p.city
MATCH (n:Legacy) DETACH DELETE n
```

### Compose
`WITH`, `UNWIND`, `UNION [ALL]`, `FOREACH`, `LOAD CSV`, `CALL { ... }` subqueries, `EXISTS`/`COUNT`/`COLLECT` subquery expressions, `LET`, `FILTER`, `FINISH`, `NEXT` chains.

### Schema
```cypher
CREATE INDEX idx FOR (n:Person) ON (n.name);
CREATE CONSTRAINT c FOR (p:Person) REQUIRE p.id IS UNIQUE;
SHOW INDEXES; SHOW CONSTRAINTS; SHOW FUNCTIONS;
CALL db.schema.nodeTypeProperties(); CALL db.schema.relTypeProperties();
DROP INDEX idx;  -- silent on success; list first
```

**Parameters:** `$name` via `--param` or Python dict. Every referenced parameter must be supplied — missing fails with `ParameterMissing`, never binds `null`.

---

## Vector Search (Guardrails)

**DO:**
```cypher
-- Create vector index (backtick-quoted config keys required)
CREATE VECTOR INDEX vidx FOR (n:Doc) ON (n.embedding)
OPTIONS {indexConfig: {`vector.dimensions`: 3, `vector.similarity_function`: 'cosine'}};

-- Create vectors with explicit dimension + type
CREATE (d:Doc {id: 'd1', embedding: vector([0.9, 0.1, 0.1], 3, FLOAT32)});

-- Similarity search (returns score in [0,1], 1 = identical direction)
MATCH (d:Doc)
WITH d, vector.similarity.cosine(d.embedding, [0.1, 0.85, 0.2]) AS score
WHERE score > 0.5
RETURN d.id, score ORDER BY score DESC LIMIT 1;
```

**DO NOT:**
- Use `CALL db.index.vector.list()` — does not exist
- Use `SEARCH` clause without a vector index — fails
- Omit `OPTIONS {indexConfig: {...}}` — index creation fails
- Omit backticks on `vector.dimensions` / `vector.similarity_function` — fails
- Create vectors as bare lists `[0.1, 0.2]` — must use `vector(list, dim, FLOAT32)`
- Use `vector.cosine()` or `vector.distance.cosine()` — function is `vector.similarity.cosine()`
- Expect raw cosine (-1 to 1) — scores are rebounded to [0, 1]

---

## Geospatial (Minimal)

```cypher
CREATE POINT INDEX pidx FOR (n:Place) ON (n.location);
CREATE (p:Place {location: point({latitude: 52.5, longitude: 13.4})});
MATCH (p:Place) WHERE distance(p.location, point({latitude: 52.5, longitude: 13.4})) < 1000 RETURN p;
```
Full details: [spatial](references/spatial.md)

---

## Transactions & Safety

```bash
# REPL dot-commands (interactive only)
.begin .commit .rollback .checkpoint .info .timer on|off
```

```cypher
-- Explicit transaction
BEGIN
CREATE (n:Node)
COMMIT
-- or ROLLBACK
```

**Agent rules:**
1. `relate --version` first — trust it over memory
2. `:memory:` only for disposable work
3. New `.rl` per experimental task; copy instead of mutating in place
4. Load ontology via `CALL db.ontology.get()` (needs `RELATE_PREVIEW=ontology`) before generating Cypher from NL; fallback to `SHOW INDEXES`, `CALL db.schema.nodeTypeProperties()`, `MATCH (n) UNWIND labels(n) AS l RETURN DISTINCT l`
5. Always use `$parameters` — never string-interpolate literals
6. Machine parsing: prefer `--mode jsonl` or `--mode envelope`; piped stdout defaults to `toon` in agent mode
7. `.checkpoint` before large destructive ops; wrap in `.begin`/`.commit`
8. Always `LIMIT` results — never dump unbounded
9. Retry only write conflicts (exit 5); everything else fails loudly
10. Bolt server (`relate serve --bolt PORT`) binds `127.0.0.1` unless authenticating proxy in front

---

## Focused References (Read Only When Needed)

| Need | Reference |
|------|-----------|
| Vector search: indexes, `SEARCH`, similarity functions | [vector](references/vector.md) |
| Geospatial: points, distance, bounding boxes | [spatial](references/spatial.md) |
| Operations: storage, concurrency, import, schema discovery | [operations](references/operations.md) |
| Safe operation: read-only, limits, backups | [agent-safety](references/agent-safety.md) |
| Pull from Neo4j/Aura | [pull](references/pull.md) |
| Push to Neo4j/Aura | [push](references/push.md) |