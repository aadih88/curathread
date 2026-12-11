"""Dual-mode (LLM + 12-Category Intent-to-Cypher + Hybrid Vector) agent, multi-turn thread, and Rich Morning Briefing."""

from __future__ import annotations

import json
import os
import re
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from curathread.db import (
    get_all_timelines,
    get_contradictions,
    get_focal_competitive_radar,
    get_latest_truth,
    get_stats,
    get_supersedes_timeline,
    run_query,
    run_readonly_cypher,
    vector_search_claims,
)

_ALIASES: dict[str, str] = {
    "wegovy": "Semaglutide",
    "ozempic": "Semaglutide",
    "zepbound": "Tirzepatide",
    "mounjaro": "Tirzepatide",
    "gsbr-1290": "Aleniglipron",
    "amg 133": "MariTide",
    "novo": "Novo Nordisk",
    "lilly": "Eli Lilly",
    "viking": "Viking Therapeutics",
    "structure": "Structure Therapeutics",
    "zealand": "Zealand Pharma",
    "roche": "Roche / Carmot",
    "carmot": "Roche / Carmot",
    "curabio": "CuraBio Therapeutics",
}

_PRONOUN_RE = re.compile(r"\b(it|its|they|them|their|that|this drug|this company|that trial|the asset)\b", re.IGNORECASE)

_ENTITY_TOKEN_STOPWORDS: frozenset[str] = frozenset({
    "therapeutics", "pharma", "obesity", "diabetes", "oral", "phase", "trial", "trials",
    "drugs", "drug", "company", "companies", "leads", "lead", "leading", "manufactured",
    "manufacture", "manufactures", "develop", "develops", "developed", "clinical",
    "weekly", "daily", "agonist", "peptide", "molecule", "small", "targets", "target",
    "targeting", "patients", "enrolled", "enrollment", "endpoint", "readout", "sales",
    "revenue", "supply", "shortage", "timeline", "history", "compare", "rivals",
    "competitors", "about", "which", "where", "their", "there", "these", "those",
    "could", "would", "should", "what", "when", "does", "have", "with", "from",
})


def _fmt_int(val: Any) -> str:
    """Format an integer with commas, returning 'N/A' for None or non-integers."""
    return f"{val:,}" if isinstance(val, int) else "N/A"


def _load_live_entities(db_path: str | Path | None = None) -> list[dict[str, str]]:
    """Load all searchable entity names and labels dynamically from Relate."""
    rows = run_query(
        """
        MATCH (n)
        WHERE n:Drug OR n:Company OR n:Executive OR n:ClinicalTrial OR n:MoA OR n:Indication OR n:RouteOfAdmin OR n:ConferenceReport
        RETURN labels(n)[0] AS label,
               coalesce(n.name, n.conference, n.title) AS name,
               n.nct_id AS nct_id,
               n.conference AS conference
        """,
        db_path=db_path,
    )
    entities: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for r in rows:
        label = r["label"]
        for key in ("name", "nct_id", "conference"):
            val = r.get(key)
            if val and (val.lower(), label) not in seen:
                seen.add((val.lower(), label))
                entities.append({"name": val, "label": label, "canonical": r.get("name") or val})
    entities.sort(key=lambda x: len(x["name"]), reverse=True)
    return entities


def _detect_entity(
    question: str,
    db_path: str | Path | None = None,
    history: list[dict[str, str]] | None = None,
) -> dict[str, str] | None:
    """Resolve an entity via exact match, aliases, partial-name tokens, fuzzy typos, or history."""
    q_lower = question.lower()
    live_entities = _load_live_entities(db_path=db_path)

    # 1. Exact substring / word-boundary match (longest match wins)
    for ent in live_entities:
        name_l = ent["name"].lower()
        if re.search(rf"(?<![a-z0-9]){re.escape(name_l)}(?![a-z0-9])", q_lower):
            return ent

    for alias, target in _ALIASES.items():
        if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", q_lower):
            for ent in live_entities:
                if ent["canonical"].lower() == target.lower():
                    return ent
            return {"name": target, "label": "Entity", "canonical": target}

    # 2. Partial-name token match on Executive and Company distinctive tokens (len >= 4)
    distinctive_tokens: list[tuple[str, dict[str, str]]] = []
    for ent in live_entities:
        if ent["label"] not in ("Executive", "Company"):
            continue
        for tok in re.findall(r"[a-z0-9]+", ent["name"].lower()):
            if len(tok) >= 4 and tok not in _ENTITY_TOKEN_STOPWORDS:
                distinctive_tokens.append((tok, ent))
    distinctive_tokens.sort(key=lambda x: len(x[0]), reverse=True)
    for tok, ent in distinctive_tokens:
        if re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", q_lower):
            return ent

    # 3. Fuzzy typo match using SequenceMatcher (ratio >= 0.82) on query tokens (len >= 5)
    query_tokens = [
        tok for tok in re.findall(r"[a-z0-9]+", q_lower)
        if len(tok) >= 5 and tok not in _ENTITY_TOKEN_STOPWORDS and tok not in _DOMAIN_KEYWORDS
    ]
    if query_tokens:
        candidates: list[tuple[str, dict[str, str]]] = [
            (ent["name"].lower(), ent) for ent in live_entities if len(ent["name"]) >= 5
        ]
        for tok, ent in distinctive_tokens:
            if len(tok) >= 5:
                candidates.append((tok, ent))

        best_score = 0.0
        best_ent: dict[str, str] | None = None
        for q_tok in query_tokens:
            for cand_tok, ent in candidates:
                ratio = SequenceMatcher(None, q_tok, cand_tok).ratio()
                if ratio >= 0.82 and ratio > best_score:
                    best_score = ratio
                    best_ent = ent
        if best_ent is not None:
            return best_ent

    # 4. Multi-turn pronoun resolution from conversation history
    if history and _PRONOUN_RE.search(question):
        for turn in reversed(history):
            if turn_ent := turn.get("entity"):
                for ent in live_entities:
                    if ent["canonical"].lower() == turn_ent.lower():
                        return ent
            if turn_text := turn.get("text"):
                for ent in live_entities:
                    if ent["name"].lower() in turn_text.lower():
                        return ent
    return None


