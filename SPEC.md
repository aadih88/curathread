# Technical Specification: CuraThread

**Project:** CuraThread — Temporal Pharma Competitive Intelligence Graph  
**Hackathon:** Relate by Neo4j Hackathon ("Context, Connected")  
**Runtime & Packaging:** Python >= 3.11 managed via `uv` (`pyproject.toml`)  
**Database:** Relate by Neo4j (`relate-db`), **Single File** persistence mode at `./data/pharma_intel.rl`

---

## 1. Persistence & Reproducibility Contract

1. **Storage Mode:** `single file` (`./data/pharma_intel.rl`), committed directly to the repository.
2. **No In-Memory Only:** Application code MUST connect via `relate.connect("data/pharma_intel.rl")` (relative to repo root or configurable via `CURATHREAD_DB_PATH`).
3. **Deterministic Seed:** `uv run python -m curathread.seed` (or `seed.py`) MUST reproducibly rebuild `data/pharma_intel.rl` from `data/raw_corpus/` + structured seed definitions.
4. **Zero-Friction Launch:** A judge cloning the repo MUST be able to run:
   ```bash
   uv run app.py
   ```
   and immediately see:
   - A formatted **CLI Competitive Intelligence Briefing** (real Relate Cypher queries against `data/pharma_intel.rl`), AND
   - A local **Web Dashboard** (`http://127.0.0.1:8000`) with zero external database setup and zero required API keys.

---

## 2. Relate Graph Schema

### 2.1 Node Labels & Required Properties
- **`Drug`**: `{id, name, is_focal: bool, modality, current_phase, status}`
- **`MoA`**: `{id, name, target_pathway}`
- **`Indication`**: `{id, name, therapeutic_area}`
- **`RouteOfAdmin`**: `{id, name}` *(e.g., `Oral Small Molecule`, `Weekly Subcutaneous`, `Monthly Injectable`)*
- **`Company`**: `{id, name, ticker, company_type}`
- **`Executive`**: `{id, name, role}`
- **`ClinicalTrial`**: `{id, nct_id, name, phase, status, enrollment: int, primary_endpoint, readout_date}`
- **`ConferenceReport`**: `{id, title, conference, date, source_url}`
- **`NewsEvent`**: `{id, headline, date, category, source}`
- **`CommercialMetric`**: `{id, period, revenue_est, uptake_signal, supply_status}`
- **`SignalClaim`**: `{id, claim_type, subject_id, statement, polarity, valid_from, valid_to, is_current: bool, source_title, source_date, embedding: list[float]}`
  - `claim_type`: `'LEADERSHIP' | 'TRIAL_PHASE' | 'EFFICACY' | 'SAFETY' | 'COMMERCIAL' | 'SUPPLY'`
  - `polarity`: `'Positive' | 'Risk' | 'Mixed' | 'Neutral'`
  - **Vector Index:** `CREATE VECTOR INDEX claim_embedding FOR (c:SignalClaim) ON (c.embedding)` (384-dim L2-normalized vectors).

### 2.2 Relationship Types
- **Scientific & Pipeline:**
  - `(Drug)-[:HAS_MOA]->(MoA)`
  - `(Drug)-[:TARGETS_INDICATION]->(Indication)`
  - `(Drug)-[:ADMINISTERED_VIA]->(RouteOfAdmin)`
  - `(Company)-[:DEVELOPS]->(Drug)`
  - `(Drug)-[:EVALUATED_IN]->(ClinicalTrial)`
- **Leadership & Events:**
  - `(Executive)-[:LEADS {since, is_current}]->(Company)`
  - `(Executive)-[:PREVIOUSLY_AT {period, outcome}]->(Company)`
  - `(ConferenceReport)-[:DISCUSSES]->(Drug | ClinicalTrial)`
  - `(NewsEvent)-[:MENTIONS]->(Company | Drug)`
  - `(Company)-[:REPORTED]->(CommercialMetric)-[:FOR_DRUG]->(Drug)`
- **Temporal & Epistemic Claim Graph:**
  - `(ConferenceReport | NewsEvent | ClinicalTrial | CommercialMetric)-[:ASSERTS]->(SignalClaim)`
  - `(SignalClaim)-[:ABOUT]->(Drug | Company | ClinicalTrial | Executive)`
  - `(NewClaim:SignalClaim)-[:SUPERSEDES {reason, changed_at}]->(OldClaim:SignalClaim)`
  - `(ClaimA:SignalClaim)-[:CONTRADICTS {dimension, status, resolved_by, resolved_at, resolution_note}]->(ClaimB:SignalClaim)`
    - `status`: `'OPEN' | 'RESOLVED' | 'MONITORING'` (defaults to `'OPEN'` when newly detected)
  - `(ClaimA:SignalClaim)-[:CORROBORATES]->(ClaimB:SignalClaim)`

