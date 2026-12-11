# CuraThread

A local-first, temporal pharma competitive intelligence graph built on Relate by Neo4j that tracks evolving clinical trials, leadership shifts, and conflicting market signals around a focal drug.

**Demo Video:** https://youtu.be/X09PM1tQvK4

## Use case

In biopharma competitive intelligence (CI), flat keyword search and vector RAG break on two critical failure modes: returning stale historical facts alongside current updates (the stale-fact trap) and missing multi-hop connections across Mechanism of Action (`MoA`), `Indication`, `RouteOfAdmin`, sponsor `Company`, and `Executive` leadership. CuraThread anchors on a focal pipeline asset (**CT-101**, an oral GLP-1/GIP dual agonist for Obesity & MASH) and models mutable intelligence as `SignalClaim` nodes linked by `[:SUPERSEDES]`, `[:CONTRADICTS]`, and `[:CORROBORATES]` so teams always get verified latest truth, full chronological audit trails, and cross-source conflict detection.

## How it uses Relate

- Mode: single file
- Why this mode: Single-file persistence (`./data/pharma_intel.rl`) lets any user or judge clone the repository and run live Cypher 25 queries immediately via `uv` with zero external database servers, Docker containers, or required API keys—while persisting live-ingested updates across restarts.
- What the graph models:
  - **Scientific & Corporate Entities:** `Drug`, `MoA`, `Indication`, `RouteOfAdmin`, `Company`, `Executive`, `ClinicalTrial`, `ConferenceReport`, `NewsEvent`, and `CommercialMetric` connected via `HAS_MOA`, `TARGETS_INDICATION`, `ADMINISTERED_VIA`, `DEVELOPS`, `EVALUATED_IN`, `LEADS`, `PREVIOUSLY_AT`, `DISCUSSES`, `MENTIONS`, `REPORTED`, and `FOR_DRUG`.
  - **Temporal & Epistemic Claims + Hybrid Vector Index:** `SignalClaim` nodes (with 384-dim `embedding` vectors indexed via `CREATE VECTOR INDEX claim_embedding`) linked via `ASSERTS` and `ABOUT`, with `[:SUPERSEDES {reason, changed_at}]`, `[:CONTRADICTS {dimension, status, resolved_by, resolved_at, resolution_note}]`, and `[:CORROBORATES]` edges for zero-stale-fact resolution (`WHERE NOT ()-[:SUPERSEDES]->(c)`).

## Setup and run

### Prerequisites
- Python `>= 3.11`
- [`uv`](https://docs.astral.sh/uv/) package manager
- Optional: `OLLAMA_MODEL` / `OLLAMA_EMBED_MODEL` (`OLLAMA_BASE_URL` defaults to `http://localhost:11434`), `GEMINI_API_KEY`, or `OPENAI_API_KEY` (CuraThread runs 100% deterministically offline when none are set)

### Install and Run
```bash
uv sync
uv run app.py
```

`uv run app.py` prints the Rich Morning Competitive Intelligence Briefing in your terminal and launches the Daylight Clinical Workbench (`Competitive Landscape`, `Ask CuraThread`, `Needs Attention`, and `Market Feed & Relate Inspector`) at `http://127.0.0.1:8000`.

To rebuild the persistent graph from scratch or run the automated test suite:
```bash
uv run python -m curathread.seed
uv run pytest
```

## Where the data lives

- Persistent Relate single-file store: `./data/pharma_intel.rl`
- Public unstructured corpus & staged live-ingestion documents: `./data/raw_corpus/`
