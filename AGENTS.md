# AGENTS.md — Build Governance & Guardrails

This repository is governed by [SPEC.md](./SPEC.md). Any AI coding agent or contributor working on **CuraThread** MUST follow these rules without exception.

---

## 1. Core Hackathon Constraints (Non-Negotiable)

1. **Relate Persistent Storage Only:**
   - Always connect to `./data/pharma_intel.rl` (`single file` mode) via `relate.connect(...)`.
   - NEVER use `:memory:` for application runtime or tests that verify persistence.
   - Ensure `./data/pharma_intel.rl` is generated, populated, and committed in the repository.
2. **No Mock Integrations:**
   - Every dashboard view, CLI briefing, chat answer, and ingestion action MUST execute real Cypher queries against Relate (`relate-db`).
   - Do not fake graph results with hardcoded JSON arrays in Python or JavaScript.
3. **Zero-Friction Reproducibility:**
   - Everything MUST run via `uv` (`uv run app.py`, `uv run pytest`) with zero external services (no Docker, no Neo4j server) and zero required API keys.
   - Any LLM or embedding integration (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `OLLAMA_MODEL`, `OLLAMA_EMBED_MODEL`) MUST be strictly optional with a full deterministic offline fallback.
4. **100% Public / Non-Proprietary Data:**
   - Only use public pharma/biotech facts (e.g., public GLP-1/metabolic companies, trials, and conferences) plus the fictional focal asset `CT-101`.

---

## 2. Spec Alignment & Code Quality

- Follow the exact node labels, relationship types, and Cypher contracts defined in `SPEC.md`.
- Strictly follow [docs/04-ui-design-spec.md](./docs/04-ui-design-spec.md) for all web UI design tokens, typography scale, button copy (2–3 words max), human-readable label mappings, entity color palette, and per-page layouts.
- Keep all Cypher queries parameterized (`$param`), never string-interpolating user input into Cypher.
- Enforce input safety (block hate speech/prompt-injection) and domain-scope guardrails in `agent.py` (`answer_question`), and pin `embeddings.py` to 384-dim L2-normalized vectors.
- Preserve temporal integrity: never overwrite historical `SignalClaim` nodes; always create a new `SignalClaim` and link `[:SUPERSEDES]` or `[:CONTRADICTS]`.
- Keep functions small, modular, and testable (`db.py`, `seed.py`, `ingest.py`, `agent.py`, `web.py`).

---

## 3. Verification & Submission Checklist

Before declaring the build complete, the agent MUST:
1. Run `uv run python -m curathread.seed` and confirm `./data/pharma_intel.rl` is created cleanly.
2. Run `uv run pytest` and verify all tests pass with zero failures or skipped assertions.
3. Run `uv run app.py` and verify both the CLI briefing output and the local web server (`http://127.0.0.1:8000`) respond cleanly.
4. Generate/update `README.md` strictly following the required hackathon template in `SPEC.md` Section 6, citing only verified commands, file paths, and observed behavior.