---

## 3. Core Cypher Query Contracts

All application features MUST execute real Cypher queries against Relate:

1. **Focal Asset Competitive Proximity:**
   Rank non-focal drugs by shared `MoA`, `Indication`, and `RouteOfAdmin` with the focal drug (`is_focal = true`), returning current phase, sponsor, and active CEO.
2. **Latest-Truth Resolution (Zero Stale Facts):**
   ```cypher
   MATCH (c:SignalClaim)-[:ABOUT]->(target)
   WHERE target.name = $target_name AND NOT ()-[:SUPERSEDES]->(c)
   RETURN c.claim_type AS type, c.statement AS statement, c.valid_from AS since, c.source_title AS source
   ORDER BY c.valid_from DESC
   ```
3. **Temporal Evolution / `SUPERSEDES` Timeline:**
   Traverse `[:SUPERSEDES*0..]` for an entity to show how CEOs, trial phases, or guidance evolved chronologically.
4. **Needs Attention (Curator Review Queue):**
   ```cypher
   MATCH (a:SignalClaim)-[r:CONTRADICTS]->(b:SignalClaim)
   MATCH (a)-[:ABOUT]->(entity)
   WHERE r.status IS NULL OR r.status = 'OPEN'
   RETURN elementId(r) AS conflict_id, entity.name AS entity,
          a.id AS claim_a_id, a.statement AS claim_a, a.source_title AS source_a, a.valid_from AS date_a,
          b.id AS claim_b_id, b.statement AS claim_b, b.source_title AS source_b, b.valid_from AS date_b,
          r.dimension AS dimension
   ```
5. **Human-in-the-Loop Curator Resolution (`POST /api/curator/resolve`):**
   When a curator chooses a winning claim (`accept_a`, `accept_b`, or `monitoring`), `db.resolve_contradiction(...)` updates `r.status = 'RESOLVED'` (or `'MONITORING'`), sets `r.resolved_by`, `r.resolved_at`, `r.resolution_note`, and—when accepting A or B—creates `(winner)-[:SUPERSEDES {reason, changed_at}]->(overridden)` and sets `overridden.is_current = false`.
6. **Live Ingestion (`SUPERSEDES` / `CONTRADICTS` Write):**
   Insert a new `SignalClaim`, link it to its source event and target entity, and—when an active claim of the same `claim_type` exists—create `[:SUPERSEDES]` (setting `old.is_current = false`) or `[:CONTRADICTS {status: 'OPEN'}]` in `data/pharma_intel.rl`.

---

## 4. Application Architecture & File Layout

```text
relate-db/
├── pyproject.toml              # uv dependencies: relate-db, fastapi, uvicorn, pydantic, pytest
├── app.py                      # Entrypoint: runs CLI briefing + launches web dashboard
├── AGENTS.md                   # Build governance rules
├── SPEC.md                     # This specification
├── README.md                   # Final hackathon README (generated/verified at build end)
├── docs/                       # Product & discovery docs
├── data/
│   ├── pharma_intel.rl         # Pre-populated persistent Relate database
│   └── raw_corpus/             # Public unstructured source snippets (used for seed & live demo)
├── src/curathread/
│   ├── __init__.py
│   ├── db.py                   # Relate connection & Cypher query helpers
│   ├── embeddings.py           # Multi-provider (Ollama/Gemini/OpenAI + deterministic 384-dim fallback) embeddings
│   ├── seed.py                 # Deterministic builder for data/pharma_intel.rl + claim_embedding index
│   ├── ingest.py               # Dual-mode (LLM/Ollama + deterministic) claim extractor & graph updater
│   ├── agent.py                # Dual-mode (LLM/Ollama + Hybrid Vector/GraphRAG) chat agent
│   └── web.py                  # FastAPI routes + embedded interactive single-page UI
└── tests/
    └── test_graph.py           # Automated tests for persistence, latest truth, contradictions, ingestion
```

### 4.1 Web Dashboard Views (`src/curathread/web.py`)
**Mandatory Design Contract:** All CSS tokens, typography scale, button copy (max 2–3 words), human-readable label mappings, entity color palette, and page layouts MUST strictly follow [docs/04-ui-design-spec.md](./docs/04-ui-design-spec.md).

