---
name: relate-graph-builder
description: Technical guide for building CuraThread with Relate by Neo4j (`relate-db`) in Python using `uv`, persistent single-file `.rl` stores, and Cypher 25 temporal (`SUPERSEDES` / `CONTRADICTS` / `CORROBORATES`) patterns.
---

# Relate Graph Builder Skill

Use this skill whenever implementing or modifying `db.py`, `seed.py`, `ingest.py`, `agent.py`, or `tests/` in CuraThread.

## 1. Python Package & Connection (`relate-db`)

- Install via `uv add relate-db` (or include `"relate-db"` in `pyproject.toml`).
- Connect to the persistent single-file store (never `:memory:` in app code):

```python
import relate

db = relate.connect("data/pharma_intel.rl")
```

## 2. Executing Parameterized Cypher Queries

Always pass parameters as a dictionary to `db.execute(query, params)`:

```python
cursor = db.execute(
    "MATCH (d:Drug {is_focal: $focal}) RETURN d.name AS name, d.current_phase AS phase",
    {"focal": True},
)
rows = [row.data() for row in cursor]
```

- `row["col"]` / `row.get("col")`: access projected columns directly.
- `row.data()`: returns plain Python dicts/lists for nodes, relationships, and projections.
- `row.to_dict()`: returns lossless metadata (`id`, `element_id`, `labels`, `properties`).

## 3. Temporal & Epistemic Graph Patterns (Cypher 25)

### A. Latest Truth (Exclude Superseded Claims)
```cypher
MATCH (c:SignalClaim)-[:ABOUT]->(e {name: $name})
WHERE NOT ()-[:SUPERSEDES]->(c)
RETURN c.claim_type AS claim_type, c.statement AS statement, c.valid_from AS valid_from, c.source_title AS source
ORDER BY c.valid_from DESC
```

### B. Full `SUPERSEDES` Evolution Chain
```cypher
MATCH path = (latest:SignalClaim)-[:SUPERSEDES*0..]->(older:SignalClaim)
WHERE (latest)-[:ABOUT]->({name: $name}) AND NOT ()-[:SUPERSEDES]->(latest)
RETURN [n IN nodes(path) | {statement: n.statement, valid_from: n.valid_from, source: n.source_title}] AS timeline
```

### C. Active Contradictions (`CONTRADICTS`)
```cypher
MATCH (a:SignalClaim)-[r:CONTRADICTS]->(b:SignalClaim)
MATCH (a)-[:ABOUT]->(e)
RETURN e.name AS entity, a.statement AS claim_a, a.source_title AS source_a,
       b.statement AS claim_b, b.source_title AS source_b, r.dimension AS dimension
```

### D. Safe Live Update (Supersede Prior Active Claim)
1. Query for an existing active claim on `(entity_id, claim_type)` where `NOT ()-[:SUPERSEDES]->(old)`.
2. Create the new `SignalClaim` node (`is_current: true`) and link `(:SignalClaim)-[:ABOUT]->(entity)`.
3. If `old` exists and the new claim is a state update, set `old.is_current = false` and `old.valid_to = $date`, and create `(new)-[:SUPERSEDES {reason: $reason, changed_at: $date}]->(old)`.
4. If the new claim conflicts with `old` across sources, create `(new)-[:CONTRADICTS {dimension: $dimension}]->(old)`.

### E. Relate Native Vector Index & Hybrid GraphRAG
Relate supports `CREATE VECTOR INDEX` and pre-filtered `SEARCH` directly inside Cypher 25:

```cypher
CREATE VECTOR INDEX claim_embedding
FOR (c:SignalClaim)
ON (c.embedding)
```

Query top-$K$ **current** claims while excluding superseded history in a single query:
```cypher
MATCH (c:SignalClaim)
SEARCH c IN (VECTOR INDEX claim_embedding FOR $vector WHERE c.is_current = true LIMIT $k)
SCORE AS score
MATCH (c)-[:ABOUT]->(e)
RETURN e.name AS entity, c.claim_type AS type, c.statement AS statement,
       c.valid_from AS since, c.source_title AS source, score
```

## 4. `uv` Zero-Friction Packaging

- Keep all dependencies in `pyproject.toml` so `uv run app.py` and `uv run pytest` work on a fresh clone with zero manual `pip install` steps.
- If a Cypher feature behaves unexpectedly in `relate-db`, verify it directly with a small `uv run python -c "..."` check against a temporary `.rl` file before committing queries.
