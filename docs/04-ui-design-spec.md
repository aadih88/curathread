# UI Design System & Page-by-Page Specification (`CuraThread`)

This document is the **single source of truth** for CuraThread's visual design, typography, component standards, and per-page UX in `src/curathread/web.py`. All UI implementation MUST follow these tokens and rules verbatim.

---

## 1. Design Tokens (Minimalist Daylight Clinical Workbench)

```css
:root {
  /* Surfaces */
  --bg-canvas: #FAFAFA;
  --bg-sidebar: #F4F5F7;
  --bg-card: #FFFFFF;
  --bg-glass: rgba(255, 255, 255, 0.90);
  --bg-subtle: #F8FAFC;

  /* Borders & Shadows */
  --border-hairline: rgba(15, 23, 42, 0.08);
  --border-strong: rgba(15, 23, 42, 0.16);
  --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.04);
  --shadow-float: 0 8px 24px rgba(15, 23, 42, 0.08);

  /* Ink */
  --text-primary: #0F172A;
  --text-secondary: #475569;
  --text-muted: #64748B;

  /* Brand & Accents */
  --accent: #0284C7;
  --accent-indigo: #4F46E5;
  --accent-soft: rgba(2, 132, 199, 0.10);

  /* Typography */
  --font-display: 'Plus Jakarta Sans', 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  --font-mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;

  /* Radii */
  --radius-sm: 6px;
  --radius-md: 10px;
  --radius-lg: 14px;
  --radius-pill: 999px;
}
```

### 1.0 Brand Lockup & Logo Mark (Sidebar Header)
- **Logo Mark:** Inline 32×32px SVG squircle (`linear-gradient(135deg, #0284C7, #4F46E5)`) depicting a **3-node connected graph thread** (two sky/white nodes + one amber focal node connected by a crisp curved thread) — zero external image dependencies.
- **Wordmark:** `font-family: var(--font-display); font-size: 17px; font-weight: 800; letter-spacing: -0.03em;` with `Cura` in `#0F172A` and `Thread` in `#0284C7` (or gradient `#0284C7 → #4F46E5`).
- **Subtitle:** `CLINICAL INTELLIGENCE` in `10px`, `font-weight: 600`, `letter-spacing: 0.08em`, uppercase, `#64748B`.

### 1.1 Strict Typography Scale
- **Page Title (`h1`):** `22px`, `font-weight: 700`, `letter-spacing: -0.02em`, `--text-primary`
- **Section / Card Title (`h2`):** `16px`, `font-weight: 600`, `--text-primary`
- **Body / Statement / Quote:** `14px`, `font-weight: 400`, `line-height: 1.55`, `--text-primary`
- **Metadata / Source Line / Table Label:** `12px`, `font-weight: 500`, `--text-muted`
- **Micro Uppercase / Badge / Pill:** `11px`, `font-weight: 600`, `letter-spacing: 0.04em`

---

## 2. Global Component Rules (Mandatory)

1. **Short Button Copy (Max 2–3 Words):**
   - Primary/Secondary buttons MUST have `height: 36px; padding: 0 14px; font-size: 13px; font-weight: 600; border-radius: 8px; white-space: nowrap;`.
   - Compact inline buttons (`Focus in Graph`): `height: 28px; padding: 0 10px; font-size: 12px;`.
   - Approved labels: **`Ask`**, **`Confirm`**, **`Keep Watching`**, **`Publish Update`**, **`Run Cypher`**, **`Focus in Graph`**, **`Reset Graph`**, **`Close`**.
2. **No Raw Technical Jargon or Filenames in Analyst Views:**
   - Never render `TRIAL_PHASE`, `LEADERSHIP`, `EVALUATED_IN`, `HAS_MOA`, or `*.txt` filenames in analyst-facing cards.
   - Always map through `HUMAN_LABELS`:
     - `TRIAL_PHASE` → `Clinical Trial Phase`
     - `LEADERSHIP` → `Executive Leadership`
     - `SAFETY` → `Safety & Tolerability`
     - `EFFICACY` → `Clinical Efficacy`
     - `COMMERCIAL` → `Commercial & Sales`
     - `SUPPLY` → `Supply & Manufacturing`
     - `DEVELOPS` → `Developed By`
     - `HAS_MOA` → `Mechanism`
     - `ADMINISTERED_VIA` → `Delivery Route`
     - `TARGETS_INDICATION` → `Indication`
     - `EVALUATED_IN` → `Clinical Trial`
     - `LEADS` → `Leads`
3. **No Redundant Badges:**
   - Do not repeat the page title as a badge inside cards (e.g., no `NEEDS ATTENTION` pill on cards inside the *Needs Attention* page).

---

## 3. Entity Color Palette & Legend

Every node type MUST have its own distinct, consistent color across the Cytoscape canvas, filter pills, and dossier badges:

| Entity Type | Hex Color | Filter Pill Label |
| :--- | :--- | :--- |
| Focal Drug (`CT-101`) | `#D97706` (Amber) | `Drugs` |
| Competitor `Drug` | `#0284C7` (Sky Blue) | `Drugs` |
| `Company` | `#7C3AED` (Violet) | `Companies` |
| `Executive` (Leader) | `#DB2777` (Rose) | `Leaders` |
| `MoA` | `#059669` (Emerald) | `MoAs` |
| `Indication` | `#0D9488` (Teal) | `Indications` |
| `RouteOfAdmin` | `#4F46E5` (Indigo) | *(grouped under Drugs/Dossier)* |
| `ClinicalTrial` | `#475569` (Slate) | `Trials` |

