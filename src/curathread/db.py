"""Relate database connection and parameterized Cypher 25 query helpers."""

from __future__ import annotations

import os
import re
import threading
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterator

import relate

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = REPO_ROOT / "data" / "pharma_intel.rl"

_WRITE_KEYWORDS = re.compile(
    r"\b(CREATE|MERGE|SET|DELETE|DETACH|REMOVE|DROP|ALTER|CALL\s+dbms)\b",
    re.IGNORECASE,
)


def get_db_path(db_path: str | Path | None = None) -> Path:
    """Resolve the persistent single-file Relate store path (never :memory:)."""
    if db_path is not None:
        resolved = Path(db_path)
    elif env_path := os.environ.get("CURATHREAD_DB_PATH"):
        resolved = Path(env_path)
    else:
        resolved = DEFAULT_DB_PATH

    if str(resolved).strip() == ":memory:":
        raise ValueError("CuraThread requires single-file Relate persistence; :memory: is forbidden.")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


_DB_LOCK = threading.RLock()


@contextmanager
def get_connection(db_path: str | Path | None = None) -> Iterator[Any]:
    """Open and close a persistent Relate connection safely across worker threads."""
    path = get_db_path(db_path)
    with _DB_LOCK:
        conn = None
        for attempt in range(5):
            try:
                conn = relate.connect(str(path))
                break
            except Exception as exc:
                if "locked" in str(exc).lower() and attempt < 4:
                    time.sleep(0.05 * (attempt + 1))
                    continue
                raise
        try:
            yield conn
        finally:
            if conn is not None:
                conn.close()