The UI MUST hide raw graph jargon (`SignalClaim`, `SUPERSEDES`, `Nodes/Edges`) from primary analyst workflows and follow a **2026 Minimalist Daylight Clinical Workbench** aesthetic (`#FAFAFA` dotted-grid canvas, `#F4F5F7` slim left-rail sidebar, `#FFFFFF` / frosted-glass cards with hairline `1px rgba(0,0,0,0.07)` borders, `Inter` + `JetBrains Mono` typography):
- **Slim Left-Rail Sidebar:** Brand mark (`CuraThread`), clean icon+label navigation (`Competitive Landscape`, `Ask CuraThread`, `Needs Attention` with live badge count, `Market Feed & Relate Inspector`), and bottom `CT-101 • Phase 2a` anchor card.
- **4 Primary Views:**
  1. **Competitive Landscape (Graph-First Hero Canvas):** Full-bleed dotted-grid Cytoscape.js graph canvas with generous spacing (`nodeRepulsion` / `idealEdgeLength` tuned to avoid overlap) and floating frosted-glass HUDs:
     - Top floating `⌘K` node search + color-coded layer filter pills (`All`, `Drugs`, `Companies`, `Leaders`, `MoAs`, `Indications`, `Trials`).
     - Distinct consistent node colors per entity type (`CT-101` Focal Amber, Competitor Drug Sky, Company Violet, Executive/Leader Rose, MoA Emerald, Indication Teal, RouteOfAdmin Indigo, ClinicalTrial Slate).
     - Bottom-left floating *Closest Rivals to CT-101* compact card (`Score N` non-wrapping pill); bottom-center `+`, `-`, `Fit`, `Relayout` controls pill.
     - **Hover-Only Human-Readable Edge Labels:** Edges render as clean thin curves by default; hovering an edge highlights it and reveals its human-readable relationship pill; hovering/clicking a node highlights its 1-hop neighborhood and dims unrelated nodes.
     - **Focused Subgraph Mode:** Navigating from *Ask CuraThread* isolates `CT-101` + the target entity + its 1-hop neighborhood and shows a `"Focused Subgraph • Reset to Full Graph"` pill.
     - Clicking any node or rival opens a floating right-hand **Entity Dossier Drawer** with human-readable labels (`Clinical Trial Phase`, `Executive Leadership`, `Mechanism of Action`, etc.), clickable neighbor chips, and an expandable *"History & Sources"* accordion.
  2. **Ask CuraThread (Rendered Briefings — Zero Raw Markdown):** Clean Q&A interface returning **structured HTML briefing cards** (never raw `**markdown**` inside `<pre>`), inline clickable source citation pills, **"Focus in Graph"** buttons that open the focused subgraph in *Competitive Landscape*, and collapsible *"Why this changed (Source History)"* and *"Under the Hood: Relate Cypher vs. Keyword Search"* accordions.
  3. **Needs Attention (Curator Triage Dashboard):** Top-level segmented control (`Open (N)` | `Monitoring (M)` | `Resolved (R)`). Each open conflict shows a side-by-side `VS` comparison with **selectable Source A / Source B cards** (highlight + checkmark on selection), a rationale input with clear helper text, **`Confirm Resolution`** (enabled once a source is selected), and **`Keep Watching`** (disabled until a curator rationale note is typed), persisting via `POST /api/curator/resolve`.
  4. **Market Feed & Relate Inspector:** Left panel with clickable **Pending Market Updates** (only un-ingested items), structured Source Title/Date fields, **`Publish Update`** button (disabled as `Publishing...` with inline progress note during ingestion), a slim 1-line confirmation banner on completion, and a standardized **Processed & Flagged Updates** list (`13px` title, `11px` `Published` or `Needs Attention` pill, and right-aligned `.btn.compact` `Focus in Graph` / `Review` button); right panel with 4 clean Relate metric tiles, preset Cypher chips, and **formatted HTML table** results with row count and timing.