---

## 4. Page-by-Page Blueprint

### Page 1: Competitive Landscape (Graph-First Hero)
- **Canvas:** Full-bleed dotted-grid `#FAFAFA` (`radial-gradient(#CBD5E1 1px, transparent 1px)` at `20px` spacing).
- **Graph Sizing & Spacing:**
  - Node sizes: `34px–48px` (`CT-101` = `48px`), `font-size: 12.5px`, crisp white label background pill.
  - Layout: Cytoscape `cose` with generous spacing (`nodeRepulsion: 450000`, `idealEdgeLength: 150`, `nodeOverlap: 40`, `componentSpacing: 110`, `padding: 60`) AND initial zoom/pan centered comfortably on `CT-101` so labels are immediately readable without manual zooming.
  - **Hover-Only Edge Labels:** Thin curved edges by default; hovering an edge reveals its human-readable relationship pill; hovering/clicking a node highlights its 1-hop neighborhood and dims unrelated nodes (`opacity: 0.2`).
- **Top-Left Search (`⌘K`):** `width: 320px; padding-right: 48px;` so placeholder text is never clipped. Typing filters/highlights matching nodes in real time; pressing `Enter` centers/zooms on the top match and opens its Entity Dossier.
- **Top-Right Filter Pills:** `All | Drugs | Companies | Leaders | MoAs | Indications | Trials` (with matching color dots). Clicking any specific filter pill ALSO opens a clean **Filtered Entity Directory** in the right drawer so the user can browse and click any filtered entity directly.
- **Bottom-Left *Closest Rivals* Card:** Non-wrapping `Score N` pill (`white-space: nowrap; flex-shrink: 0;`) and `min-width: 0; flex: 1;` on the drug/sponsor column.
- **Right Slide-Over *Entity Dossier* Drawer (`380px`):**
  - Header: Entity Name (`16px/700`), Type/Phase/Modality pills, `Close` button.
  - **Trial Snapshot (for `ClinicalTrial` nodes):** Clean 2-column table showing `NCT ID`, `Phase`, `Status`, `Enrolled`, `Primary Endpoint`, and `Readout`.
  - **Current Verified Facts:** Clean cards with human-readable category tags (`Clinical Trial Phase`, etc.).
  - **Connected Entities (Grouped 2-Column Key-Value Table):** NO pill stack! Group into clean rows: `Sponsor`, `Mechanism`, `Delivery`, `Indications`, `Clinical Trials`, `Leadership` with clickable entity links.
  - **Expandable `History & Sources` Accordion.**

### Page 2: Ask CuraThread
- **Header & Search:** `22px` title, wide input + `Ask` button (`36px`), preset question chips.
- **Briefing Card:**
  - Subtle `Verified Briefing` badge + `16px/600` summary sentence.
  - Clean fact rows: top-left `12px/600` human-readable category + status (`Clinical Trial Phase • Current`), top-right compact `Focus in Graph` button (`28px`), `14px` body statement, and `12px` muted source/date footer (`Source: Amgen MARITIME Release • 2025-03-10`) — **never** oversized blue source pills.
  - **Focused Subgraph Action:** Clicking `Focus in Graph` switches to *Competitive Landscape*, isolates ONLY `CT-101` + the target entity + its 1-hop neighborhood, zooms to fit, and shows a `"Focused Subgraph • Reset Graph"` pill.
  - Collapsible `Why this changed (Source History)` and `Relate Cypher vs. Keyword Search` accordions.

### Page 3: Needs Attention (Curator Triage)
- **Header:** `22px` title + segmented control (`Open (N) | Monitoring (M) | Resolved (R)`).
- **Triage Cards:**
  - Card Header: Entity Name (`16px/700`) + Topic (`13px` muted) on left; `Impacts CT-101` subtle amber text on right. **NO** redundant `NEEDS ATTENTION` pill.
  - Side-by-Side `VS` Source Cards: Clean radio circle (`○` / `✓`) + `Source A • Date` on top-left (NO `"Click to select"` text!), source name (`12px` muted), and `14px` quote text. Clicking a card selects it (`2px solid #4F46E5` border + `✓`).
  - Footer Bar: Rationale input (`Add curator note — required to Keep Watching, optional when resolving`) + **`Keep Watching`** (disabled/muted until rationale text is typed, activates when non-empty) + **`Confirm`** (disabled until Source A or B is selected).

### Page 4: Market Feed & Relate Inspector
- **Left Card (*Add Market Update*):**
  - Clean 3-step instructions (`12px` muted).
  - Clickable **Sample Update Cards** showing clean `13px` title + `11px` category pill (`Phase Update`, `Safety Signal`) — **no raw `.txt` filenames**.
  - Side-by-side `Source Title` + `Date` inputs, raw text area, and **`Publish Update`** button (`36px`, disabled as `Publishing...` with inline progress text while in-flight).
  - Slim 1-line confirmation banner on publish + standardized **Processed & Flagged Updates** cards (`13px` title, `11px` status pill, right-aligned `.btn.compact` `Focus in Graph` / `Review` button).
- **Right Card (*Relate Inspector*):**
  - 4 clean metric tiles (`Nodes`, `Relationships`, `Superseded`, `Open Conflicts`).
  - Preset query chips + monospace Cypher editor + **`Run Cypher`** button (`36px`).
  - Formatted HTML results table with row count and execution timing (`ms`).
