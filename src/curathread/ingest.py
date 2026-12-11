"""Dual-mode (LLM + deterministic) claim extractor and Relate graph updater."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from curathread.db import REPO_ROOT, get_connection, run_query
from curathread.embeddings import embed_text

CORPUS_DIR = REPO_ROOT / "data" / "raw_corpus"

KNOWN_ENTITIES = [
    "CT-101",
    "Novo Nordisk",
    "Eli Lilly",
    "Amgen",
    "Viking Therapeutics",
    "Structure Therapeutics",
    "Zealand Pharma",
    "Roche / Carmot",
    "CuraBio Therapeutics",
    "Orforglipron",
    "Tirzepatide",
    "Semaglutide",
    "MariTide",
    "VK2735",
    "Aleniglipron",
    "Survodutide",
    "CT-996",
]


def list_staged_corpus_files(db_path: str | Path | None = None) -> list[dict[str, str]]:
    """Return staged live-ingestion documents from data/raw_corpus/ with live Relate status."""
    if not CORPUS_DIR.exists():
        return []
    files = sorted(CORPUS_DIR.glob("live_*.txt"))
    results = []
    with get_connection(db_path) as conn:
        for path in files:
            text = path.read_text(encoding="utf-8")
            title_match = re.search(r"^TITLE:\s*(.+)$", text, re.MULTILINE)
            rel_match = re.search(r"^RELATION:\s*(.+)$", text, re.MULTILINE)
            target_match = re.search(r"^TARGET:\s*(.+)$", text, re.MULTILINE)
            source_match = re.search(r"^SOURCE:\s*(.+)$", text, re.MULTILINE)
            date_match = re.search(r"^DATE:\s*(.+)$", text, re.MULTILINE)

            rel_val = rel_match.group(1).strip().upper() if rel_match else ""
            category = "Safety Signal" if rel_val == "CONTRADICTS" else "Phase Update"
            title = title_match.group(1).strip() if title_match else path.stem
            target_entity = target_match.group(1).strip() if target_match else ""
            source_title = source_match.group(1).strip() if source_match else title
            valid_from = date_match.group(1).strip() if date_match else ""

            matches = [
                row.data()
                for row in conn.execute(
                    """
                    MATCH (c:SignalClaim)
                    WHERE toLower(c.source_title) = toLower($source_title)
                      AND c.valid_from = $valid_from
                    OPTIONAL MATCH (c)-[r:CONTRADICTS]-(:SignalClaim)
                    WHERE r.status IS NULL OR r.status = 'OPEN'
                    RETURN c.id AS id, count(r) AS open_conflicts
                    """,
                    {"source_title": source_title, "valid_from": valid_from},
                )
            ]
            if matches and matches[0].get("id"):
                ingest_status = "in_conflict" if (matches[0].get("open_conflicts") or 0) > 0 else "published"
            else:
                ingest_status = "pending"

            results.append(
                {
                    "filename": path.name,
                    "title": title,
                    "category": category,
                    "target_entity": target_entity,
                    "ingest_status": ingest_status,
                    "content": text,
                }
            )
    return results


def _call_gemini_json(prompt: str, api_key: str) -> dict[str, Any] | None:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.5-flash:generateContent?key={api_key}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)
    except Exception:
        return None


def _call_chat_completions_json(
    url: str,
    model: str,
    prompt: str,
    api_key: str | None = None,
) -> dict[str, Any] | None:
    payload = {
        "model": model,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "Extract structured pharma CI claims as JSON."},
            {"role": "user", "content": prompt},
        ],
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["choices"][0]["message"]["content"]
        return json.loads(text)
    except Exception:
        return None


def _llm_extract_claim(
    raw_text: str,
    source_title: str | None,
    source_date: str | None,
) -> dict[str, Any] | None:
    ollama_model = os.environ.get("OLLAMA_MODEL")
    ollama_base_url = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    gemini_key = os.environ.get("GEMINI_API_KEY")
    openai_key = os.environ.get("OPENAI_API_KEY")
    if not ollama_model and not gemini_key and not openai_key:
        return None

    prompt = (
        "Extract a single primary SignalClaim from the pharma competitive intelligence text below. "
        "Return a JSON object with keys: "
        "target_entity (one of: " + ", ".join(KNOWN_ENTITIES) + "), "
        "claim_type (one of: LEADERSHIP, TRIAL_PHASE, EFFICACY, SAFETY, COMMERCIAL, SUPPLY), "
        "statement (concise 1-sentence factual claim), "
        "polarity (one of: Positive, Risk, Mixed, Neutral), "
        "valid_from (YYYY-MM-DD), "
        "relation_hint (one of: SUPERSEDES, CONTRADICTS, CORROBORATES), "
        "dimension (short topic label, e.g. 'GI Tolerability' or 'Phase Progression'), "
        "source_title, source_date.\n\n"
        f"Default source_title: {source_title or 'Live Intelligence Feed'}\n"
        f"Default source_date: {source_date or date.today().isoformat()}\n\n"
        f"Text:\n{raw_text}"
    )

    if ollama_model:
        parsed = _call_chat_completions_json(f"{ollama_base_url}/v1/chat/completions", ollama_model, prompt)
    elif gemini_key:
        parsed = _call_gemini_json(prompt, gemini_key)
    else:
        parsed = _call_chat_completions_json("https://api.openai.com/v1/chat/completions", "gpt-4o-mini", prompt, openai_key)
    if not parsed or not parsed.get("target_entity") or not parsed.get("statement"):
        return None
    parsed.setdefault("source_title", source_title or "Live Intelligence Feed")
    parsed.setdefault("source_date", source_date or date.today().isoformat())
    parsed.setdefault("valid_from", parsed["source_date"])
    parsed.setdefault("claim_type", "TRIAL_PHASE")
    parsed.setdefault("polarity", "Neutral")
    parsed.setdefault("relation_hint", "SUPERSEDES")
    parsed.setdefault("dimension", "Clinical Update")
    parsed["mode"] = "llm"
    return parsed


def _deterministic_extract_claim(
    raw_text: str,
    source_title: str | None,
    source_date: str | None,
) -> dict[str, Any]:
    """Parse structured headers if present, or fall back to deterministic keyword extraction."""
    headers: dict[str, str] = {}
    body_lines: list[str] = []
    for line in raw_text.splitlines():
        m = re.match(r"^(TARGET|CLAIM_TYPE|DATE|POLARITY|RELATION|DIMENSION|SOURCE|TITLE):\s*(.+)$", line.strip())
        if m:
            headers[m.group(1)] = m.group(2).strip()
        elif line.strip():
            body_lines.append(line.strip())

    body = " ".join(body_lines) if body_lines else raw_text.strip()
    target_entity = headers.get("TARGET")
    if not target_entity:
        lower = raw_text.lower()
        for ent in KNOWN_ENTITIES:
            if ent.lower() in lower:
                target_entity = ent
                break
        if not target_entity:
            target_entity = "CT-101"

    lower_body = body.lower()
    claim_type = headers.get("CLAIM_TYPE")
    if not claim_type:
        if any(k in lower_body for k in ("ceo", "chief executive", "appoint", "stepped down", "leadership")):
            claim_type = "LEADERSHIP"
        elif any(k in lower_body for k in ("discontinuation", "nausea", "gi ", "safety", "tolerability", "adverse")):
            claim_type = "SAFETY"
        elif any(k in lower_body for k in ("shortage", "supply", "manufacturing", "capacity")):
            claim_type = "SUPPLY"
        elif any(k in lower_body for k in ("revenue", "sales", "commercial", "payer")):
            claim_type = "COMMERCIAL"
        elif any(k in lower_body for k in ("weight loss", "efficacy", "fibrosis", "endpoint")):
            claim_type = "EFFICACY"
        else:
            claim_type = "TRIAL_PHASE"

    polarity = headers.get("POLARITY")
    if not polarity:
        if any(k in lower_body for k in ("risk", "discontinuation", "dropout", "shortage", "delay", "concern")):
            polarity = "Risk"
        elif any(k in lower_body for k in ("initiated", "advanced", "achieved", "resolved", "positive", "weight loss")):
            polarity = "Positive"
        else:
            polarity = "Neutral"

    relation_hint = headers.get("RELATION")
    if not relation_hint:
        if any(k in lower_body for k in ("contradict", "however", "whereas", "discontinuation", "dropout", "despite")):
            relation_hint = "CONTRADICTS"
        elif any(k in lower_body for k in ("corroborate", "confirm", "consistent with")):
            relation_hint = "CORROBORATES"
        else:
            relation_hint = "SUPERSEDES"

    valid_from = headers.get("DATE") or source_date or date.today().isoformat()
    resolved_source = headers.get("SOURCE") or source_title or headers.get("TITLE") or "Live Ingestion Feed"
    statement = body[:280].rstrip()

    return {
        "target_entity": target_entity,
        "claim_type": claim_type,
        "statement": statement,
        "polarity": polarity,
        "valid_from": valid_from,
        "relation_hint": relation_hint,
        "dimension": headers.get("DIMENSION") or "Cross-Source Signal",
        "source_title": resolved_source,
        "source_date": valid_from,
        "mode": "deterministic",
    }


def extract_claim(
    raw_text: str,
    source_title: str | None = None,
    source_date: str | None = None,
) -> dict[str, Any]:
    """Extract a structured SignalClaim using LLM if configured, else deterministic parser."""
    if llm_result := _llm_extract_claim(raw_text, source_title, source_date):
        return llm_result
    return _deterministic_extract_claim(raw_text, source_title, source_date)


def ingest_document(
    raw_text: str,
    source_title: str | None = None,
    source_date: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Extract a SignalClaim and persist it with SUPERSEDES/CONTRADICTS/CORROBORATES links."""
    if not raw_text or not raw_text.strip():
        raise ValueError("Document text cannot be empty.")

    claim = extract_claim(raw_text, source_title=source_title, source_date=source_date)
    targets = run_query(
        "MATCH (e) WHERE toLower(e.name) = toLower($name) RETURN e.id AS id, e.name AS name LIMIT 1",
        {"name": claim["target_entity"]},
        db_path=db_path,
    )
    if not targets:
        raise ValueError(f"Target entity '{claim['target_entity']}' not found in Relate graph.")

    target_id = targets[0]["id"]
    target_name = targets[0]["name"]

    dup_check = run_query(
        """
        MATCH (c:SignalClaim)-[:ABOUT]->(e {id: $target_id})
        WHERE c.claim_type = $claim_type
          AND toLower(c.source_title) = toLower($source_title)
          AND c.valid_from = $valid_from
        RETURN c.id AS id
        LIMIT 1
        """,
        {
            "target_id": target_id,
            "claim_type": claim["claim_type"],
            "source_title": claim["source_title"],
            "valid_from": claim["valid_from"],
        },
        db_path=db_path,
    )
    if dup_check:
        raise ValueError(
            f"Duplicate update: {target_name} ({claim['claim_type']}) from '{claim['source_title']}' on {claim['valid_from']} is already in the graph."
        )

    # Check existing active claims on the target entity
    active_same_type = run_query(
        """
        MATCH (old:SignalClaim)-[:ABOUT]->(e {id: $target_id})
        WHERE old.claim_type = $claim_type AND NOT ()-[:SUPERSEDES]->(old)
        RETURN old.id AS id, old.statement AS statement
        ORDER BY old.valid_from DESC
        LIMIT 1
        """,
        {"target_id": target_id, "claim_type": claim["claim_type"]},
        db_path=db_path,
    )
    active_any = active_same_type or run_query(
        """
        MATCH (old:SignalClaim)-[:ABOUT]->(e {id: $target_id})
        WHERE NOT ()-[:SUPERSEDES]->(old)
        RETURN old.id AS id, old.statement AS statement
        ORDER BY old.valid_from DESC
        LIMIT 1
        """,
        {"target_id": target_id},
        db_path=db_path,
    )

    uid = uuid.uuid4().hex[:8]
    event_id = f"news_live_{uid}"
    claim_id = f"claim_live_{uid}"
    linked_relation = "NEW_CLAIM"
    linked_to_id: str | None = None

    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE (:NewsEvent {
                id: $id, headline: $headline, date: $date,
                category: $category, source: $source
            })
            """,
            {
                "id": event_id,
                "headline": f"{target_name}: {claim['claim_type']} update",
                "date": claim["source_date"],
                "category": claim["claim_type"],
                "source": claim["source_title"],
            },
        )
        conn.execute(
            """
            CREATE (:SignalClaim {
                id: $id, claim_type: $claim_type, subject_id: $subject_id,
                statement: $statement, polarity: $polarity,
                valid_from: $valid_from, valid_to: '',
                is_current: true, source_title: $source_title, source_date: $source_date,
                embedding: $embedding
            })
            """,
            {
                "id": claim_id,
                "claim_type": claim["claim_type"],
                "subject_id": target_id,
                "statement": claim["statement"],
                "polarity": claim["polarity"],
                "valid_from": claim["valid_from"],
                "source_title": claim["source_title"],
                "source_date": claim["source_date"],
                "embedding": embed_text(claim["statement"]),
            },
        )
        conn.execute(
            "MATCH (n:NewsEvent {id: $nid}), (c:SignalClaim {id: $cid}) CREATE (n)-[:ASSERTS]->(c)",
            {"nid": event_id, "cid": claim_id},
        )
        conn.execute(
            "MATCH (c:SignalClaim {id: $cid}), (e {id: $eid}) CREATE (c)-[:ABOUT]->(e)",
            {"cid": claim_id, "eid": target_id},
        )
        conn.execute(
            "MATCH (n:NewsEvent {id: $nid}), (e {id: $eid}) CREATE (n)-[:MENTIONS]->(e)",
            {"nid": event_id, "eid": target_id},
        )

        rel = claim["relation_hint"]
        if rel == "SUPERSEDES" and active_same_type:
            old_id = active_same_type[0]["id"]
            conn.execute(
                """
                MATCH (old:SignalClaim {id: $old_id}), (new:SignalClaim {id: $new_id})
                SET old.is_current = false, old.valid_to = $valid_to
                CREATE (new)-[:SUPERSEDES {reason: $reason, changed_at: $valid_to}]->(old)
                """,
                {
                    "old_id": old_id,
                    "new_id": claim_id,
                    "valid_to": claim["valid_from"],
                    "reason": f"Live update from {claim['source_title']}",
                },
            )
            linked_relation = "SUPERSEDES"
            linked_to_id = old_id
        elif rel == "CONTRADICTS" and active_any:
            old_id = active_any[0]["id"]
            conn.execute(
                """
                MATCH (new:SignalClaim {id: $new_id}), (old:SignalClaim {id: $old_id})
                CREATE (new)-[:CONTRADICTS {dimension: $dimension, status: 'OPEN'}]->(old)
                """,
                {
                    "new_id": claim_id,
                    "old_id": old_id,
                    "dimension": claim["dimension"],
                },
            )
            linked_relation = "CONTRADICTS"
            linked_to_id = old_id
        elif rel == "CORROBORATES" and active_any:
            old_id = active_any[0]["id"]
            conn.execute(
                """
                MATCH (new:SignalClaim {id: $new_id}), (old:SignalClaim {id: $old_id})
                CREATE (new)-[:CORROBORATES]->(old)
                """,
                {"new_id": claim_id, "old_id": old_id},
            )
            linked_relation = "CORROBORATES"
            linked_to_id = old_id

    return {
        "status": "ingested",
        "mode": claim["mode"],
        "target_entity": target_name,
        "claim_id": claim_id,
        "claim_type": claim["claim_type"],
        "statement": claim["statement"],
        "polarity": claim["polarity"],
        "valid_from": claim["valid_from"],
        "source_title": claim["source_title"],
        "linked_relation": linked_relation,
        "linked_to_claim_id": linked_to_id,
    }
