# Solutioning, User Workflow & Validation

## 1. Solution Architecture

CuraThread replaces flat document chunks with an **embedded Relate (`single file`) temporal knowledge graph** persisted at `./data/pharma_intel.rl`.

Instead of overwriting properties when facts change, CuraThread models mutable intelligence as **`SignalClaim` nodes** connected by explicit temporal and epistemic relationships:
- **`[:SUPERSEDES]`** — Tracks state evolution (e.g., `CEO A (2021–2024)` ← `CEO B (2024–Present)`, `Phase 2 Recruiting` ← `Phase 3 Active`, `2025 Guidance` ← `2026 Revised Guidance`).
- **`[:CONTRADICTS]`** — Flags unresolved conflicts across sources (e.g., Conference Poster vs. Earnings/Safety Update).
- **`[:CORROBORATES]`** — Links independent sources that confirm the same clinical or commercial signal.

**Latest Truth Resolution:** Every current-state query filters for `WHERE NOT ()-[:SUPERSEDES]->(claim)` (or `claim.is_current = true`), guaranteeing zero stale facts while preserving the full `SUPERSEDES` audit trail.

---

## 2. Core User Workflow (Human-First + Human-in-the-Loop)

```mermaid
flowchart LR
    A["1. Competitive Landscape"] --> B["2. Ask CuraThread"]
    B --> C["3. Needs Attention (Curator Review)"]
    C -->|"Curator Resolves"| D["4. Market Feed & Relate Inspector"]
    D -->|Persists to .rl| A
```

1. **Competitive Landscape (Graph-First Hero Canvas + Entity Dossier):**
   - The user opens CuraThread to a **full-bleed dotted-grid knowledge graph** anchored on **CT-101** (*Oral GLP-1/GIP Agonist*), with a slim left-rail sidebar, `⌘K` search, layer filters, zoom/fit/relayout controls, and hover-revealed relationship labels.
   - Clicking any competitor node or row in the floating *Closest Rivals* card opens a frosted-glass **Entity Dossier Drawer** showing current phase, leadership, clickable neighbor chips, and an on-demand *"History & Sources"* accordion.
2. **Ask CuraThread (Rendered Briefings + On-Demand Provenance):**
   - The user asks natural-language questions (e.g., *"Who is the current CEO of Novo Nordisk?"*, *"What is the latest status of MariTide?"*).
   - CuraThread renders **clean HTML briefing cards** (zero raw Markdown) with inline source citation pills, and tucks *"Why this changed (Source History)"* and *"Relate Cypher vs. Keyword Search"* into collapsible accordions.
3. **Needs Attention (Curator Triage Dashboard):**
   - A segmented control (`Open` | `Monitoring` | `Resolved`) keeps all triage states visible and accessible.
   - Each open conflict presents a clean side-by-side `VS` comparison with direct **"Select Source"** buttons inside each source card, an optional rationale strip, and **Keep Watching**—persisting `[:SUPERSEDES]` directly into `data/pharma_intel.rl`.
4. **Market Feed & Relate Inspector (Guided Ingestion + Tabular Cypher):**
   - Analysts follow a clear 3-step *Add Market Update* workflow with a live feed outcome log.
   - Judges and developers can inspect Relate graph metrics and run read-only Cypher queries with formatted HTML table output.

---

## 3. Validation & Success Criteria

| Dimension | Validation Target |
| :--- | :--- |
| **Zero-Friction Reproducibility** | Clean clone -> `uv run app.py` -> immediate CLI briefing + live web dashboard with zero manual DB setup or required API keys. |
| **Temporal Accuracy** | Latest-truth queries return 0 superseded claims while preserving 100% of historical `SUPERSEDES` chains. |
| **Real Persistence** | All reads/writes execute against `./data/pharma_intel.rl` (`single file` mode) committed in the repository. |
| **No Mock Integrations** | Every dashboard view, chat response, and ingestion update runs real Cypher queries on Relate. |

---

## 4. Roadmap (Post-Hackathon)
- **Dynamic New-Entity Creation:** Auto-create brand-new `Company`, `Drug`, `Executive`, and `ClinicalTrial` nodes during live ingestion when unrecognized entities appear in open-web documents.
- **Automated Feed Pollers:** Scheduled pipelines for ClinicalTrials.gov, SEC EDGAR, and medical conference abstract feeds.
- **Persistent Chat & Thread Management:** Save, resume, rename, and export multi-turn *Ask CuraThread* investigation threads across sessions.
