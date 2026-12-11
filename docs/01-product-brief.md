# Product Brief: CuraThread

> **One-Line Pitch:** A local-first, temporal competitive intelligence graph built on Relate by Neo4j that tracks evolving clinical trials, leadership shifts, and conflicting market signals around a focal drug.

---

## 1. Idea & Background

In biopharma, competitive intelligence (CI) is a high-stakes, multi-hop problem. A team developing a single pipeline asset must continuously monitor dozens of competing drugs across:
- **Scientific & Clinical Axes:** Mechanism of Action (MoA), Indication, Route of Administration (RoA), and Clinical Trial phases/readouts.
- **Commercial & Corporate Axes:** Sponsor companies, executive leadership (CEOs, CMOs), revenue/sales estimates, prescriber uptake, and supply bottlenecks.
- **Event Streams:** Medical conference presentations (e.g., ADA, EASD, ObesityWeek), press releases, regulatory filings, and earnings calls.

Traditional CI platforms ingest these documents into flat keyword indexes or vector databases. While they can retrieve isolated snippets (*"What did Company X say at ADA?"*), they fail to connect **how entities relate** and **how facts evolve over time**.

**CuraThread** (built for the *Relate by Neo4j Hackathon — Theme: "Context, Connected"*) solves this by modeling pharma competitive intelligence as an **embedded, temporal, epistemic knowledge graph**.

---

## 2. Target Users

1. **Primary User — Biotech CI Director / Clinical Strategy Lead:**
   - Needs an immediate, citation-backed view of how competitor updates affect their focal pipeline asset.
   - Wants to spot class-wide safety signals, leadership transitions, and discrepancies between conference hype and commercial/trial reality.
2. **Secondary User — AI Research & Strategy Agents:**
   - Need deterministic, non-stale context packets (latest truth + historical provenance) rather than raw text chunks that mix outdated 2022 facts with 2026 updates.

---

## 3. Problem & Product Discovery

### Why Flat Search & Vector RAG Break in Pharma CI
1. **The Stale-Fact Trap (Temporal Blindness):**
   - Ask *"Who is the CEO of Rival Biotech X?"* or *"What phase is Drug Y in?"* Vector search retrieves both the 2022 press release and the 2025 update with high semantic similarity, causing agents to hallucinate or hedge.
2. **Hidden Multi-Hop Contagion:**
   - A competitor's Phase 2 trial reports high GI discontinuation for *Drug A*. Flat search doesn't automatically surface that *Drug A* shares the exact same **MoA + Oral Route of Administration** as your focal asset, or that its sponsor's **CEO** previously led another company that shelved a similar program.
3. **Unresolved Cross-Source Contradictions:**
   - A conference poster highlights *"favorable tolerability in subgroup analysis,"* while a subsequent quarterly earnings call or registry update reveals *"dose-reduction or manufacturing constraints."* Without explicit `CONTRADICTS` and `CORROBORATES` links, analysts miss the divergence.

---

## 4. Domain Scope (100% Open Web Public Data)

CuraThread uses **100% public, non-proprietary market data** centered on the **GLP-1 / Metabolic (Obesity, T2D, MASH)** competitive landscape (e.g., Novo Nordisk, Eli Lilly, Amgen, Roche/Carmot, Viking Therapeutics, Structure Therapeutics, Zealand Pharma), anchored on a fictional focal candidate: **CT-101** (*Oral GLP-1/GIP Dual Agonist for Obesity & MASH*).