### 4.2 Terminal Morning Briefing & Seed Scale (`app.py`, `seed.py`)
- **Terminal Morning Briefing:** `uv run app.py` prints a clean, analyst-oriented Morning Briefing (using `rich` or crisp ANSI formatting): `CT-101` snapshot, Top 5 Closest Rivals, Key Market Shifts, and Open Curator Alerts with a direct link to `http://127.0.0.1:8000/#needs-attention`. Gracefully handles lock errors if another instance already holds `data/pharma_intel.rl`.
- **Dataset Scale (`seed.py`):** Seeded public GLP-1 / Obesity & MASH graph MUST contain **~130+ nodes and ~260+ relationships** (including trials such as `SURMOUNT-1`, `SURMOUNT-2`, `STEP-1`, `OASIS-1`, `SELECT`, `SYNERGY-NASH`, `VENTURE`, multiple conferences, commercial/supply metrics, and 4+ `CONTRADICTS` + `CORROBORATES` pairs).

---

## 5. Dual-Mode AI/LLM & Hybrid Vector GraphRAG Contract

- **Optional Environment Variables:** `GEMINI_API_KEY`, `OPENAI_API_KEY`, or local Ollama (`OLLAMA_MODEL`, `OLLAMA_EMBED_MODEL`, `OLLAMA_BASE_URL` defaulting to `http://localhost:11434`).
- **Relate Hybrid Vector + Temporal GraphRAG:**
  - Every `SignalClaim` stores a 384-dim `embedding` indexed by `claim_embedding`.
  - Fuzzy/semantic questions execute Relate's pre-filtered vector search:
    ```cypher
    MATCH (c:SignalClaim)
    SEARCH c IN (VECTOR INDEX claim_embedding FOR $vector WHERE c.is_current = true LIMIT $k)
    SCORE AS score
    MATCH (c)-[:ABOUT]->(e)
    RETURN e.name AS entity, c.claim_type AS type, c.statement AS statement, c.valid_from AS since, c.source_title AS source, score
    ```
- **When No External Key / Ollama Is Running (Default Judge Mode):**
  - `embeddings.py` uses a deterministic 384-dim local semantic n-gram + pharma-synonym vector so Relate `VECTOR INDEX` `SEARCH` runs 100% offline.
  - `agent.py` combines Intent-to-Cypher routing with Relate Hybrid Vector Search.
  - `ingest.py` uses deterministic structured extraction on staged or formatted raw text.
- **When Key / Ollama Is Present (Video Demo / Live AI Mode):**
  - `agent.py` uses Gemini / OpenAI / Ollama (`gemma4:e4b`, etc.) to synthesize **direct, natural-language answers** grounded in the retrieved Relate subgraph, vector hits, and conversation thread (never dumping raw `json.dumps(records)`).
  - `ingest.py` uses the LLM to extract entities, claims, and `SUPERSEDES`/`CONTRADICTS` classifications from arbitrary unstructured text.
- **12-Category Unified Query Engine, Multi-Turn Thread & Multi-Step Insights (`agent.py`, `web.py`):**
  - **Live Graph Entity Index (with Partial-Name & Fuzzy Matching):** Resolve entities dynamically from Relate across `Drug`, `Company`, `Executive`, `ClinicalTrial` (including `nct_id`), `MoA`, `Indication`, `RouteOfAdmin`, `ConferenceReport`, and `Drug.modality` (`Peptide`, `Small Molecule`, etc.). `_detect_entity()` MUST support distinctive partial names (e.g., `"Elena"` -> `Elena Vance`, `"Bradway"` -> `Robert Bradway`) and minor typos (e.g., `difflib.SequenceMatcher` ratio >= `0.82` on tokens >= 5 chars, excluding generic stopwords like `drugs`, `company`, `leads`, `phase`, `trial`, `therapeutics`).
  - **12-Category Coverage:** Handle `Executive -> Company` and 2-hop `Executive -> Company -> Drug/Trial` (`LEADS`/`PREVIOUSLY_AT` + `DEVELOPS` + `EVALUATED_IN`), `Company -> Pipeline/CEO/Full Profile`, `Drug -> Phase/Modality/Route/MoA/Trials`, attribute filters (modality, route, indication, MoA, phase—including `Company + Attribute` scoping like *"Eli Lilly oral drugs"*), clinical trial lookups (by trial name, NCT ID, enrollment, primary endpoint, readout date, or cross-entity queries like Drug/Company/Indication -> Trials), conferences/news, commercial/supply (`CommercialMetric` + `COMMERCIAL`/`SUPPLY` claims), plural/list-all queries (*all companies and CEOs*, *all timelines*, *list all drugs/companies/trials* with zero hardcoded single-entity fallbacks), and temporal/conflicts/proximity/vector queries—running deterministic `toLower(...)` handlers first so counts/lists are never missed, using the LLM to narrate verified records or handle novel queries, and never rendering raw Cypher variable names (e.g., `drug_count`) in UI cards.
  - **Undirected Entity Dossier (`db.py`):** Dossier neighbor queries MUST match undirected `(e)-[r]-(neighbor)` so nodes with incoming edges (`Obesity`, `MASH`, `MoA`, `ClinicalTrial`) display all connected entities.
  - **Multi-Turn Thread & Multi-Step Insights:** `POST /api/ask` accepts `history` to resolve follow-up pronouns (`it`, `their`, `that`) across turns; complex comparative/risk questions run a 3-step Relate query chain (Proximity -> Claims & Conflicts -> Leadership/Commercial) and expose `reasoning_steps` in *Under the Hood*.
  - **Input Lock During Processing:** `web.py` disables `#ask-input`, `Ask` (`"Thinking..."`), and preset chips while `/api/ask` is in-flight, re-enabling in `finally`, and provides a `New Thread` reset button.