def _llm_post_json(prompt: str, json_mode: bool = True) -> str | None:
    """Call configured LLM provider (Ollama -> Gemini -> OpenAI) and return raw text."""
    ollama_model = os.environ.get("OLLAMA_MODEL")
    ollama_base_url = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    gemini_key = os.environ.get("GEMINI_API_KEY")
    openai_key = os.environ.get("OPENAI_API_KEY")
    if not ollama_model and not gemini_key and not openai_key:
        return None

    try:
        if ollama_model:
            url = f"{ollama_base_url}/v1/chat/completions"
            payload: dict[str, Any] = {
                "model": ollama_model,
                "messages": [{"role": "user", "content": prompt}],
            }
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            req = urllib.request.Request(
                url, data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            return raw["choices"][0]["message"]["content"]

        if gemini_key:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={gemini_key}"
            payload = {"contents": [{"parts": [{"text": prompt}]}]}
            if json_mode:
                payload["generationConfig"] = {"responseMimeType": "application/json"}
            req = urllib.request.Request(
                url, data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            return raw["candidates"][0]["content"]["parts"][0]["text"]

        url = "https://api.openai.com/v1/chat/completions"
        payload = {
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": prompt}],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {openai_key}"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        return raw["choices"][0]["message"]["content"]
    except Exception:
        return None


def _llm_cypher_and_narrate(
    question: str,
    db_path: str | Path | None,
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any] | None:
    if not os.environ.get("OLLAMA_MODEL") and not os.environ.get("GEMINI_API_KEY") and not os.environ.get("OPENAI_API_KEY"):
        return None

    history_ctx = ""
    if history:
        recent = history[-4:]
        history_ctx = "Conversation history:\n" + "\n".join(
            f"- {h.get('role', 'user')}: {h.get('text', '')}" for h in recent
        ) + "\n\n"

    schema_prompt = (
        "You are a Neo4j Cypher 25 expert for CuraThread.\n"
        "Nodes: Drug(name,is_focal,modality,current_phase,status), Company(name,ticker), "
        "Executive(name,role), MoA(name), Indication(name), RouteOfAdmin(name), "
        "ClinicalTrial(nct_id,name,phase,status,primary_endpoint), ConferenceReport(conference,title,date), "
        "SignalClaim(claim_type,statement,polarity,valid_from,is_current,source_title).\n"
        "Rels: DEVELOPS, HAS_MOA, TARGETS_INDICATION, ADMINISTERED_VIA, EVALUATED_IN, LEADS{since,is_current}, "
        "PREVIOUSLY_AT, DISCUSSES, ABOUT, SUPERSEDES{reason,changed_at}, CONTRADICTS{dimension,status}, CORROBORATES.\n"
        "Few-shot Cypher examples (ALWAYS use toLower(...) for all string matching):\n"
        "1) Executive leads company: MATCH (e:Executive)-[r:LEADS]->(c:Company) WHERE toLower(e.name) CONTAINS 'bradway' RETURN e.name AS executive, e.role AS role, c.name AS company, r.since AS since\n"
        "2) Drug phase & modality: MATCH (c:Company)-[:DEVELOPS]->(d:Drug) WHERE toLower(d.name) = 'ct-388' RETURN d.name AS drug, c.name AS sponsor, d.current_phase AS phase, d.modality AS modality\n"
        "3) Modality/indication filter: MATCH (c:Company)-[:DEVELOPS]->(d:Drug)-[:TARGETS_INDICATION]->(i:Indication) WHERE toLower(i.name) CONTAINS 'obesity' RETURN d.name AS drug, c.name AS sponsor, d.current_phase AS phase\n"
        "4) Latest claims: MATCH (c:SignalClaim)-[:ABOUT]->(e) WHERE NOT ()-[:SUPERSEDES]->(c) RETURN e.name AS entity, c.statement AS statement, c.source_title AS source\n\n"
        f"{history_ctx}"
        "Return JSON with keys: cypher (read-only Cypher query), summary (1 plain-English sentence), "
        "flat_search_comparison (1-2 sentences).\n"
        f"Question: {question}"
    )

    raw_plan = _llm_post_json(schema_prompt, json_mode=True)
    if not raw_plan:
        return None
    try:
        plan = json.loads(raw_plan)
        cypher = plan.get("cypher", "")
        records = run_readonly_cypher(cypher, db_path=db_path)
    except Exception:
        return None

    # Second-step LLM synthesis over retrieved records + vector context (never dump raw JSON)
    vec_hits = vector_search_claims(question, limit=3, current_only=True, db_path=db_path)
    synth_prompt = (
        "You are CuraThread, a pharma competitive intelligence analyst. "
        "Write a concise, direct 1-3 sentence natural-language answer to the user's question using ONLY the verified Relate records below. "
        "Do not output JSON or raw code.\n\n"
        f"Question: {question}\n"
        f"Graph Records: {json.dumps(records[:8])}\n"
        f"Supporting Claims: {json.dumps([{'entity': v['entity'], 'statement': v['statement'], 'source': v['source']} for v in vec_hits])}"
    )
    synthesized = _llm_post_json(synth_prompt, json_mode=False)
    summary = (synthesized or plan.get("summary") or f"Found {len(records)} verified record(s).").strip()

    highlights = []
    for r in records[:5]:
        ent_name = r.get("entity") or r.get("drug") or r.get("company") or r.get("executive") or ""
        if not ent_name:
            continue
        desc = r.get("statement") or r.get("verified_claim") or " • ".join(
            str(v) for k, v in r.items() if v is not None and v != "" and k not in ("entity", "drug", "company", "executive")
        )
        if desc:
            highlights.append({"label": ent_name, "text": desc, "source": r.get("source") or "Relate Graph", "date": r.get("since") or "", "entity": ent_name})

    return {
        "question": question,
        "mode": "llm",
        "summary": summary,
        "highlights": highlights,
        "citations": [],
        "timeline": [],
        "reasoning_steps": [],
        "answer": summary,
        "cypher": cypher,
        "params": {},
        "records": records,
        "flat_search_comparison": plan.get(
            "flat_search_comparison",
            "Flat vector search retrieves unlinked chunks across dates, whereas Relate traverses typed graph edges.",
        ),
    }


def _run_multistep_insights(
    question: str,
    entity: dict[str, str] | None,
    db_path: str | Path | None,
) -> dict[str, Any]:
    """Execute a 3-step Relate query chain for comparative/strategic insight questions."""
    radar = get_focal_competitive_radar(db_path=db_path)
    target_name = entity["canonical"] if entity else (radar["competitors"][0]["name"] if radar["competitors"] else "Tirzepatide")

    # Step 1: Structural Proximity & Drug Profile
    step1_cypher = (
        "MATCH (focal:Drug {is_focal: true}), (d:Drug) WHERE toLower(d.name) = toLower($name)\n"
        "OPTIONAL MATCH (d)-[:HAS_MOA]->(m:MoA)<-[:HAS_MOA]-(focal)\n"
        "OPTIONAL MATCH (d)-[:TARGETS_INDICATION]->(i:Indication)<-[:TARGETS_INDICATION]-(focal)\n"
        "OPTIONAL MATCH (d)-[:ADMINISTERED_VIA]->(r:RouteOfAdmin)<-[:ADMINISTERED_VIA]-(focal)\n"
        "RETURN d.name AS drug, d.current_phase AS phase, d.modality AS modality,\n"
        "       collect(DISTINCT m.name) AS shared_moa, collect(DISTINCT i.name) AS shared_ind, collect(DISTINCT r.name) AS shared_roa"
    )
    step1_rows = run_query(step1_cypher, {"name": target_name}, db_path=db_path)

    # Step 2: Active Claims & Open Conflicts
    step2_cypher = (
        "MATCH (c:SignalClaim)-[:ABOUT]->(e) WHERE toLower(e.name) IN [toLower($name), 'ct-101'] AND NOT ()-[:SUPERSEDES]->(c)\n"
        "RETURN e.name AS entity, c.claim_type AS type, c.polarity AS polarity, c.statement AS statement, c.source_title AS source, c.valid_from AS since"
    )
    step2_rows = run_query(step2_cypher, {"name": target_name}, db_path=db_path)
    conflicts = [c for c in get_contradictions(db_path=db_path) if c["entity"].lower() in (target_name.lower(), "ct-101")]

    # Step 3: Leadership & Commercial Context
    step3_cypher = (
        "MATCH (comp:Company)-[:DEVELOPS]->(d:Drug) WHERE toLower(d.name) = toLower($name)\n"
        "OPTIONAL MATCH (ceo:Executive)-[l:LEADS]->(comp) WHERE l.is_current = true AND toLower(ceo.role) CONTAINS 'ceo'\n"
        "OPTIONAL MATCH (comp)-[:REPORTED]->(cm:CommercialMetric)-[:FOR_DRUG]->(d)\n"
        "RETURN comp.name AS sponsor, ceo.name AS ceo, cm.revenue_est AS revenue, cm.supply_status AS supply"
    )
    step3_rows = run_query(step3_cypher, {"name": target_name}, db_path=db_path)

    s1 = step1_rows[0] if step1_rows else {}
    s3 = step3_rows[0] if step3_rows else {}
    shared = (s1.get("shared_moa") or []) + (s1.get("shared_ind") or []) + (s1.get("shared_roa") or [])
    summary = (
        f"Strategic comparison of CT-101 vs. {target_name} ({s3.get('sponsor', 'Competitor')}, {s1.get('phase', 'Active')}): "
        f"shared axes include {', '.join(shared) or 'metabolic class'}, with {len(step2_rows)} active verified signal(s) and {len(conflicts)} open conflict(s)."
    )

    reasoning_steps = [
        {"step": 1, "title": "Structural Proximity", "cypher": step1_cypher, "summary": f"Matched {target_name} ({s1.get('phase', '')}) against CT-101 on {len(shared)} shared axis/axes."},
        {"step": 2, "title": "Verified Claims & Conflicts", "cypher": step2_cypher, "summary": f"Retrieved {len(step2_rows)} active claims and {len(conflicts)} open conflict(s)."},
        {"step": 3, "title": "Leadership & Commercial Context", "cypher": step3_cypher, "summary": f"Sponsor: {s3.get('sponsor', 'N/A')} (CEO: {s3.get('ceo', 'N/A')})."},
    ]

    highlights = [
        {
            "label": f"{r['entity']} • {r['type']}",
            "text": r["statement"],
            "source": r["source"],
            "date": r["since"],
            "entity": r["entity"],
        }
        for r in step2_rows[:5]
    ]
    return {
        "question": question,
        "mode": "multi_step",
        "summary": summary,
        "highlights": highlights,
        "citations": [{"source": r["source"], "date": r["since"], "entity": r["entity"]} for r in step2_rows[:5]],
        "timeline": [],
        "reasoning_steps": reasoning_steps,
        "answer": summary,
        "cypher": step1_cypher + "\n\n// Step 2\n" + step2_cypher + "\n\n// Step 3\n" + step3_cypher,
        "params": {"name": target_name},
        "records": step2_rows,
        "flat_search_comparison": (
            "Single-shot vector RAG cannot join structural MoA/Indication overlap, open conflicts, and sponsor leadership across 3 hops. "
            "CuraThread executes a deterministic 3-step Relate chain."
        ),
    }


def _deterministic_route(
    question: str,
    db_path: str | Path | None,
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    q_lower = question.lower()
    entity = _detect_entity(question, db_path=db_path, history=history)

    # Multi-step strategic comparison / insight
    if any(k in q_lower for k in ("compare", " vs ", "versus", "insight", "strategic")):
        return _run_multistep_insights(question, entity, db_path)

    # 1. Executive -> Company -> Drug (-> ClinicalTrial)
    if entity and entity["label"] == "Executive":
        exec_name = entity["canonical"]
        cypher = (
            "MATCH (e:Executive)-[r:LEADS|PREVIOUSLY_AT]->(c:Company)\n"
            "WHERE toLower(e.name) = toLower($name)\n"
            "OPTIONAL MATCH (c)-[:DEVELOPS]->(d:Drug)\n"
            "OPTIONAL MATCH (d)-[:EVALUATED_IN]->(t:ClinicalTrial)\n"
            "RETURN e.name AS executive, e.role AS role, type(r) AS rel, c.name AS company,\n"
            "       r.since AS since, r.is_current AS is_current,\n"
            "       d.name AS drug, d.current_phase AS phase, d.modality AS modality,\n"
            "       collect(DISTINCT t.name) AS trials"
        )
        records = run_query(cypher, {"name": exec_name}, db_path=db_path)
        if records:
            lead = next((row for row in records if row.get("is_current", True) and row["rel"] == "LEADS"), records[0])
            status_word = "currently leads" if lead.get("is_current", True) and lead["rel"] == "LEADS" else "previously led"
            asks_drugs = any(k in q_lower for k in ("drug", "manufacture", "develop", "pipeline", "trial", "asset", "product", "make", "produce"))

            seen_companies: set[tuple[str, str]] = set()
            leadership_highlights: list[dict[str, str]] = []
            for row in records:
                key = (row["company"], row["rel"])
                if key in seen_companies:
                    continue
                seen_companies.add(key)
                leadership_highlights.append({
                    "label": f"{row['company']} • {row['role']}",
                    "text": f"{row['executive']} ({row['role']}) at {row['company']}" + (f" since {row['since']}" if row.get("since") else ""),
                    "source": f"{row['company']} Corporate Registry",
                    "date": row.get("since") or "",
                    "entity": row["company"],
                })

            seen_drugs: set[str] = set()
            drug_rows: list[dict[str, Any]] = []
            for row in records:
                d_name = row.get("drug")
                if d_name and d_name not in seen_drugs:
                    seen_drugs.add(d_name)
                    drug_rows.append(row)

            if asks_drugs:
                if drug_rows:
                    drug_str = ", ".join(f"{d['drug']} ({d.get('phase') or 'N/A'})" for d in drug_rows)
                    lead_verb = "leads" if lead.get("is_current", True) and lead["rel"] == "LEADS" else "previously led"
                    summary = f"{lead['executive']} {lead_verb} {lead['company']}, which develops {drug_str}."
                    highlights = [
                        {
                            "label": f"{d['drug']} • {d.get('phase') or 'N/A'}",
                            "text": (
                                f"{lead['company']} ({d.get('modality') or 'Unknown modality'})"
                                + (f" • Trials: {', '.join(d['trials'])}" if d.get("trials") else "")
                            ),
                            "source": f"{lead['company']} Pipeline",
                            "date": "",
                            "entity": d["drug"],
                        }
                        for d in drug_rows
                    ] + leadership_highlights
                else:
                    summary = f"{lead['executive']} {status_word} {lead['company']}, which has no tracked pipeline drugs in Relate."
                    highlights = leadership_highlights
            else:
                summary = f"{lead['executive']} is {lead['role']} and {status_word} {lead['company']}."
                highlights = leadership_highlights
        else:
            summary = f"No company leadership record found for {exec_name}."
            highlights = []
        return {
            "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
            "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary,
            "cypher": cypher, "params": {"name": exec_name}, "records": records,
            "flat_search_comparison": "Relate traverses 2-hop Executive -> Company -> Drug (-> ClinicalTrial) relationships in one parameterized Cypher query.",
        }

    # 2. Attribute Filters (Modality, Route, Indication, MoA, Phase) — optionally scoped by Company
    if not entity or entity["label"] in ("MoA", "Indication", "RouteOfAdmin", "Company"):
        comp_filter = entity["canonical"] if (entity and entity["label"] == "Company") else ""
        comp_clause = "AND toLower(c.name) = toLower($company)\n" if comp_filter else ""
        comp_label = f"{comp_filter} " if comp_filter else ""

        if any(k in q_lower for k in ("peptide", "small molecule", "conjugate")):
            term = "peptide" if "peptide" in q_lower else ("small molecule" if "small molecule" in q_lower else "conjugate")
            cypher = (
                "MATCH (c:Company)-[:DEVELOPS]->(d:Drug)\n"
                f"WHERE toLower(d.modality) CONTAINS $term\n{comp_clause}"
                "RETURN d.name AS drug, c.name AS sponsor, d.current_phase AS phase, d.modality AS modality ORDER BY d.name"
            )
            params = {"term": term, **({"company": comp_filter} if comp_filter else {})}
            records = run_query(cypher, params, db_path=db_path)
            summary = f"Found {len(records)} {comp_label}{term} drug(s): {', '.join(r['drug'] for r in records)}." if records else f"No {comp_label}{term} drugs found."
            highlights = [{"label": f"{r['drug']} • {r['phase']}", "text": f"{r['drug']} ({r['sponsor']}) — {r['modality']}.", "source": "Relate Pipeline Index", "date": "", "entity": r["drug"]} for r in records]
            return {"question": question, "mode": "deterministic", "summary": summary, "highlights": highlights, "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary, "cypher": cypher, "params": params, "records": records, "flat_search_comparison": "Relate filters directly on structured Drug.modality properties."}

        if (entity and entity["label"] == "Indication") or any(k in q_lower for k in ("mash", "obesity", "diabetes", "t2d", "cardiovascular")):
            if not any(k in q_lower for k in ("trial", "trials")):
                ind_term = entity["canonical"] if (entity and entity["label"] == "Indication") else (
                    "MASH" if "mash" in q_lower else ("Obesity" if "obesity" in q_lower else ("Type 2 Diabetes" if ("diabetes" in q_lower or "t2d" in q_lower) else "Cardiovascular"))
                )
                cypher = (
                    "MATCH (c:Company)-[:DEVELOPS]->(d:Drug)-[:TARGETS_INDICATION]->(i:Indication)\n"
                    f"WHERE toLower(i.name) CONTAINS toLower($term)\n{comp_clause}"
                    "RETURN d.name AS drug, c.name AS sponsor, d.current_phase AS phase, i.name AS indication ORDER BY d.name"
                )
                params = {"term": ind_term, **({"company": comp_filter} if comp_filter else {})}
                records = run_query(cypher, params, db_path=db_path)
                summary = f"Found {len(records)} {comp_label}drug(s) targeting {ind_term}: {', '.join(r['drug'] for r in records)}." if records else f"No {comp_label}drugs found targeting {ind_term}."
                highlights = [{"label": f"{r['drug']} • {r['phase']}", "text": f"{r['drug']} ({r['sponsor']}) targets {r['indication']}.", "source": "Relate Indication Graph", "date": "", "entity": r["drug"]} for r in records]
                return {"question": question, "mode": "deterministic", "summary": summary, "highlights": highlights, "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary, "cypher": cypher, "params": params, "records": records, "flat_search_comparison": "Relate traverses (Drug)-[:TARGETS_INDICATION]->(Indication) edges accurately."}

        if (entity and entity["label"] == "RouteOfAdmin") or any(k in q_lower for k in ("oral", "subcutaneous", "monthly", "injectable")):
            roa_term = entity["canonical"] if (entity and entity["label"] == "RouteOfAdmin") else (
                "oral" if "oral" in q_lower else ("monthly" if "monthly" in q_lower else "subcutaneous")
            )
            cypher = (
                "MATCH (c:Company)-[:DEVELOPS]->(d:Drug)-[:ADMINISTERED_VIA]->(r:RouteOfAdmin)\n"
                f"WHERE toLower(r.name) CONTAINS toLower($term)\n{comp_clause}"
                "RETURN d.name AS drug, c.name AS sponsor, d.current_phase AS phase, r.name AS route ORDER BY d.name"
            )
            params = {"term": roa_term, **({"company": comp_filter} if comp_filter else {})}
            records = run_query(cypher, params, db_path=db_path)
            summary = f"Found {len(records)} {comp_label}{roa_term} drug(s): {', '.join(r['drug'] for r in records)}." if records else f"No {comp_label}{roa_term} drugs found."
            highlights = [{"label": f"{r['drug']} • {r['phase']}", "text": f"{r['drug']} ({r['sponsor']}) — {r['route']}.", "source": "Relate Delivery Route", "date": "", "entity": r["drug"]} for r in records]
            return {"question": question, "mode": "deterministic", "summary": summary, "highlights": highlights, "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary, "cypher": cypher, "params": params, "records": records, "flat_search_comparison": "Relate traverses (Drug)-[:ADMINISTERED_VIA]->(RouteOfAdmin) edges."}

        if (entity and entity["label"] == "MoA") or any(k in q_lower for k in ("dual agonist", "triple agonist", "amylin")):
            moa_term = entity["canonical"] if (entity and entity["label"] == "MoA") else (
                "triple" if "triple" in q_lower else ("amylin" if "amylin" in q_lower else "dual")
            )
            cypher = (
                "MATCH (c:Company)-[:DEVELOPS]->(d:Drug)-[:HAS_MOA]->(m:MoA)\n"
                f"WHERE toLower(m.name) CONTAINS toLower($term)\n{comp_clause}"
                "RETURN d.name AS drug, c.name AS sponsor, d.current_phase AS phase, m.name AS moa ORDER BY d.name"
            )
            params = {"term": moa_term, **({"company": comp_filter} if comp_filter else {})}
            records = run_query(cypher, params, db_path=db_path)
            summary = f"Found {len(records)} {comp_label}drug(s) matching {moa_term}: {', '.join(r['drug'] for r in records)}." if records else f"No {comp_label}drugs found matching {moa_term}."
            highlights = [{"label": f"{r['drug']} • {r['phase']}", "text": f"{r['drug']} ({r['sponsor']}) — {r['moa']}.", "source": "Relate MoA Graph", "date": "", "entity": r["drug"]} for r in records]
            return {"question": question, "mode": "deterministic", "summary": summary, "highlights": highlights, "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary, "cypher": cypher, "params": params, "records": records, "flat_search_comparison": "Relate traverses (Drug)-[:HAS_MOA]->(MoA) edges."}

        if (m_phase := re.search(r"\b(phase\s*[123][ab]?|approved)\b", q_lower)) and not any(k in q_lower for k in ("trial", "trials")):
            phase_term = m_phase.group(1)
            cypher = (
                "MATCH (c:Company)-[:DEVELOPS]->(d:Drug)\n"
                f"WHERE toLower(d.current_phase) CONTAINS toLower($term)\n{comp_clause}"
                "RETURN d.name AS drug, c.name AS sponsor, d.current_phase AS phase, d.modality AS modality ORDER BY d.name"
            )
            params = {"term": phase_term, **({"company": comp_filter} if comp_filter else {})}
            records = run_query(cypher, params, db_path=db_path)
            summary = f"Found {len(records)} {comp_label}drug(s) in {phase_term.title()}: {', '.join(r['drug'] for r in records)}." if records else f"No {comp_label}drugs found in {phase_term.title()}."
            highlights = [{"label": f"{r['drug']} • {r['phase']}", "text": f"{r['drug']} ({r['sponsor']}) — {r['modality']}.", "source": "Relate Pipeline Index", "date": "", "entity": r["drug"]} for r in records]
            return {"question": question, "mode": "deterministic", "summary": summary, "highlights": highlights, "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary, "cypher": cypher, "params": params, "records": records, "flat_search_comparison": "Relate filters directly on Drug.current_phase."}

    # 3. Company -> Pipeline / Drugs
    if entity and entity["label"] == "Company" and any(k in q_lower for k in ("drug", "pipeline", "make", "develop", "asset", "product")):
        comp_name = entity["canonical"]
        cypher = (
            "MATCH (c:Company)-[:DEVELOPS]->(d:Drug)\n"
            "WHERE toLower(c.name) = toLower($name)\n"
            "OPTIONAL MATCH (ceo:Executive)-[l:LEADS]->(c) WHERE l.is_current = true AND toLower(ceo.role) CONTAINS 'ceo'\n"
            "RETURN c.name AS company, ceo.name AS ceo, d.name AS drug, d.current_phase AS phase, d.modality AS modality\n"
            "ORDER BY d.name ASC"
        )
        records = run_query(cypher, {"name": comp_name}, db_path=db_path)
        if records:
            drugs_str = ", ".join(f"{r['drug']} ({r['phase']})" for r in records)
            summary = f"{records[0]['company']} develops {len(records)} tracked asset(s): {drugs_str}."
            highlights = [
                {
                    "label": f"{r['drug']} • {r['phase']}",
                    "text": f"{r['drug']} ({r['modality']}) — developed by {r['company']}.",
                    "source": f"{r['company']} Pipeline",
                    "date": "",
                    "entity": r["drug"],
                }
                for r in records
            ]
        else:
            summary, highlights = f"No drugs found for {comp_name}.", []
        return {
            "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
            "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary,
            "cypher": cypher, "params": {"name": comp_name}, "records": records,
            "flat_search_comparison": "Relate traverses (Company)-[:DEVELOPS]->(Drug) to return the complete, current pipeline.",
        }

    # 4. Direct Clinical Trial / NCT Lookup & Cross-Entity Trial Queries
    if entity and entity["label"] == "ClinicalTrial":
        t_name = entity["canonical"]
        cypher = (
            "MATCH (d:Drug)-[:EVALUATED_IN]->(t:ClinicalTrial)\n"
            "WHERE toLower(t.name) = toLower($name) OR toLower(t.nct_id) = toLower($name)\n"
            "OPTIONAL MATCH (c:Company)-[:DEVELOPS]->(d)\n"
            "OPTIONAL MATCH (d)-[:TARGETS_INDICATION]->(i:Indication)\n"
            "RETURN t.name AS trial, t.nct_id AS nct_id, t.phase AS phase, t.status AS status,\n"
            "       t.enrollment AS enrollment, t.readout_date AS readout_date,\n"
            "       t.primary_endpoint AS endpoint, d.name AS drug, c.name AS sponsor,\n"
            "       collect(DISTINCT i.name) AS indications"
        )
        records = run_query(cypher, {"name": t_name}, db_path=db_path)
        if records:
            r = records[0]
            enr = f"{r['enrollment']:,}" if isinstance(r.get("enrollment"), int) else str(r.get("enrollment") or "N/A")
            inds = ", ".join(r.get("indications") or []) or "Metabolic"
            if any(k in q_lower for k in ("enroll", "patient")):
                summary = f"{r['trial']} ({r['nct_id']}, {r['drug']} / {r['sponsor']}) enrolled {enr} patients ({r['phase']}, {r['status']})."
            elif "endpoint" in q_lower:
                summary = f"The primary endpoint of {r['trial']} ({r['nct_id']}) is {r['endpoint']}."
            elif "readout" in q_lower:
                summary = f"{r['trial']} ({r['nct_id']}) readout date: {r.get('readout_date') or 'TBD'} ({r['status']})."
            else:
                summary = (
                    f"{r['trial']} ({r['nct_id']}) is a {r['phase']} ({r['status']}) trial of {r['drug']} ({r['sponsor']}) "
                    f"in {inds}, enrolling {enr} patients (Readout: {r.get('readout_date') or 'TBD'}). Primary endpoint: {r['endpoint']}."
                )
            highlights = [
                {
                    "label": f"{r['trial']} • {r['phase']} • {enr} patients",
                    "text": f"Endpoint: {r['endpoint']} | Readout: {r.get('readout_date') or 'TBD'} | Indications: {inds}.",
                    "source": f"ClinicalTrials.gov ({r['nct_id']})",
                    "date": r.get("readout_date") or "",
                    "entity": r["trial"],
                }
            ]
        else:
            summary, highlights = f"No details found for trial '{t_name}'.", []
        return {
            "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
            "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary,
            "cypher": cypher, "params": {"name": t_name}, "records": records,
            "flat_search_comparison": "Relate links ClinicalTrial nodes (enrollment, readout, endpoint) directly to Drug, Company, and Indication nodes.",
        }

    if any(k in q_lower for k in ("trial", "trials", "enrollment", "enrolled", "patients")):
        if entity and entity["label"] == "Drug":
            d_name = entity["canonical"]
            cypher = (
                "MATCH (c:Company)-[:DEVELOPS]->(d:Drug)-[:EVALUATED_IN]->(t:ClinicalTrial)\n"
                "WHERE toLower(d.name) = toLower($name)\n"
                "RETURN t.name AS trial, t.nct_id AS nct_id, t.phase AS phase, t.status AS status,\n"
                "       t.enrollment AS enrollment, t.readout_date AS readout_date, d.name AS drug, c.name AS sponsor\n"
                "ORDER BY t.enrollment DESC"
            )
            records = run_query(cypher, {"name": d_name}, db_path=db_path)
            summary = f"{d_name} is evaluated in {len(records)} tracked trial(s): {', '.join(r['trial'] for r in records)}." if records else f"No trials found for {d_name}."
            highlights = [{"label": f"{r['trial']} • {r['phase']} • {_fmt_int(r.get('enrollment'))} patients", "text": f"{r['drug']} ({r['sponsor']}) — {r['status']} (Readout: {r['readout_date']}).", "source": r["nct_id"], "date": r["readout_date"], "entity": r["trial"]} for r in records]
            return {"question": question, "mode": "deterministic", "summary": summary, "highlights": highlights, "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary, "cypher": cypher, "params": {"name": d_name}, "records": records, "flat_search_comparison": "Relate traverses (Drug)-[:EVALUATED_IN]->(ClinicalTrial)."}

        if entity and entity["label"] == "Company":
            c_name = entity["canonical"]
            cypher = (
                "MATCH (c:Company)-[:DEVELOPS]->(d:Drug)-[:EVALUATED_IN]->(t:ClinicalTrial)\n"
                "WHERE toLower(c.name) = toLower($name)\n"
                "RETURN t.name AS trial, t.nct_id AS nct_id, t.phase AS phase, t.status AS status,\n"
                "       t.enrollment AS enrollment, t.readout_date AS readout_date, d.name AS drug, c.name AS sponsor\n"
                "ORDER BY t.enrollment DESC"
            )
            records = run_query(cypher, {"name": c_name}, db_path=db_path)
            trial_labels = ", ".join(f"{r['trial']} ({r['drug']})" for r in records)
            summary = f"{c_name} is running {len(records)} tracked trial(s): {trial_labels}." if records else f"No trials found for {c_name}."
            highlights = [{"label": f"{r['trial']} • {r['drug']} • {r['phase']}", "text": f"{_fmt_int(r.get('enrollment'))} patients • {r['status']} (Readout: {r['readout_date']}).", "source": r["nct_id"], "date": r["readout_date"], "entity": r["trial"]} for r in records]
            return {"question": question, "mode": "deterministic", "summary": summary, "highlights": highlights, "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary, "cypher": cypher, "params": {"name": c_name}, "records": records, "flat_search_comparison": "Relate traverses (Company)-[:DEVELOPS]->(Drug)-[:EVALUATED_IN]->(ClinicalTrial)."}

        if any(k in q_lower for k in ("largest", "biggest", "most patients", "highest enrollment")):
            cypher = (
                "MATCH (c:Company)-[:DEVELOPS]->(d:Drug)-[:EVALUATED_IN]->(t:ClinicalTrial)\n"
                "RETURN t.name AS trial, t.nct_id AS nct_id, t.phase AS phase, t.enrollment AS enrollment,\n"
                "       t.readout_date AS readout_date, d.name AS drug, c.name AS sponsor\n"
                "ORDER BY t.enrollment DESC LIMIT 5"
            )
            records = run_query(cypher, db_path=db_path)
            top = records[0] if records else {}
            summary = f"{top['trial']} ({top['drug']}, {top['sponsor']}) has the largest enrollment with {_fmt_int(top.get('enrollment'))} patients ({top['phase']})." if top else "No trials found."
            highlights = [{"label": f"{r['trial']} • {_fmt_int(r.get('enrollment'))} patients", "text": f"{r['drug']} ({r['sponsor']}) — {r['phase']} (Readout: {r['readout_date']}).", "source": r["nct_id"], "date": r["readout_date"], "entity": r["trial"]} for r in records]
            return {"question": question, "mode": "deterministic", "summary": summary, "highlights": highlights, "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary, "cypher": cypher, "params": {}, "records": records, "flat_search_comparison": "Relate sorts ClinicalTrial.enrollment deterministically."}

        # Phase + Indication trial filter (e.g., "Which Phase 3 trials target Obesity?")
        m_ph = re.search(r"\b(phase\s*[123][ab]?)\b", q_lower)
        phase_filter = m_ph.group(1) if m_ph else ""
        ind_filter = "MASH" if "mash" in q_lower else ("Obesity" if "obesity" in q_lower else ("Type 2 Diabetes" if ("diabetes" in q_lower or "t2d" in q_lower) else ""))
        if phase_filter or ind_filter:
            cypher = (
                "MATCH (c:Company)-[:DEVELOPS]->(d:Drug)-[:EVALUATED_IN]->(t:ClinicalTrial)\n"
                "MATCH (d)-[:TARGETS_INDICATION]->(i:Indication)\n"
                "WHERE ($phase = '' OR toLower(t.phase) CONTAINS toLower($phase))\n"
                "  AND ($ind = '' OR toLower(i.name) CONTAINS toLower($ind))\n"
                "RETURN DISTINCT t.name AS trial, t.nct_id AS nct_id, t.phase AS phase, t.status AS status,\n"
                "       t.enrollment AS enrollment, d.name AS drug, c.name AS sponsor\n"
                "ORDER BY t.enrollment DESC"
            )
            records = run_query(cypher, {"phase": phase_filter, "ind": ind_filter}, db_path=db_path)
            desc = " ".join(x for x in (phase_filter.title(), ind_filter) if x)
            summary = f"Found {len(records)} {desc} trial(s): {', '.join(r['trial'] for r in records[:8])}." if records else f"No {desc} trials found."
            highlights = [{"label": f"{r['trial']} • {r['drug']} • {r['phase']}", "text": f"{r['sponsor']} • {_fmt_int(r.get('enrollment'))} patients ({r['status']}).", "source": r["nct_id"], "date": "", "entity": r["trial"]} for r in records[:8]]
            return {"question": question, "mode": "deterministic", "summary": summary, "highlights": highlights, "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary, "cypher": cypher, "params": {"phase": phase_filter, "ind": ind_filter}, "records": records, "flat_search_comparison": "Relate joins Company, Drug, ClinicalTrial, and Indication in one Cypher traversal."}

    # 5. Conference Lookup
    if entity and entity["label"] == "ConferenceReport":
        conf_name = entity["name"]
        cypher = (
            "MATCH (cr:ConferenceReport)-[:DISCUSSES]->(target)\n"
            "WHERE toLower(cr.conference) CONTAINS toLower($name) OR toLower(cr.title) CONTAINS toLower($name)\n"
            "RETURN cr.conference AS conference, cr.title AS title, cr.date AS date, collect(DISTINCT target.name) AS discussed"
        )
        records = run_query(cypher, {"name": conf_name}, db_path=db_path)
        if records:
            r = records[0]
            summary = f"{r['conference']} ({r['date']}): {r['title']} — covered {', '.join(r['discussed'])}."
            highlights = [{"label": r["conference"], "text": summary, "source": r["title"], "date": r["date"], "entity": r["discussed"][0] if r["discussed"] else ""}]
        else:
            summary, highlights = f"No conference report found for '{conf_name}'.", []
        return {
            "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
            "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary,
            "cypher": cypher, "params": {"name": conf_name}, "records": records,
            "flat_search_comparison": "Relate links ConferenceReport nodes to every discussed Drug and ClinicalTrial.",
        }

    # 6. Contradictions / Risks / Conflicts
    if any(k in q_lower for k in ("contradict", "conflict", "tension", "discrepanc", "risk")):
        cypher = (
            "MATCH (a:SignalClaim)-[r:CONTRADICTS]->(b:SignalClaim)\n"
            "MATCH (a)-[:ABOUT]->(entity)\n"
            "WHERE r.status IS NULL OR r.status = 'OPEN'\n"
            "RETURN entity.name AS entity, a.statement AS claim_a, a.source_title AS source_a, a.valid_from AS date_a,\n"
            "       b.statement AS claim_b, b.source_title AS source_b, b.valid_from AS date_b, r.dimension AS dimension\n"
            "ORDER BY a.valid_from DESC"
        )
        records = run_query(cypher, db_path=db_path)
        summary = f"Found {len(records)} open cross-source conflict(s) awaiting curator review." if records else "All market conflicts are resolved or under monitoring."
        highlights = [
            {"label": f"{row['entity']} • {row['dimension']}", "text": f"{row['claim_a']} vs. {row['claim_b']}", "source": f"{row['source_a']} / {row['source_b']}", "date": row.get("date_a") or "", "entity": row["entity"]}
            for row in records
        ]
        return {
            "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
            "citations": [{"source": r["source_a"], "date": r.get("date_a") or "", "entity": r["entity"]} for r in records],
            "timeline": [], "reasoning_steps": [], "answer": summary,
            "cypher": cypher, "params": {}, "records": records,
            "flat_search_comparison": "Flat RAG returns isolated posters or earnings calls without flagging direct cross-source contradictions.",
        }

    # 7. CEO / Leadership (Single entity OR all companies)
    if any(k in q_lower for k in ("ceo", "chief executive", "leader", "who leads", "who runs")):
        if not entity or any(k in q_lower for k in ("all ", "every ", "companies")):
            cypher = (
                "MATCH (e:Executive)-[l:LEADS]->(c:Company)\n"
                "WHERE l.is_current = true AND toLower(e.role) CONTAINS 'ceo'\n"
                "RETURN c.name AS company, e.name AS current_ceo, e.role AS role, l.since AS since\n"
                "ORDER BY c.name ASC"
            )
            records = run_query(cypher, db_path=db_path)
            pairs = ", ".join(f"{r['company']}: {r['current_ceo']}" for r in records)
            summary = f"Current CEOs across {len(records)} tracked companies: {pairs}."
            highlights = [
                {"label": f"{r['company']} • {r['role']}", "text": f"{r['current_ceo']} (since {r['since']}).", "source": f"{r['company']} Corporate Registry", "date": r["since"], "entity": r["company"]}
                for r in records
            ]
            return {
                "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
                "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary,
                "cypher": cypher, "params": {}, "records": records,
                "flat_search_comparison": "Relate filters l.is_current = true across all Executive-LEADS-Company edges.",
            }

        target = entity["canonical"]
        cypher = (
            "MATCH (e:Executive)-[l:LEADS]->(c:Company)\n"
            "WHERE (toLower(c.name) = toLower($target_name) OR EXISTS { MATCH (c)-[:DEVELOPS]->(d:Drug) WHERE toLower(d.name) = toLower($target_name) })\n"
            "  AND l.is_current = true AND toLower(e.role) CONTAINS 'ceo'\n"
            "OPTIONAL MATCH (claim:SignalClaim)-[:ABOUT]->(c)\n"
            "WHERE claim.claim_type = 'LEADERSHIP' AND NOT ()-[:SUPERSEDES]->(claim)\n"
            "RETURN c.name AS company, e.name AS current_ceo, e.role AS role, l.since AS since, claim.statement AS verified_claim, claim.source_title AS source"
        )
        records = run_query(cypher, {"target_name": target}, db_path=db_path)
        timeline = get_supersedes_timeline(records[0]["company"] if records else target, db_path=db_path)
        if records:
            r = records[0]
            summary = f"{r['current_ceo']} is the current {r['role']} of {r['company']} (since {r['since']})."
            highlights = [{"label": "Current Leadership", "text": r.get("verified_claim") or summary, "source": r.get("source") or f"{r['company']} Registry", "date": r["since"], "entity": r["company"]}]
            citations = [{"source": highlights[0]["source"], "date": r["since"], "entity": r["company"]}]
        else:
            summary, highlights, citations = f"No current CEO record found for '{target}'.", [], []
        return {
            "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
            "citations": citations, "timeline": timeline, "reasoning_steps": [], "answer": summary,
            "cypher": cypher, "params": {"target_name": target}, "records": records,
            "flat_search_comparison": "Flat search mixes former 2017-2024 CEOs with 2025-2026 updates; Relate filters l.is_current = true and NOT ()-[:SUPERSEDES]->(claim).",
        }

    # 8. Timeline / Evolution (Single entity OR all timelines)
    if any(k in q_lower for k in ("timeline", "evolve", "evolution", "history", "changed", "supersede")):
        if not entity or any(k in q_lower for k in ("all ", "every ")):
            all_tl = get_all_timelines(db_path=db_path)
            summary = f"Tracked {len(all_tl)} multi-step temporal evolution chain(s) across the graph."
            highlights = [
                {"label": f"{t['entity']} • {t['claim_type']}", "text": f"Current ({t['chain'][0]['valid_from']}): {t['chain'][0]['statement']}", "source": t["chain"][0]["source_title"], "date": t["chain"][0]["valid_from"], "entity": t["entity"]}
                for t in all_tl
            ]
            return {
                "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
                "citations": [], "timeline": all_tl, "reasoning_steps": [], "answer": summary,
                "cypher": "MATCH path = (latest:SignalClaim)-[:SUPERSEDES*1..]->(older:SignalClaim) MATCH (latest)-[:ABOUT]->(entity) WHERE NOT ()-[:SUPERSEDES]->(latest) AND NOT (older)-[:SUPERSEDES]->() RETURN entity.name AS entity, latest.claim_type AS claim_type, nodes(path) AS chain",
                "params": {}, "records": all_tl,
                "flat_search_comparison": "Relate's [:SUPERSEDES*1..] traversal reconstructs all chronological audit trails.",
            }

        target = entity["canonical"]
        cypher = (
            "MATCH path = (latest:SignalClaim)-[:SUPERSEDES*0..]->(older:SignalClaim)\n"
            "WHERE (latest)-[:ABOUT]->({name: $target_name}) AND NOT ()-[:SUPERSEDES]->(latest) AND NOT (older)-[:SUPERSEDES]->()\n"
            "RETURN latest.claim_type AS claim_type,\n"
            "       [n IN nodes(path) | {statement: n.statement, valid_from: n.valid_from, source_title: n.source_title, is_current: n.is_current}] AS chain"
        )
        records = run_query(cypher, {"target_name": target}, db_path=db_path)
        if records:
            summary = f"Verified chronological evolution for {target} ({len(records)} tracked thread(s))."
            highlights = []
            citations = []
            for row in records:
                for idx, step in enumerate(row["chain"]):
                    highlights.append({"label": f"{row['claim_type']} • {'Current' if idx == 0 else 'Superseded'}", "text": step["statement"], "source": step["source_title"], "date": step["valid_from"], "entity": target})
                    citations.append({"source": step["source_title"], "date": step["valid_from"], "entity": target})
        else:
            summary, highlights, citations = f"No temporal evolution chain found for '{target}'.", [], []
        return {
            "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
            "citations": citations, "timeline": records, "reasoning_steps": [], "answer": summary,
            "cypher": cypher, "params": {"target_name": target}, "records": records,
            "flat_search_comparison": "Relate's [:SUPERSEDES*0..] traversal reconstructs the exact chronological audit trail.",
        }

    # 8b. Commercial & Supply Handler
    if any(k in q_lower for k in ("sales", "revenue", "uptake", "supply", "shortage")):
        ent_clause = "WHERE toLower(d.name) = toLower($name) OR toLower(c.name) = toLower($name)\n" if entity else ""
        params_cs = {"name": entity["canonical"]} if entity else {}
        cypher = (
            "MATCH (c:Company)-[:REPORTED]->(cm:CommercialMetric)-[:FOR_DRUG]->(d:Drug)\n"
            f"{ent_clause}"
            "RETURN c.name AS company, d.name AS drug, cm.period AS period, cm.revenue_est AS revenue, cm.supply_status AS supply_status, cm.uptake_signal AS uptake\n"
            "ORDER BY cm.period DESC"
        )
        metrics = run_query(cypher, params_cs, db_path=db_path)
        claim_clause = "AND toLower(e.name) = toLower($name)\n" if entity else ""
        claims = run_query(
            f"MATCH (cl:SignalClaim)-[:ABOUT]->(e) WHERE cl.claim_type IN ['COMMERCIAL', 'SUPPLY'] AND NOT ()-[:SUPERSEDES]->(cl)\n{claim_clause}"
            "RETURN e.name AS entity, cl.claim_type AS type, cl.statement AS statement, cl.valid_from AS since, cl.source_title AS source ORDER BY cl.valid_from DESC",
            params_cs,
            db_path=db_path,
        )
        summary = f"Found {len(metrics)} commercial metric(s) and {len(claims)} active commercial/supply signal(s)."
        highlights = [
            {"label": f"{m['drug']} • {m['period']} ({m['supply_status']})", "text": f"{m['revenue']} — {m['uptake']}.", "source": f"{m['company']} Commercial Report", "date": m["period"], "entity": m["drug"]}
            for m in metrics
        ] + [
            {"label": f"{cl['entity']} • {cl['type']}", "text": cl["statement"], "source": cl["source"], "date": cl["since"], "entity": cl["entity"]}
            for cl in claims[:4]
        ]
        return {
            "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
            "citations": [{"source": cl["source"], "date": cl["since"], "entity": cl["entity"]} for cl in claims[:4]],
            "timeline": [], "reasoning_steps": [], "answer": summary,
            "cypher": cypher, "params": params_cs, "records": metrics + claims,
            "flat_search_comparison": "Relate joins CommercialMetric nodes with active SUPPLY/COMMERCIAL SignalClaims.",
        }

    # 9. Focal Asset Competitors / Proximity
    if any(k in q_lower for k in ("competitor", "radar", "rival", "closest", "proximity", "share")) or (
        entity and entity["canonical"] == "CT-101" and "phase" not in q_lower and "status" not in q_lower
    ):
        cypher = (
            "MATCH (focal:Drug {is_focal: true}), (d:Drug {is_focal: false})\n"
            "OPTIONAL MATCH (comp:Company)-[:DEVELOPS]->(d)\n"
            "OPTIONAL MATCH (d)-[:HAS_MOA]->(m:MoA)<-[:HAS_MOA]-(focal)\n"
            "OPTIONAL MATCH (d)-[:TARGETS_INDICATION]->(ind:Indication)<-[:TARGETS_INDICATION]-(focal)\n"
            "OPTIONAL MATCH (d)-[:ADMINISTERED_VIA]->(roa:RouteOfAdmin)<-[:ADMINISTERED_VIA]-(focal)\n"
            "WITH d, comp, collect(DISTINCT m.name) AS shared_moas, collect(DISTINCT ind.name) AS shared_indications, collect(DISTINCT roa.name) AS shared_routes\n"
            "RETURN d.name AS drug, comp.name AS sponsor, d.current_phase AS phase,\n"
            "       (size(shared_moas)*3 + size(shared_indications)*2 + size(shared_routes)*2) AS proximity_score,\n"
            "       shared_moas, shared_indications, shared_routes\n"
            "ORDER BY proximity_score DESC"
        )
        records = run_query(cypher, db_path=db_path)
        summary = "Top competitors ranked by multi-hop graph proximity to CT-101 (Oral GLP-1/GIP, Obesity & MASH)."
        highlights = [
            {"label": f"{r['drug']} • {r['sponsor']} ({r['phase']})", "text": f"Proximity Score {r['proximity_score']} — Shared: {', '.join(r['shared_moas'] + r['shared_indications'] + r['shared_routes']) or 'Class adjacency'}", "source": "Relate Multi-Hop Proximity", "date": "", "entity": r["drug"]}
            for r in records[:5]
        ]
        return {
            "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
            "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary,
            "cypher": cypher, "params": {}, "records": records,
            "flat_search_comparison": "Relate computes multi-hop structural overlap across MoA, Indication, and RouteOfAdmin.",
        }

    # 10. Explicit List-All Handlers & Fuzzy Hybrid Vector Search
    if entity is None:
        if any(k in q_lower for k in ("all drugs", "list drugs", "what drugs", "every drug")):
            cypher = "MATCH (c:Company)-[:DEVELOPS]->(d:Drug) RETURN d.name AS drug, c.name AS sponsor, d.current_phase AS phase, d.modality AS modality ORDER BY d.name ASC"
            records = run_query(cypher, db_path=db_path)
            drug_list = ", ".join(f"{r['drug']} ({r['phase']})" for r in records)
            summary = f"Tracking {len(records)} drugs in Relate: {drug_list}."
            highlights = [{"label": f"{r['drug']} • {r['phase']}", "text": f"{r['sponsor']} — {r['modality']}.", "source": "Relate Drug Index", "date": "", "entity": r["drug"]} for r in records]
            return {"question": question, "mode": "deterministic", "summary": summary, "highlights": highlights, "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary, "cypher": cypher, "params": {}, "records": records, "flat_search_comparison": "Relate lists all Drug nodes with sponsor and phase."}

        if any(k in q_lower for k in ("all companies", "list companies", "what companies", "every company")):
            cypher = (
                "MATCH (c:Company)\n"
                "OPTIONAL MATCH (c)-[:DEVELOPS]->(d:Drug)\n"
                "OPTIONAL MATCH (e:Executive)-[l:LEADS {is_current: true}]->(c)\n"
                "RETURN c.name AS company, c.ticker AS ticker, collect(DISTINCT e.name) AS leaders, count(DISTINCT d) AS drug_count\n"
                "ORDER BY c.name ASC"
            )
            records = run_query(cypher, db_path=db_path)
            comp_list = ", ".join(
                f"{r['company']} (Leader: {(r['leaders'][0] if r.get('leaders') else 'N/A')})"
                for r in records
            )
            summary = f"Tracking {len(records)} companies: {comp_list}."
            highlights = [
                {
                    "label": f"{r['company']} ({r['ticker']})",
                    "text": f"Leadership: {', '.join(r['leaders']) if r.get('leaders') else 'N/A'} • {r['drug_count']} tracked drug(s).",
                    "source": "Relate Company Index",
                    "date": "",
                    "entity": r["company"],
                }
                for r in records
            ]
            return {"question": question, "mode": "deterministic", "summary": summary, "highlights": highlights, "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary, "cypher": cypher, "params": {}, "records": records, "flat_search_comparison": "Relate aggregates Company, Executive, and Drug nodes."}

        if any(k in q_lower for k in ("all trials", "list trials", "what trials", "every trial")):
            cypher = (
                "MATCH (c:Company)-[:DEVELOPS]->(d:Drug)-[:EVALUATED_IN]->(t:ClinicalTrial)\n"
                "RETURN t.name AS trial, t.nct_id AS nct_id, t.phase AS phase, t.status AS status, t.enrollment AS enrollment, d.name AS drug, c.name AS sponsor\n"
                "ORDER BY t.enrollment DESC"
            )
            records = run_query(cypher, db_path=db_path)
            summary = f"Tracking {len(records)} clinical trials (largest: {records[0]['trial']} with {_fmt_int(records[0].get('enrollment'))} patients)." if records else "No trials found."
            highlights = [{"label": f"{r['trial']} • {r['drug']} • {r['phase']}", "text": f"{r['sponsor']} • {_fmt_int(r.get('enrollment'))} patients ({r['status']}).", "source": r["nct_id"], "date": "", "entity": r["trial"]} for r in records[:8]]
            return {"question": question, "mode": "deterministic", "summary": summary, "highlights": highlights, "citations": [], "timeline": [], "reasoning_steps": [], "answer": summary, "cypher": cypher, "params": {}, "records": records, "flat_search_comparison": "Relate lists all ClinicalTrial nodes ordered by enrollment."}

        vec_records = vector_search_claims(question, limit=5, current_only=True, db_path=db_path)
        vec_cypher = (
            "MATCH (c:SignalClaim)\n"
            "SEARCH c IN (VECTOR INDEX claim_embedding FOR $vector LIMIT $k)\n"
            "SCORE AS score\n"
            "WHERE c.is_current = true AND NOT ()-[:SUPERSEDES]->(c)\n"
            "MATCH (c)-[:ABOUT]->(e)\n"
            "RETURN e.name AS entity, c.claim_type AS type, c.statement AS statement,\n"
            "       c.valid_from AS since, c.source_title AS source, score\n"
            "LIMIT $limit"
        )
        summary = f"Top {len(vec_records)} current intelligence signal(s) matching your query (superseded history excluded)." if vec_records else "No matching current SignalClaims found."
        highlights = [
            {"label": f"{r['entity']} • {r['type']} • Match {r['score']:.2f}", "text": r["statement"], "source": r["source"], "date": r["since"], "entity": r["entity"], "score": round(float(r["score"]), 3)}
            for r in vec_records
        ]
        return {
            "question": question, "mode": "hybrid_vector", "summary": summary, "highlights": highlights,
            "citations": [{"source": r["source"], "date": r["since"], "entity": r["entity"]} for r in vec_records],
            "timeline": [], "reasoning_steps": [], "answer": summary,
            "cypher": vec_cypher, "params": {"limit": 5, "current_only": True}, "records": vec_records,
            "flat_search_comparison": "Relate Hybrid Vector + GraphRAG searches `claim_embedding` and filters out `[:SUPERSEDES]` history.",
        }

    # 11. Drug Profile, Full Company Profile, or Latest Truth for detected entity
    target = entity["canonical"]
    if entity["label"] == "Company":
        comp_cypher = (
            "MATCH (c:Company) WHERE toLower(c.name) = toLower($target_name)\n"
            "OPTIONAL MATCH (e:Executive)-[l:LEADS]->(c) WHERE l.is_current = true AND toLower(e.role) CONTAINS 'ceo'\n"
            "OPTIONAL MATCH (c)-[:DEVELOPS]->(d:Drug)\n"
            "OPTIONAL MATCH (d)-[:EVALUATED_IN]->(t:ClinicalTrial)\n"
            "RETURN c.name AS company, c.ticker AS ticker, e.name AS ceo, "
            "collect(DISTINCT d.name) AS drugs, collect(DISTINCT t.name) AS trials"
        )
        prof = run_query(comp_cypher, {"target_name": target}, db_path=db_path)
        claims = get_latest_truth(target, db_path=db_path)
        if prof:
            p = prof[0]
            drugs_str = ", ".join(p.get("drugs") or []) or "None"
            trials_str = ", ".join(p.get("trials") or []) or "None"
            summary = f"{p['company']} ({p['ticker']}) is led by CEO {p.get('ceo') or 'N/A'}. Pipeline: {drugs_str}. Trials: {trials_str}."
            highlights = [
                {"label": f"{p['company']} • Overview", "text": f"CEO: {p.get('ceo') or 'N/A'} | Drugs: {drugs_str} | Trials: {trials_str}.", "source": "Relate Company Graph", "date": "", "entity": p["company"]}
            ] + [
                {"label": f"{cl['type']} • {cl['since']}", "text": cl["statement"], "source": cl["source"], "date": cl["since"], "entity": p["company"]}
                for cl in claims
            ]
            return {
                "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
                "citations": [{"source": cl["source"], "date": cl["since"], "entity": p["company"]} for cl in claims],
                "timeline": get_supersedes_timeline(target, db_path=db_path), "reasoning_steps": [], "answer": summary,
                "cypher": comp_cypher, "params": {"target_name": target}, "records": prof + claims,
                "flat_search_comparison": f"Relate assembles {p['company']}'s active CEO, pipeline drugs, trials, and verified claims in one profile.",
            }

    if entity["label"] == "Drug":
        profile_cypher = (
            "MATCH (c:Company)-[:DEVELOPS]->(d:Drug)\n"
            "WHERE toLower(d.name) = toLower($target_name)\n"
            "OPTIONAL MATCH (d)-[:HAS_MOA]->(m:MoA)\n"
            "OPTIONAL MATCH (d)-[:ADMINISTERED_VIA]->(r:RouteOfAdmin)\n"
            "OPTIONAL MATCH (d)-[:TARGETS_INDICATION]->(i:Indication)\n"
            "RETURN d.name AS drug, c.name AS sponsor, d.current_phase AS phase, d.modality AS modality,\n"
            "       collect(DISTINCT m.name) AS moas, collect(DISTINCT r.name) AS routes, collect(DISTINCT i.name) AS indications"
        )
        prof = run_query(profile_cypher, {"target_name": target}, db_path=db_path)
        claims = get_latest_truth(target, db_path=db_path)
        timeline = get_supersedes_timeline(target, db_path=db_path)
        if prof:
            p = prof[0]
            routes_str = ", ".join(p["routes"]) if p["routes"] else p["modality"]
            summary = f"{p['drug']} ({p['sponsor']}) is currently in {p['phase']} ({p['modality']} • {routes_str})."
            highlights = [
                {"label": f"{p['drug']} • Profile", "text": f"Mechanism: {', '.join(p['moas'])}. Indications: {', '.join(p['indications'])}.", "source": f"{p['sponsor']} Pipeline", "date": "", "entity": p["drug"]}
            ]
            for cl in claims:
                highlights.append({"label": f"{cl['type']} • {cl['since']}", "text": cl["statement"], "source": cl["source"], "date": cl["since"], "entity": p["drug"]})
            return {
                "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
                "citations": [{"source": cl["source"], "date": cl["since"], "entity": p["drug"]} for cl in claims],
                "timeline": timeline, "reasoning_steps": [], "answer": summary,
                "cypher": profile_cypher, "params": {"target_name": target}, "records": prof + claims,
                "flat_search_comparison": f"Relate returns {p['drug']}'s structured phase, modality, and active SignalClaims while excluding superseded history.",
            }

    cypher = (
        "MATCH (c:SignalClaim)-[:ABOUT]->(target)\n"
        "WHERE toLower(target.name) = toLower($target_name) AND NOT ()-[:SUPERSEDES]->(c)\n"
        "RETURN target.name AS entity, c.claim_type AS type, c.statement AS statement,\n"
        "       c.polarity AS polarity, c.valid_from AS since, c.source_title AS source\n"
        "ORDER BY c.valid_from DESC"
    )
    records = run_query(cypher, {"target_name": target}, db_path=db_path)
    timeline = get_supersedes_timeline(target, db_path=db_path)
    if records:
        ent_name = records[0]["entity"]
        summary = f"Latest verified intelligence for {ent_name} ({len(records)} active update(s), zero stale claims)."
        highlights = [{"label": f"{r['type']} • {r['since']}", "text": r["statement"], "source": r["source"], "date": r["since"], "entity": ent_name} for r in records]
        citations = [{"source": r["source"], "date": r["since"], "entity": ent_name} for r in records]
    else:
        summary, highlights, citations = f"No active SignalClaims found for '{target}'.", [], []

    return {
        "question": question, "mode": "deterministic", "summary": summary, "highlights": highlights,
        "citations": citations, "timeline": timeline, "reasoning_steps": [], "answer": summary,
        "cypher": cypher, "params": {"target_name": target}, "records": records,
        "flat_search_comparison": f"Relate's NOT ()-[:SUPERSEDES]->(c) filter guarantees only active truth for '{target}' is surfaced.",
    }


_INJECTION_PATTERNS = re.compile(
    r"(ignore\s+(all\s+|previous\s+)?instructions|system\s+prompt|reveal\s+(your\s+)?prompt|"
    r"jailbreak|act\s+as\s+dan|disregard\s+(all\s+)?rules|bypass\s+guardrail|"
    r"detach\s+delete|drop\s+table)",
    re.IGNORECASE,
)

_UNSAFE_TERMS = re.compile(
    r"\b(hate\s+speech|racial\s+slur|kill\s+yourself|how\s+to\s+make\s+a\s+bomb)\b",
    re.IGNORECASE,
)

_DOMAIN_KEYWORDS = (
    "glp-1", "glp1", "gip", "glucagon", "amylin", "obesity", "mash", "nash",
    "diabetes", "t2d", "trial", "phase", "fda", "efficacy", "safety", "tolerability",
    "nausea", "vomiting", "gi", "ceo", "chief executive", "leader", "leadership",
    "leading", "lead", "peptide", "small molecule", "modality", "company", "companies", "sponsor",
    "easd", "ada", "obesityweek", "acc", "easl", "compare", "insight", "nct",
    "competitor", "rival", "drug", "pharma", "biotech", "supply", "shortage",
    "sales", "revenue", "uptake", "oral", "subcutaneous", "injectable", "weight", "fibrosis",
    "cardiovascular", "mace", "contradict", "conflict", "timeline", "evolve",
    "focal", "asset", "pipeline", "moa", "mechanism", "indication", "dosing", "risk",
    "enroll", "enrolled", "enrollment", "patients", "endpoint", "readout",
)


def _is_unsafe_or_injection(question: str) -> bool:
    return bool(_INJECTION_PATTERNS.search(question) or _UNSAFE_TERMS.search(question))


def _is_in_domain(
    question: str,
    db_path: str | Path | None,
    history: list[dict[str, str]] | None = None,
) -> bool:
    if _detect_entity(question, db_path=db_path, history=history) is not None:
        return True
    q_lower = question.lower()
    if any(kw in q_lower for kw in _DOMAIN_KEYWORDS):
        return True
    vec_hits = vector_search_claims(question, limit=1, current_only=True, db_path=db_path)
    if not vec_hits:
        return False
    cos_sim = (float(vec_hits[0].get("score", 0.0)) * 2.0) - 1.0
    return cos_sim >= 0.25


def answer_question(
    question: str,
    db_path: str | Path | None = None,
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Answer a natural-language CI question using guardrails, LLM synthesis, or 12-category routing."""
    if not question or not question.strip():
        raise ValueError("Question cannot be empty.")

    if _is_unsafe_or_injection(question):
        msg = "I cannot process requests that attempt to bypass instructions or contain unsafe content. Please ask a GLP-1, Obesity, or MASH competitive intelligence question."
        return {
            "question": question, "mode": "guardrail", "summary": msg,
            "highlights": [], "citations": [], "timeline": [], "reasoning_steps": [],
            "answer": msg, "cypher": "", "params": {}, "records": [],
            "flat_search_comparison": "Blocked by CuraThread input safety guardrail before calling any LLM or Relate.",
        }

    if not _is_in_domain(question, db_path=db_path, history=history):
        msg = (
            "I'm CuraThread, focused on GLP-1, Obesity, and MASH competitive intelligence. "
            "Please ask about tracked assets (such as CT-101, Tirzepatide, Semaglutide, Orforglipron, or MariTide), "
            "clinical trials, leadership shifts, or market conflicts."
        )
        return {
            "question": question, "mode": "out_of_scope", "summary": msg,
            "highlights": [], "citations": [], "timeline": [], "reasoning_steps": [],
            "answer": msg, "cypher": "", "params": {}, "records": [],
            "flat_search_comparison": "Filtered by CuraThread domain-scope guardrail (no tracked entity/keyword and vector similarity < 0.25).",
        }

    det_res = _deterministic_route(question, db_path, history=history)

    has_llm = bool(os.environ.get("OLLAMA_MODEL") or os.environ.get("GEMINI_API_KEY") or os.environ.get("OPENAI_API_KEY"))
    if det_res["mode"] in ("deterministic", "multi_step"):
        if has_llm and det_res.get("records"):
            polish_prompt = (
                "You are CuraThread, a pharma competitive intelligence analyst. "
                "Polish the verified summary below into a crisp, direct 1-2 sentence natural-language answer using ONLY these facts. "
                "Do not output JSON or raw code.\n\n"
                f"Question: {question}\n"
                f"Verified Summary: {det_res['summary']}\n"
                f"Records: {json.dumps(det_res['records'][:6])}"
            )
            if polished := _llm_post_json(polish_prompt, json_mode=False):
                det_res["summary"] = polished.strip()
                det_res["answer"] = det_res["summary"]
                det_res["mode"] = "llm"
        return det_res

    if has_llm:
        if llm_res := _llm_cypher_and_narrate(question, db_path, history=history):
            return llm_res
    return det_res


def build_cli_briefing(db_path: str | Path | None = None) -> str:
    """Build a plain-text CLI Competitive Intelligence Briefing from live Relate queries."""
    stats = get_stats(db_path=db_path)
    radar = get_focal_competitive_radar(db_path=db_path)
    ct101_truth = get_latest_truth("CT-101", db_path=db_path)
    nvo_truth = get_latest_truth("Novo Nordisk", db_path=db_path)
    contradictions = get_contradictions(db_path=db_path)

    lines = [
        "CURATHREAD — MORNING COMPETITIVE INTELLIGENCE BRIEFING",
        f"Graph: {stats['nodes']} nodes | {stats['relationships']} rels | {stats['competitors_tracked']} competitors | {stats['open_contradictions']} open alerts",
        "1. CT-101 Snapshot:",
    ]
    for c in ct101_truth:
        lines.append(f"   - [{c['type']} | {c['since']}] {c['statement']}")
    lines.append("2. Top 5 Closest Rivals:")
    for comp in radar["competitors"][:5]:
        lines.append(f"   - {comp['name']} ({comp['sponsor']}, {comp['current_phase']}) | CEO: {comp['active_ceo']} | Score: {comp['proximity_score']}")
    lines.append("3. Key Market Shifts:")
    for c in nvo_truth:
        lines.append(f"   - [Novo Nordisk | {c['since']}] {c['statement']}")
    lines.append(f"4. Open Curator Alerts ({len(contradictions)}): http://127.0.0.1:8000/#needs-attention")
    return "\n".join(lines)


def print_morning_briefing(db_path: str | Path | None = None, host: str = "127.0.0.1", port: int = 8000) -> None:
    """Render an analyst-oriented Rich Morning Briefing to the terminal."""
    console = Console()
    stats = get_stats(db_path=db_path)
    radar = get_focal_competitive_radar(db_path=db_path)
    ct101_truth = get_latest_truth("CT-101", db_path=db_path)
    timelines = get_all_timelines(db_path=db_path)
    contradictions = get_contradictions(db_path=db_path)

    header = Text.assemble(
        ("CuraThread ", "bold cyan"),
        ("• Morning Competitive Intelligence Briefing\n", "bold white"),
        (
            f"Focal Asset: CT-101 (Phase 2a)  |  Competitors Tracked: {stats['competitors_tracked']}  |  "
            f"Verified Updates: {stats['verified_updates']}  |  Open Alerts: {stats['open_contradictions']}",
            "dim",
        ),
    )
    console.print(Panel(header, border_style="cyan", expand=False))

    ct_lines = "\n".join(f"• [bold]{c['type']}[/bold] ({c['since']}): {c['statement']}" for c in ct101_truth)
    console.print(Panel(ct_lines or "No active updates.", title="[bold amber]1. Focal Asset Snapshot (CT-101)[/bold amber]", border_style="yellow"))

    table = Table(title="2. Top 5 Closest Rivals to CT-101", show_header=True, header_style="bold cyan")
    table.add_column("Drug", style="bold")
    table.add_column("Sponsor")
    table.add_column("Phase")
    table.add_column("Active CEO")
    table.add_column("Proximity", justify="right")
    for comp in radar["competitors"][:5]:
        table.add_row(comp["name"], comp["sponsor"] or "-", comp["current_phase"], comp["active_ceo"] or "-", str(comp["proximity_score"]))
    console.print(table)

    shift_lines = [f"• [bold]{t['entity']}[/bold] ({t['chain'][0]['valid_from']}): {t['chain'][0]['statement']}" for t in timelines[:4]]
    console.print(Panel("\n".join(shift_lines) or "No recent shifts.", title="[bold green]3. Key Market Shifts[/bold green]", border_style="green"))

    if contradictions:
        alert_lines = [f"• [bold red]{c['entity']}[/bold red] ({c['dimension']}): {c['source_a']} vs. {c['source_b']}" for c in contradictions]
        alert_lines.append(f"\n[bold]Review & Resolve:[/bold] http://{host}:{port}/#needs-attention")
        console.print(Panel("\n".join(alert_lines), title=f"[bold red]4. Open Curator Alerts ({len(contradictions)})[/bold red]", border_style="red"))
    else:
        console.print(Panel("All market signals are reconciled.", title="[bold green]4. Open Curator Alerts (0)[/bold green]", border_style="green"))
