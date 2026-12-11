# CuraThread

A local-first, temporal pharma competitive intelligence graph built on Relate by Neo4j that tracks evolving clinical trials, leadership shifts, and conflicting market signals around a focal drug.

**Demo Video:** https://youtu.be/X09PM1tQvK4

## Use case

In biopharma competitive intelligence (CI), flat keyword search and standard vector RAG break on two critical failure modes: returning stale historical facts alongside current updates (the stale-fact trap) and missing multi-hop connections across Mechanism of Action (`MoA`), `Indication`, `RouteOfAdmin`, sponsor `Company`, and `Executive` leadership.

CuraThread anchors on a fictional focal pipeline asset (**CT-101**, an oral GLP-1/GIP dual agonist for Obesity & MASH by *CuraBio Therapeutics*) surrounded by 100% public GLP-1/metabolic market data, and provides four connected workflows:

1. **Competitive Landscape:** Graph-first Cytoscape.js radar with hover-revealed relationships, color-coded entity filters, and slide-over **Entity Dossiers** (including 6-field `ClinicalTrial` snapshots and on-demand `History & Sources`).
2. **Ask CuraThread:** Multi-turn conversational Q&A across 12 intelligence categories combining deterministic Cypher 25 traversals, Relate Hybrid Vector Search (`claim_embedding`), and `Focus in Graph` subgraph isolation.
3. **Needs Attention (Human-in-the-Loop Curator Triage):** Side-by-side comparison for open cross-source conflicts (`CONTRADICTS`) where a human curator resolves the authoritative source—persisting `[:SUPERSEDES]` directly into Relate.
4. **Market Feed & Relate Inspector:** Publish staged or custom market updates with Relate-backed deduplication (`Published` vs. `Needs Attention`) alongside live graph metrics and a read-only Cypher 25 playground.

## How it uses Relate

- Mode: single file
- Why this mode: Single-file persistence (`./data/pharma_intel.rl`) lets any user or judge clone the repository and run live Cypher 25 queries immediately via `uv` with zero external database servers, Docker containers, or required API keys—while persisting live-ingested updates and curator resolutions across restarts.
- What the graph models:
  - **Scientific & Corporate Entities:** `Drug`, `MoA`, `Indication`, `RouteOfAdmin`, `Company`, `Executive`, `ClinicalTrial`, `ConferenceReport`, `NewsEvent`, and `CommercialMetric` connected via `HAS_MOA`, `TARGETS_INDICATION`, `ADMINISTERED_VIA`, `DEVELOPS`, `EVALUATED_IN`, `LEADS`, `PREVIOUSLY_AT`, `DISCUSSES`, `MENTIONS`, `REPORTED`, and `FOR_DRUG`.
  - **Temporal & Epistemic Claims + Hybrid Vector Index:** `SignalClaim` nodes (with 384-dim L2-normalized `embedding` vectors indexed via `CREATE VECTOR INDEX claim_embedding`) linked via `ASSERTS` and `ABOUT`, with `[:SUPERSEDES {reason, changed_at}]`, `[:CONTRADICTS {dimension, status, resolved_by, resolved_at, resolution_note}]`, and `[:CORROBORATES]` edges for zero-stale-fact resolution (`WHERE NOT ()-[:SUPERSEDES]->(c)`).
  - **Competitive Proximity Formula:** Competitors are ranked against `CT-101` by multi-hop structural overlap:

    ```text
    proximity_score = (shared_moas * 3) + (shared_indications * 2) + (shared_routes * 2)
    ```

```mermaid
flowchart LR
    Feed["Market Feed / data/raw_corpus"] --> Ingest["ingest.py (LLM or Deterministic)"]
    Ingest -->|"SUPERSEDES / CONTRADICTS"| Store[("Relate Single-File Store: data/pharma_intel.rl")]
    Store -->|"Cypher 25 + claim_embedding SEARCH"| Ask["Ask CuraThread & Landscape Radar"]
    Store -->|"Open CONTRADICTS"| Curator["Needs Attention (Human Curator)"]
    Curator -->|"Persists SUPERSEDES"| Store
```

## Setup and run

### Prerequisites
- Python `>= 3.11`
- [`uv`](https://docs.astral.sh/uv/) package manager
- Optional: Local Ollama (`OLLAMA_MODEL`, `OLLAMA_EMBED_MODEL`), `GEMINI_API_KEY`, or `OPENAI_API_KEY` *(CuraThread runs 100% deterministically offline when none are set)*

### Install and Run (Zero-Key Judge Mode)
```bash
uv sync
uv run app.py
```

`uv run app.py` prints the Rich Morning Competitive Intelligence Briefing in your terminal and launches the Daylight Clinical Workbench at `http://127.0.0.1:8000`.

### Optional Local AI Mode (Ollama)
```powershell
ollama pull gemma4:e4b
ollama pull nomic-embed-text
$env:OLLAMA_MODEL="gemma4:e4b"
$env:OLLAMA_EMBED_MODEL="nomic-embed-text"
uv run app.py
```

### Rebuild Store or Run Tests
```bash
uv run python -m curathread.seed
uv run pytest
```

## Where the data lives

- Persistent Relate single-file store: `./data/pharma_intel.rl`
- Public unstructured corpus & staged live-ingestion documents: `./data/raw_corpus/`
- Product & design documentation: `./docs/` and `./SPEC.md`