- **Input Safety & Domain-Scope Guardrails (`answer_question` in `agent.py`):**
  - **Safety & Jailbreak Gate:** Immediately block hate speech, abuse, or prompt-injection/write-Cypher attempts before any LLM or Relate call.
  - **Domain-Scope Gate:** If a query matches no tracked entity/pharma CI keyword and scores below `0.25` in Relate Vector Search (or is classified off-topic), return a polite scoped response guiding the user back to GLP-1/metabolic competitive intelligence.
  - **Fixed Vector Dimension:** Pin `embeddings.py` to `384` dims (slice/L2-normalize if an external model like `nomic-embed-text` outputs `768`) so `claim_embedding` never hits dimension mismatches.

---

## 6. Required Hackathon `README.md` Contract

The final `README.md` (created/verified at the end of the build) MUST strictly follow this exact structure, and under `## How it uses Relate` (or `## Use case`) MUST document the **Competitive Proximity Formula** (`(shared_moas * 3) + (shared_indications * 2) + (shared_routes * 2)`):
```markdown
# CuraThread
One-line pitch.
## Use case
What problem it solves and which relationships matter.
## How it uses Relate
- Mode: single file
- Why this mode:
- What the graph models:
## Setup and run
Prerequisites, install steps, and the commands to reach a first result.
## Where the data lives
Path to the persistent store in this repo.
```

---

## 7. Acceptance Criteria

- [ ] `data/pharma_intel.rl` contains **120+ nodes and 240+ relationships** of public GLP-1/metabolic intelligence plus the `claim_embedding` vector index.
- [ ] Hybrid Vector + Temporal GraphRAG (`SEARCH c IN (VECTOR INDEX claim_embedding ... WHERE c.is_current = true)`) returns semantically matching current claims while excluding superseded claims.
- [ ] `uv run pytest` passes all tests against `data/pharma_intel.rl`.
- [ ] `uv run app.py` prints a formatted analyst Morning Briefing on startup and serves the Daylight Clinical Workbench at `http://127.0.0.1:8000` with zero manual setup.
- [ ] Latest-truth queries exclude superseded claims while timeline queries return the full `SUPERSEDES` chain.
- [ ] Contradiction / Needs Attention queue surfaces real `CONTRADICTS` pairs from `data/pharma_intel.rl`, and curator resolution (`POST /api/curator/resolve`) persists `[:SUPERSEDES]` + `status = 'RESOLVED'` across restarts.
- [ ] Simulated ingestion persists new claims and edges to `data/pharma_intel.rl` across restarts.
- [ ] `README.md` matches the required hackathon template and every command in it is verified.

---

## 8. Post-Hackathon Roadmap (Out of Current Scope)
- **Dynamic New-Entity Creation on Ingestion (`MERGE`):** Extend `ingest.py` (`_llm_extract_claim` + `ingest_document`) to extract and auto-create brand-new `Company`, `Drug`, `Executive`, and `ClinicalTrial` nodes (and their `DEVELOPS`, `HAS_MOA`, `TARGETS_INDICATION`, `LEADS`, `EVALUATED_IN` edges) when incoming documents introduce entities not yet in `data/pharma_intel.rl`.
- **Automated Open-Web Ingestion:** Scheduled pollers/webhooks for ClinicalTrials.gov API, SEC EDGAR filings, and medical conference feeds (ADA, EASD, ASCO).
- **Persistent Chat & Thread Management:** Save, resume, rename, and export multi-turn *Ask CuraThread* investigation threads directly inside Relate (or local session storage) across restarts.
