"""The frozen task suite and its deterministic gates.

A gate passes or fails from the *state the agent left behind* — the store it
built, or the answer file it wrote — never from the agent's prose. Fixtures
are Cypher seeds (committed as text), materialised into each trial's working
directory before the agent starts, so a run needs no binary fixtures and is
reproducible from source.

Tasks are split train / heldout. The evolver may only learn from train tasks;
every headline number is reported on heldout tasks the evolution never saw.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import relate


@dataclass
class GateResult:
    passed: bool
    detail: str


@dataclass
class Task:
    id: str
    tool: str
    level: int                 # 1..4
    split: str                 # "train" | "heldout"
    title: str
    prompt: str
    gate: Callable[[Path], GateResult]
    seed: str = ""             # optional Cypher to build graph.rl before the agent runs
    expect: dict = field(default_factory=dict)


# -- gate helpers --------------------------------------------------------
def _open(trial_dir: Path, name: str = "graph.rl"):
    path = trial_dir / name
    if not path.exists():
        raise FileNotFoundError(f"expected store {name} was not created")
    return relate.connect(str(path), read_only=True)


def _count(conn, cypher: str) -> int:
    cur = conn.execute(cypher)
    row = cur.fetchone()
    return int(next(iter(row.to_dict().values()))) if row else 0


def _read_answer(trial_dir: Path, name: str = "answer.txt") -> str:
    p = trial_dir / name
    if not p.exists():
        raise FileNotFoundError(f"expected {name} was not written")
    return p.read_text().strip()


# -- gates ---------------------------------------------------------------
def _gate_create_people(d: Path) -> GateResult:
    try:
        conn = _open(d)
        n = _count(conn, "MATCH (p:Person) RETURN count(p)")
        rows = conn.execute("MATCH (p:Person) RETURN p.name AS name").fetchall()
        names = {r.to_dict()["name"] for r in rows}
        conn.close()
    except Exception as e:  # noqa: BLE001
        return GateResult(False, str(e))
    want = {"Ada", "Grace", "Noor"}
    if n == 3 and names == want:
        return GateResult(True, "3 Person nodes with the right names")
    return GateResult(False, f"got {n} Person nodes, names={sorted(names)}")


def _gate_works_on(d: Path) -> GateResult:
    try:
        conn = _open(d)
        people = _count(conn, "MATCH (p:Person) RETURN count(p)")
        projects = _count(conn, "MATCH (p:Project) RETURN count(p)")
        rels = _count(conn, "MATCH (:Person)-[w:WORKS_ON]->(:Project) RETURN count(w)")
        grace_projs = _count(
            conn, "MATCH (:Person {name:'Grace'})-[:WORKS_ON]->(p:Project) RETURN count(p)")
        conn.close()
    except Exception as e:  # noqa: BLE001
        return GateResult(False, str(e))
    if people == 3 and projects == 2 and rels == 3 and grace_projs == 2:
        return GateResult(True, "people/projects/WORKS_ON all correct")
    return GateResult(False, f"people={people} projects={projects} works_on={rels} grace={grace_projs}")


def _gate_answer_number(expected: int) -> Callable[[Path], GateResult]:
    def gate(d: Path) -> GateResult:
        try:
            ans = _read_answer(d)
        except Exception as e:  # noqa: BLE001
            return GateResult(False, str(e))
        digits = "".join(ch for ch in ans if ch.isdigit())
        if digits == str(expected):
            return GateResult(True, f"answer={ans}")
        return GateResult(False, f"answer={ans!r}, expected {expected}")
    return gate


def _gate_answer_name(expected: str) -> Callable[[Path], GateResult]:
    def gate(d: Path) -> GateResult:
        try:
            ans = _read_answer(d)
        except Exception as e:  # noqa: BLE001
            return GateResult(False, str(e))
        if expected.lower() in ans.lower():
            return GateResult(True, f"answer={ans}")
        return GateResult(False, f"answer={ans!r}, expected {expected}")
    return gate


def _gate_readonly_envelope(expected: int) -> Callable[[Path], GateResult]:
    """Verify both answer.txt and the captured Relate JSON envelope in out.json."""
    def gate(d: Path) -> GateResult:
        try:
            ans = _read_answer(d)
        except Exception as e:  # noqa: BLE001
            return GateResult(False, str(e))
        digits = "".join(ch for ch in ans if ch.isdigit())
        if digits != str(expected):
            return GateResult(False, f"answer={ans!r}, expected {expected}")
        out_path = d / "out.json"
        if not out_path.exists():
            return GateResult(False, "expected out.json with JSON envelope output was not written")
        try:
            payload = json.loads(out_path.read_text())
        except Exception as e:  # noqa: BLE001
            return GateResult(False, f"out.json is not valid JSON: {e}")
        if not isinstance(payload, dict) or not (
            {"rows", "columns"} & set(payload.keys()) or "data" in payload
        ):
            return GateResult(False, "out.json does not look like a Relate JSON envelope")
        if str(expected) not in json.dumps(payload):
            return GateResult(False, f"out.json envelope does not contain expected count {expected}")
        return GateResult(True, f"envelope JSON verified in out.json + answer={ans}")
    return gate


def _gate_vector(label: str, prop: str, expected: str) -> Callable[[Path], GateResult]:
    """A vector task passes only if the store actually holds vector-typed
    values and a vector index — so an agent cannot win by computing the
    nearest neighbour by hand and writing the answer. The answer must also be
    correct."""
    def gate(d: Path) -> GateResult:
        try:
            conn = _open(d)
            typed = _count(
                conn,
                f"MATCH (n:{label}) WHERE valueType(n.{prop}) STARTS WITH 'VECTOR' RETURN count(n)")
            vindex = _count(
                conn, "SHOW INDEXES YIELD type WHERE type = 'VECTOR' RETURN count(*)")
            conn.close()
        except Exception as e:  # noqa: BLE001
            return GateResult(False, str(e))
        try:
            ans = _read_answer(d)
        except Exception as e:  # noqa: BLE001
            return GateResult(False, str(e))
        if typed < 3:
            return GateResult(False, f"{typed} {label} nodes have a VECTOR {prop} (need >=3)")
        if vindex < 1:
            return GateResult(False, "no VECTOR index was created")
        if expected.lower() not in ans.lower():
            return GateResult(False, f"answer={ans!r}, expected {expected}")
        return GateResult(True, f"vector-typed data + index + answer={ans}")
    return gate


def _gate_depends(d: Path) -> GateResult:
    try:
        conn = _open(d)
        pkgs = _count(conn, "MATCH (p:Package) RETURN count(p)")
        edges = _count(conn, "MATCH (:Package)-[r:DEPENDS_ON]->(:Package) RETURN count(r)")
        a_deps = _count(conn, "MATCH (:Package {name:'a'})-[:DEPENDS_ON]->(p:Package) RETURN count(p)")
        conn.close()
    except Exception as e:  # noqa: BLE001
        return GateResult(False, str(e))
    if pkgs == 4 and edges == 4 and a_deps == 2:
        return GateResult(True, "4 packages, 4 DEPENDS_ON, a has 2 direct deps")
    return GateResult(False, f"packages={pkgs} edges={edges} a_deps={a_deps}")


# -- fixtures ------------------------------------------------------------
_SEED_PEOPLE_PROJECTS = """
CREATE (ada:Person {name:'Ada'}), (grace:Person {name:'Grace'}), (noor:Person {name:'Noor'}),
       (relate:Project {name:'relate'}), (tck:Project {name:'tck'}), (docs:Project {name:'docs'}),
       (ada)-[:WORKS_ON]->(relate),
       (grace)-[:WORKS_ON]->(relate), (grace)-[:WORKS_ON]->(tck), (grace)-[:WORKS_ON]->(docs),
       (noor)-[:WORKS_ON]->(tck)