def run_query(
    cypher: str,
    params: dict[str, Any] | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Execute a parameterized Cypher query and return plain Python dicts."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(cypher, params or {})
        return [row.data() for row in cursor]


def run_readonly_cypher(
    cypher: str,
    params: dict[str, Any] | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Execute a user-supplied read-only Cypher query in the playground."""
    cleaned = cypher.strip()
    if not cleaned:
        raise ValueError("Cypher query cannot be empty.")
    # Strip single/double quoted literals before checking for write keywords
    no_strings = re.sub(r"'[^']*'|\"[^\"]*\"", "''", cleaned)
    if match := _WRITE_KEYWORDS.search(no_strings):
        raise ValueError(f"Playground only allows read-only queries (disallowed keyword: {match.group(1).upper()}).")
    return run_query(cleaned, params=params, db_path=db_path)


def get_stats(db_path: str | Path | None = None) -> dict[str, int]:
    """Return graph counts and analyst-friendly summary metrics."""
    nodes = run_query("MATCH (n) RETURN count(n) AS count", db_path=db_path)[0]["count"]
    rels = run_query("MATCH ()-[r]->() RETURN count(r) AS count", db_path=db_path)[0]["count"]
    competitors_tracked = run_query(
        "MATCH (d:Drug {is_focal: false}) RETURN count(d) AS count",
        db_path=db_path,
    )[0]["count"]
    active_claims = run_query(
        "MATCH (c:SignalClaim) WHERE NOT ()-[:SUPERSEDES]->(c) RETURN count(c) AS count",
        db_path=db_path,
    )[0]["count"]
    superseded_claims = run_query(
        "MATCH ()-[:SUPERSEDES]->(c:SignalClaim) RETURN count(DISTINCT c) AS count",
        db_path=db_path,
    )[0]["count"]
    open_contradictions = run_query(
        "MATCH (:SignalClaim)-[r:CONTRADICTS]->(:SignalClaim) WHERE r.status IS NULL OR r.status = 'OPEN' RETURN count(r) AS count",
        db_path=db_path,
    )[0]["count"]
    return {
        "nodes": nodes,
        "relationships": rels,
        "competitors_tracked": competitors_tracked,
        "verified_updates": active_claims,
        "active_claims": active_claims,
        "superseded_claims": superseded_claims,
        "open_contradictions": open_contradictions,
        "contradictions": open_contradictions,
    }


def get_focal_competitive_radar(db_path: str | Path | None = None) -> dict[str, Any]:
    """Rank non-focal drugs by shared MoA, Indication, and RouteOfAdmin with the focal drug."""
    focal_rows = run_query(
        """
        MATCH (f:Drug {is_focal: true})
        OPTIONAL MATCH (c:Company)-[:DEVELOPS]->(f)
        OPTIONAL MATCH (f)-[:HAS_MOA]->(m:MoA)
        OPTIONAL MATCH (f)-[:ADMINISTERED_VIA]->(r:RouteOfAdmin)
        OPTIONAL MATCH (f)-[:TARGETS_INDICATION]->(i:Indication)
        RETURN f.id AS id, f.name AS name, f.modality AS modality,
               f.current_phase AS current_phase, f.status AS status,
               c.name AS sponsor,
               collect(DISTINCT m.name) AS moas,
               collect(DISTINCT r.name) AS routes,
               collect(DISTINCT i.name) AS indications
        """,
        db_path=db_path,
    )
    competitor_rows = run_query(
        """
        MATCH (focal:Drug {is_focal: true})
        MATCH (d:Drug)
        WHERE d.is_focal = false
        OPTIONAL MATCH (comp:Company)-[:DEVELOPS]->(d)
        OPTIONAL MATCH (ceo:Executive)-[lead:LEADS]->(comp)
        WHERE lead.is_current = true AND toLower(ceo.role) CONTAINS 'ceo'
        OPTIONAL MATCH (d)-[:HAS_MOA]->(m:MoA)<-[:HAS_MOA]-(focal)
        OPTIONAL MATCH (d)-[:TARGETS_INDICATION]->(ind:Indication)<-[:TARGETS_INDICATION]-(focal)
        OPTIONAL MATCH (d)-[:ADMINISTERED_VIA]->(roa:RouteOfAdmin)<-[:ADMINISTERED_VIA]-(focal)
        OPTIONAL MATCH (d)-[:HAS_MOA]->(all_m:MoA)
        OPTIONAL MATCH (d)-[:ADMINISTERED_VIA]->(all_r:RouteOfAdmin)
        WITH d, comp, ceo,
             collect(DISTINCT m.name) AS shared_moas,
             collect(DISTINCT ind.name) AS shared_indications,
             collect(DISTINCT roa.name) AS shared_routes,
             collect(DISTINCT all_m.name) AS moas,
             collect(DISTINCT all_r.name) AS routes
        WITH d, comp, ceo, shared_moas, shared_indications, shared_routes, moas, routes,
             (size(shared_moas) * 3 + size(shared_indications) * 2 + size(shared_routes) * 2) AS proximity_score
        RETURN d.id AS id, d.name AS name, d.modality AS modality,
               d.current_phase AS current_phase, d.status AS status,
               comp.name AS sponsor, comp.ticker AS ticker,
               ceo.name AS active_ceo,
               moas, routes,
               shared_moas, shared_indications, shared_routes,
               proximity_score
        ORDER BY proximity_score DESC, d.name ASC
        """,
        db_path=db_path,
    )
    return {
        "focal": focal_rows[0] if focal_rows else None,
        "competitors": competitor_rows,
    }


def get_latest_truth(target_name: str, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return only active (non-superseded) SignalClaims for a target entity."""
    return run_query(
        """
        MATCH (c:SignalClaim)-[:ABOUT]->(target)
        WHERE toLower(target.name) = toLower($target_name)
          AND NOT ()-[:SUPERSEDES]->(c)
        RETURN target.name AS entity,
               c.id AS id,
               c.claim_type AS type,
               c.statement AS statement,
               c.polarity AS polarity,
               c.valid_from AS since,
               c.source_title AS source,
               c.source_date AS source_date
        ORDER BY c.valid_from DESC, c.id DESC
        """,
        {"target_name": target_name},
        db_path=db_path,
    )


def get_supersedes_timeline(target_name: str, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Traverse [:SUPERSEDES*0..] chains for a target entity from latest to oldest."""
    rows = run_query(
        """
        MATCH path = (latest:SignalClaim)-[:SUPERSEDES*0..]->(older:SignalClaim)
        WHERE (latest)-[:ABOUT]->({name: $target_name})
          AND NOT ()-[:SUPERSEDES]->(latest)
          AND NOT (older)-[:SUPERSEDES]->()
        RETURN latest.claim_type AS claim_type,
               [n IN nodes(path) | {
                   id: n.id,
                   statement: n.statement,
                   polarity: n.polarity,
                   valid_from: n.valid_from,
                   valid_to: n.valid_to,
                   is_current: n.is_current,
                   source_title: n.source_title
               }] AS chain
        ORDER BY latest.valid_from DESC
        """,
        {"target_name": target_name},
        db_path=db_path,
    )
    if rows:
        return rows
    # Case-insensitive fallback if exact name casing didn't match
    matched = run_query(
        "MATCH (e) WHERE toLower(e.name) = toLower($target_name) RETURN e.name AS name LIMIT 1",
        {"target_name": target_name},
        db_path=db_path,
    )
    if not matched:
        return []
    exact_name = matched[0]["name"]
    return run_query(
        """
        MATCH path = (latest:SignalClaim)-[:SUPERSEDES*0..]->(older:SignalClaim)
        WHERE (latest)-[:ABOUT]->({name: $target_name})
          AND NOT ()-[:SUPERSEDES]->(latest)
          AND NOT (older)-[:SUPERSEDES]->()
        RETURN latest.claim_type AS claim_type,
               [n IN nodes(path) | {
                   id: n.id,
                   statement: n.statement,
                   polarity: n.polarity,
                   valid_from: n.valid_from,
                   valid_to: n.valid_to,
                   is_current: n.is_current,
                   source_title: n.source_title
               }] AS chain
        ORDER BY latest.valid_from DESC
        """,
        {"target_name": exact_name},
        db_path=db_path,
    )


def get_all_timelines(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return all multi-step SUPERSEDES chains across the graph."""
    return run_query(
        """
        MATCH path = (latest:SignalClaim)-[:SUPERSEDES*1..]->(older:SignalClaim)
        MATCH (latest)-[:ABOUT]->(entity)
        WHERE NOT ()-[:SUPERSEDES]->(latest)
          AND NOT (older)-[:SUPERSEDES]->()
        RETURN entity.name AS entity,
               latest.claim_type AS claim_type,
               [n IN nodes(path) | {
                   id: n.id,
                   statement: n.statement,
                   polarity: n.polarity,
                   valid_from: n.valid_from,
                   valid_to: n.valid_to,
                   is_current: n.is_current,
                   source_title: n.source_title
               }] AS chain
        ORDER BY entity.name ASC, latest.valid_from DESC
        """,
        db_path=db_path,
    )


def get_contradictions(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return open CONTRADICTS pairs awaiting curator review."""
    return run_query(
        """
        MATCH (a:SignalClaim)-[r:CONTRADICTS]->(b:SignalClaim)
        MATCH (a)-[:ABOUT]->(entity)
        WHERE r.status IS NULL OR r.status = 'OPEN'
        RETURN elementId(r) AS conflict_id,
               entity.name AS entity,
               a.id AS claim_a_id,
               a.statement AS claim_a,
               a.source_title AS source_a,
               a.valid_from AS date_a,
               a.polarity AS polarity_a,
               b.id AS claim_b_id,
               b.statement AS claim_b,
               b.source_title AS source_b,
               b.valid_from AS date_b,
               b.polarity AS polarity_b,
               r.dimension AS dimension,
               coalesce(r.status, 'OPEN') AS status
        ORDER BY a.valid_from DESC
        """,
        db_path=db_path,
    )


def get_resolved_contradictions(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return resolved or monitored CONTRADICTS pairs for curator audit history."""
    return run_query(
        """
        MATCH (a:SignalClaim)-[r:CONTRADICTS]->(b:SignalClaim)
        MATCH (a)-[:ABOUT]->(entity)
        WHERE r.status IN ['RESOLVED', 'MONITORING']
        RETURN elementId(r) AS conflict_id,
               entity.name AS entity,
               a.id AS claim_a_id,
               a.statement AS claim_a,
               a.source_title AS source_a,
               a.valid_from AS date_a,
               b.id AS claim_b_id,
               b.statement AS claim_b,
               b.source_title AS source_b,
               b.valid_from AS date_b,
               r.dimension AS dimension,
               r.status AS status,
               r.resolved_by AS resolved_by,
               r.resolved_at AS resolved_at,
               r.resolution_note AS resolution_note
        ORDER BY r.resolved_at DESC, a.valid_from DESC
        """,
        db_path=db_path,
    )


def resolve_contradiction(
    claim_a_id: str,
    claim_b_id: str,
    decision: str,
    note: str = "",
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Persist a Human Curator resolution on a CONTRADICTS edge."""
    if decision not in ("accept_a", "accept_b", "monitoring"):
        raise ValueError("Decision must be 'accept_a', 'accept_b', or 'monitoring'.")

    today = date.today().isoformat()
    clean_note = note.strip() or f"Curator decision: {decision}"

    with get_connection(db_path) as conn:
        existing = [
            r.data()
            for r in conn.execute(
                """
                MATCH (a:SignalClaim {id: $a_id})-[r:CONTRADICTS]->(b:SignalClaim {id: $b_id})
                RETURN elementId(r) AS conflict_id, r.dimension AS dimension
                """,
                {"a_id": claim_a_id, "b_id": claim_b_id},
            )
        ]
        if not existing:
            raise ValueError(f"Contradiction between '{claim_a_id}' and '{claim_b_id}' not found.")

        if decision == "monitoring":
            conn.execute(
                """
                MATCH (a:SignalClaim {id: $a_id})-[r:CONTRADICTS]->(b:SignalClaim {id: $b_id})
                SET r.status = 'MONITORING',
                    r.resolved_by = 'Human Curator',
                    r.resolved_at = $today,
                    r.resolution_note = $note
                """,
                {"a_id": claim_a_id, "b_id": claim_b_id, "today": today, "note": clean_note},
            )
            return {
                "status": "MONITORING",
                "decision": decision,
                "resolved_by": "Human Curator",
                "resolved_at": today,
                "resolution_note": clean_note,
            }

        winner_id = claim_a_id if decision == "accept_a" else claim_b_id
        overridden_id = claim_b_id if decision == "accept_a" else claim_a_id
        reason = f"Curator accepted {'Source A' if decision == 'accept_a' else 'Source B'}: {clean_note}"

        conn.execute(
            """
            MATCH (a:SignalClaim {id: $a_id})-[r:CONTRADICTS]->(b:SignalClaim {id: $b_id})
            SET r.status = 'RESOLVED',
                r.resolved_by = 'Human Curator',
                r.resolved_at = $today,
                r.resolution_note = $note
            """,
            {"a_id": claim_a_id, "b_id": claim_b_id, "today": today, "note": clean_note},
        )
        conn.execute(
            """
            MATCH (w:SignalClaim {id: $winner_id}), (o:SignalClaim {id: $overridden_id})
            SET o.is_current = false, o.valid_to = $today
            CREATE (w)-[:SUPERSEDES {reason: $reason, changed_at: $today}]->(o)
            """,
            {
                "winner_id": winner_id,
                "overridden_id": overridden_id,
                "today": today,
                "reason": reason,
            },
        )
        return {
            "status": "RESOLVED",
            "decision": decision,
            "winner_id": winner_id,
            "overridden_id": overridden_id,
            "resolved_by": "Human Curator",
            "resolved_at": today,
            "resolution_note": clean_note,
        }


def get_corroborations(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return all CORROBORATES pairs with entity and source details."""
    return run_query(
        """
        MATCH (a:SignalClaim)-[:CORROBORATES]->(b:SignalClaim)
        MATCH (a)-[:ABOUT]->(entity)
        RETURN entity.name AS entity,
               a.statement AS claim_a,
               a.source_title AS source_a,
               a.valid_from AS date_a,
               b.statement AS claim_b,
               b.source_title AS source_b,
               b.valid_from AS date_b
        ORDER BY a.valid_from DESC
        """,
        db_path=db_path,
    )


def get_graph_snapshot(db_path: str | Path | None = None) -> dict[str, list[dict[str, Any]]]:
    """Return nodes and edges for interactive Cytoscape.js graph visualization."""
    node_rows = run_query(
        """
        MATCH (n)
        WHERE n:Drug OR n:Company OR n:Executive OR n:MoA OR n:Indication OR n:RouteOfAdmin OR n:ClinicalTrial
        RETURN labels(n)[0] AS label, n.id AS id, n.name AS name,
               n.is_focal AS is_focal, coalesce(n.current_phase, n.phase) AS phase,
               n.ticker AS ticker, n.nct_id AS nct_id, n.modality AS modality
        """,
        db_path=db_path,
    )
    edge_rows = run_query(
        """
        MATCH (a)-[r]->(b)
        WHERE (a:Drug OR a:Company OR a:Executive OR a:MoA OR a:Indication OR a:RouteOfAdmin OR a:ClinicalTrial)
          AND (b:Drug OR b:Company OR b:Executive OR b:MoA OR b:Indication OR b:RouteOfAdmin OR b:ClinicalTrial)
        RETURN a.id AS source, b.id AS target, type(r) AS rel_type, r.is_current AS is_current
        """,
        db_path=db_path,
    )
    return {"nodes": node_rows, "edges": edge_rows}


def get_entity_dossier(entity_name: str, db_path: str | Path | None = None) -> dict[str, Any]:
    """Return entity metadata, 1-hop connected neighbors, latest truth, and SUPERSEDES timeline."""
    entities = run_query(
        """
        MATCH (n)
        WHERE toLower(n.name) = toLower($name)
        RETURN labels(n)[0] AS label, n.id AS id, n.name AS name,
               n.is_focal AS is_focal, coalesce(n.current_phase, n.phase) AS phase,
               n.modality AS modality, n.status AS status,
               n.ticker AS ticker, n.nct_id AS nct_id, n.role AS role,
               n.enrollment AS enrollment, n.readout_date AS readout_date,
               n.primary_endpoint AS primary_endpoint
        LIMIT 1
        """,
        {"name": entity_name},
        db_path=db_path,
    )
    neighbors = run_query(
        """
        MATCH (n)-[r]-(m)
        WHERE toLower(n.name) = toLower($name)
          AND (m:Drug OR m:Company OR m:Executive OR m:MoA OR m:Indication OR m:RouteOfAdmin OR m:ClinicalTrial)
        RETURN DISTINCT m.id AS id, m.name AS name, labels(m)[0] AS label, type(r) AS rel_type
        ORDER BY label ASC, name ASC
        """,
        {"name": entity_name},
        db_path=db_path,
    )
    return {
        "entity": entities[0] if entities else {"name": entity_name, "label": "Entity"},
        "neighbors": neighbors,
        "latest_truth": get_latest_truth(entity_name, db_path=db_path),
        "timeline": get_supersedes_timeline(entity_name, db_path=db_path),
    }


def vector_search_claims(
    query_text: str,
    limit: int = 5,
    current_only: bool = True,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Run Hybrid Vector + Temporal GraphRAG search over SignalClaim embeddings."""
    from curathread.embeddings import embed_text

    query_vec = embed_text(query_text)
    search_k = max(limit * 4, 15) if current_only else limit
    filter_clause = "WHERE c.is_current = true AND NOT ()-[:SUPERSEDES]->(c)" if current_only else ""
    cypher = (
        "MATCH (c:SignalClaim) "
        "SEARCH c IN (VECTOR INDEX claim_embedding FOR $vector LIMIT $k) "
        "SCORE AS score "
        f"{filter_clause} "
        "MATCH (c)-[:ABOUT]->(e) "
        "RETURN e.name AS entity, c.id AS id, c.claim_type AS type, "
        "c.statement AS statement, c.polarity AS polarity, "
        "c.valid_from AS since, c.source_title AS source, score "
        "LIMIT $limit"
    )
    try:
        return run_query(
            cypher,
            {"vector": query_vec, "k": search_k, "limit": limit},
            db_path=db_path,
        )
    except Exception:
        fallback_where = "WHERE c.embedding IS NOT NULL"
        if current_only:
            fallback_where += " AND c.is_current = true AND NOT ()-[:SUPERSEDES]->(c)"
        fallback_cypher = (
            f"MATCH (c:SignalClaim)-[:ABOUT]->(e) {fallback_where} "
            "RETURN e.name AS entity, c.id AS id, c.claim_type AS type, "
            "c.statement AS statement, c.polarity AS polarity, "
            "c.valid_from AS since, c.source_title AS source, "
            "vector.similarity.cosine(c.embedding, $vector) AS score "
            "ORDER BY score DESC LIMIT $limit"
        )
        return run_query(
            fallback_cypher,
            {"vector": query_vec, "limit": limit},
            db_path=db_path,
        )
