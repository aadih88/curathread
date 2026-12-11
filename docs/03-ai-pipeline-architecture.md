# AI & LLM Pipeline Architecture

CuraThread is designed as an **AI-native graph system** where LLMs handle unstructured-to-graph extraction and natural-language synthesis, while **Relate** serves as the deterministic, persistent source of truth.

---

## 1. Graph Generation Pipeline (Unstructured Open Web -> Relate)

```mermaid
flowchart TD
    Raw["Raw Open-Web Docs (Press Releases, Abstracts, Trials, Earnings)"] --> Mode{"LLM API Key Present?"}
    Mode -->|Yes: Live AI Extractor| LLM["LLM Entity & Claim Extractor (JSON Schema)"]
    Mode -->|No: Zero-Key Mode| Det["Deterministic Structured Parser + Pre-Staged Corpus"]
    LLM --> Resolve["Entity Resolution & Temporal Classifier"]
    Det --> Resolve
    Resolve -->|"State Update"| Sup["Create Claim + [:SUPERSEDES] Old Claim"]
    Resolve -->|"Conflicting Evidence"| Con["Create Claim + [:CONTRADICTS] Claim"]
    Resolve -->|"Aligned Evidence"| Cor["Create Claim + [:CORROBORATES] Claim"]
    Sup --> DB[("Relate: data/pharma_intel.rl")]
    Con --> DB
    Cor --> DB
```

### How It Works in Design (and Video Demo)
1. **Unstructured Ingestion:** Raw text from clinical trial registries, medical conference posters, earnings transcripts, and news releases enters `ingest.py`.
2. **Structured Extraction:** An LLM extracts typed entities (`Drug`, `Company`, `Executive`, `ClinicalTrial`, `MoA`, `RouteOfAdmin`, `Indication`) and atomic `SignalClaim` statements with `valid_from` dates and polarity (`Positive`, `Risk`, `Mixed`, `Neutral`).
3. **Temporal & Epistemic Linking:** Before inserting, the pipeline queries Relate for existing active claims on the same `(entity, claim_type)` and classifies the relationship:
   - `SUPERSEDES` if the new claim updates a mutable state (CEO, Trial Phase, Guidance).
   - `CONTRADICTS` if the new claim opposes an active claim from another source.
   - `CORROBORATES` if it independently confirms an active claim.

### Why Zero-Key Mode Still Works Authentically
- The repository ships with the **raw unstructured corpus** (`data/raw_corpus/`) and the **pre-populated Relate store** (`data/pharma_intel.rl`) already generated from it.
- During offline judging, **"Simulate Live Ingestion"** uses the deterministic parser on staged or pasted documents to write real `SignalClaim` nodes and `SUPERSEDES`/`CONTRADICTS` edges directly into `data/pharma_intel.rl`.

---

## 2. Agent Querying Pipeline (Natural Language -> Connected Context)

1. **Question Routing & Hybrid Vector GraphRAG:**
   - **With LLM / Local Ollama (`GEMINI_API_KEY`, `OPENAI_API_KEY`, or `OLLAMA_MODEL`):** The Chat Agent translates questions into Cypher 25, executes against `data/pharma_intel.rl`, and synthesizes a cited executive summary.
   - **Fuzzy Semantic Search (Relate Native Vector Index):** For open-ended questions without a named entity (e.g., *"Which drugs had GI nausea dropouts?"*), `embeddings.py` generates a 384-dim vector (via Ollama/Gemini/OpenAI or deterministic offline semantic fallback) and runs Relate's `SEARCH c IN (VECTOR INDEX claim_embedding FOR $vector WHERE c.is_current = true LIMIT $k) SCORE AS score`—combining semantic recall with temporal graph filtering in one query.
   - **Without LLM Key (Zero-Key Judge Mode):** The Intent-to-Cypher Router + Relate Hybrid Vector Search + Context Assembler run 100% offline with zero external dependencies.
2. **Flat Search vs. Connected Graph Comparison:**
   - Every query response can display *why* flat vector/keyword search would fail on that question (e.g., returning both the 2023 and 2026 CEOs) vs. how Relate resolves the `SUPERSEDES` chain deterministically.