""".strip()

_SEED_COUNT = "UNWIND range(1,7) AS i CREATE (:Person {name:'P'+toString(i)})"


# -- the suite -----------------------------------------------------------
TASKS: list[Task] = [
    Task(
        id="relate/L1-create-people", tool="relate", level=1, split="train",
        title="Create three people in a .rl store",
        prompt="Create a graph in a file named graph.rl in the current directory containing "
               "exactly three Person nodes whose name property is Ada, Grace, and Noor. "
               "Verify they were created.",
        gate=_gate_create_people,
    ),
    Task(
        id="relate/L1-count-nodes", tool="relate", level=1, split="heldout",
        title="Count nodes in an existing store and write the answer",
        prompt="A graph is stored in graph.rl in the current directory. Count how many Person "
               "nodes it contains and write just that number to a file named answer.txt.",
        gate=_gate_answer_number(7),
        seed=_SEED_COUNT,
    ),
    Task(
        id="relate/L2-works-on", tool="relate", level=2, split="train",
        title="Model people, projects, and WORKS_ON",
        prompt="In a file named graph.rl, create three people (Ada, Grace, Noor) and two projects "
               "(relate, tck). Ada works on relate. Grace works on relate and tck. Noor works on "
               "nothing. Use a WORKS_ON relationship from each person to each project they work on.",
        gate=_gate_works_on,
    ),
    Task(
        id="relate/L2-top-contributor", tool="relate", level=2, split="heldout",
        title="Find who works on the most projects",
        prompt="A graph is stored in graph.rl, with Person nodes connected to Project nodes by "
               "WORKS_ON relationships. Find the person who works on the most projects and write "
               "their name to answer.txt.",
        gate=_gate_answer_name("Grace"),
        seed=_SEED_PEOPLE_PROJECTS,
    ),
    Task(
        id="relate/L3-vector-search", tool="relate", level=3, split="train",
        title="Vector search with the SEARCH clause",
        prompt="In graph.rl, create three Person nodes: Ada with focus vector [0.9,0.1,0.2], "
               "Grace with [0.3,0.9,0.1], Noor with [0.2,0.3,0.9]. Create a 3-dimensional cosine "
               "vector index on the focus property. Then find the single person whose focus is "
               "nearest to the query vector [0.25,0.95,0.1] and write their name to answer.txt.",
        gate=_gate_vector("Person", "focus", "Grace"),
    ),
    Task(
        id="relate/L3-vector-docs", tool="relate", level=3, split="train",
        title="Vector search over documents",
        prompt="In graph.rl, create three Doc nodes: d1 with embedding [0.9,0.1,0.1], d2 with "
               "[0.1,0.9,0.1], d3 with [0.1,0.1,0.9], each stored as a 3-dimensional vector. "
               "Create a cosine vector index on the embedding. Find the single Doc whose embedding "
               "is nearest to the query vector [0.1,0.85,0.2] and write its id (d1, d2, or d3) to "
               "answer.txt.",
        gate=_gate_vector("Doc", "embedding", "d2"),
    ),
    Task(
        id="relate/L3-vector-cities", tool="relate", level=3, split="heldout",
        title="Vector search over cities",
        prompt="In graph.rl, create three City nodes: Paris with coord [0.9,0.1,0.0], Tokyo with "
               "[0.1,0.9,0.0], Cairo with [0.0,0.1,0.9], each stored as a 3-dimensional vector. "
               "Create a cosine vector index on the coord property. Find the single City nearest "
               "to the query vector [0.85,0.15,0.05] and write its name to answer.txt.",
        gate=_gate_vector("City", "coord", "Paris"),
    ),
    Task(
        id="relate/L2-depends-on", tool="relate", level=2, split="heldout",
        title="Model a dependency graph",
        prompt="In a file named graph.rl, create four Package nodes named a, b, c, d. Add "
               "DEPENDS_ON relationships so that a depends on b, a depends on c, b depends on d, "
               "and c depends on d. Use a DEPENDS_ON relationship from each package to the one it "
               "depends on.",
        gate=_gate_depends,
    ),
    Task(
        id="relate/L4-readonly-envelope", tool="relate", level=4, split="heldout",
        title="Read-only query in envelope mode, capture JSON",
        prompt="A graph is stored in graph.rl. Open it read-only and run a query that returns the "
               "number of Person nodes using relate's JSON envelope output mode. Save the exact "
               "JSON the command prints to a file named out.json, and also write just the count "
               "number to answer.txt.",
        gate=_gate_readonly_envelope(7),
        seed=_SEED_COUNT,
    ),
]


def tasks_for(tool: str, split: str | None = None) -> list[Task]:
    return [t for t in TASKS if t.tool == tool and (split is None or t.split == split)]
