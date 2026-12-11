"""FastAPI backend and 2026 Minimalist Daylight Clinical Workbench UI for CuraThread."""

from __future__ import annotations

import time
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from curathread.agent import answer_question
from curathread.db import (
    get_all_timelines,
    get_contradictions,
    get_corroborations,
    get_entity_dossier,
    get_focal_competitive_radar,
    get_graph_snapshot,
    get_latest_truth,
    get_resolved_contradictions,
    get_stats,
    get_supersedes_timeline,
    resolve_contradiction,
    run_readonly_cypher,
)
from curathread.ingest import ingest_document, list_staged_corpus_files

app = FastAPI(title="CuraThread", version="0.5.0")


class AskRequest(BaseModel):
    question: str
    history: list[dict[str, str]] = []


class IngestRequest(BaseModel):
    raw_text: str
    source_title: str | None = None
    source_date: str | None = None


class CypherRequest(BaseModel):
    cypher: str
    params: dict[str, Any] | None = None


class CuratorResolveRequest(BaseModel):
    claim_a_id: str
    claim_b_id: str
    decision: Literal["accept_a", "accept_b", "monitoring"]
    note: str = ""


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return {"status": "ok", "stats": get_stats()}


@app.get("/api/radar")
def api_radar() -> dict[str, Any]:
    return {
        "radar": get_focal_competitive_radar(),
        "graph": get_graph_snapshot(),
        "stats": get_stats(),
    }


@app.get("/api/truth/{target_name}")
def api_truth(target_name: str) -> dict[str, Any]:
    return {
        "target": target_name,
        "latest_truth": get_latest_truth(target_name),
        "timeline": get_supersedes_timeline(target_name),
    }


@app.get("/api/dossier/{entity_name}")
def api_dossier(entity_name: str) -> dict[str, Any]:
    return get_entity_dossier(entity_name)


@app.get("/api/timelines")
def api_timelines() -> dict[str, Any]:
    return {"timelines": get_all_timelines()}


@app.get("/api/contradictions")
def api_contradictions() -> dict[str, Any]:
    return {
        "contradictions": get_contradictions(),
        "corroborations": get_corroborations(),
    }


@app.get("/api/curator/queue")
def api_curator_queue() -> dict[str, Any]:
    history = get_resolved_contradictions()
    return {
        "open": get_contradictions(),
        "monitoring": [h for h in history if h["status"] == "MONITORING"],
        "resolved": [h for h in history if h["status"] == "RESOLVED"],
        "history": history,
        "stats": get_stats(),
    }


@app.post("/api/curator/resolve")
def api_curator_resolve(req: CuratorResolveRequest) -> dict[str, Any]:
    try:
        resolution = resolve_contradiction(
            claim_a_id=req.claim_a_id,
            claim_b_id=req.claim_b_id,
            decision=req.decision,
            note=req.note,
        )
        history = get_resolved_contradictions()
        return {
            "resolution": resolution,
            "open": get_contradictions(),
            "monitoring": [h for h in history if h["status"] == "MONITORING"],
            "resolved": [h for h in history if h["status"] == "RESOLVED"],
            "history": history,
            "stats": get_stats(),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/ask")
def api_ask(req: AskRequest) -> dict[str, Any]:
    try:
        return answer_question(req.question, history=req.history)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/corpus")
def api_corpus() -> dict[str, Any]:
    return {"files": list_staged_corpus_files()}


@app.post("/api/ingest")
def api_ingest(req: IngestRequest) -> dict[str, Any]:
    try:
        result = ingest_document(
            raw_text=req.raw_text,
            source_title=req.source_title,
            source_date=req.source_date,
        )
        result["stats"] = get_stats()
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/cypher")
def api_cypher(req: CypherRequest) -> dict[str, Any]:
    try:
        t0 = time.perf_counter()
        rows = run_readonly_cypher(req.cypher, params=req.params)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {"count": len(rows), "elapsed_ms": elapsed_ms, "rows": rows}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return _HTML_PAGE


_HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>CuraThread — Clinical Competitive Intelligence Workbench</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&family=Plus+Jakarta+Sans:wght@700;800&display=swap" rel="stylesheet" />
  <script src="https://unpkg.com/cytoscape@3.30.2/dist/cytoscape.min.js"></script>
  <style>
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

      /* Status */
      --focal: #D97706;
      --focal-soft: rgba(217, 119, 6, 0.12);
      --green: #16A34A;
      --green-soft: rgba(22, 163, 74, 0.10);
      --red: #DC2626;
      --red-soft: rgba(220, 38, 38, 0.10);

      /* Typography */
      --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      --font-mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;

      /* Radii */
      --radius-sm: 6px;
      --radius-md: 10px;
      --radius-lg: 14px;
      --radius-pill: 999px;
    }

    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: var(--font-sans);
      font-size: 14px;
      line-height: 1.55;
      background: var(--bg-canvas);
      color: var(--text-primary);
      display: flex;
      min-height: 100vh;
      overflow-x: hidden;
    }
    code, pre, .mono { font-family: var(--font-mono); }

    /* Typography Scale */
    h1.page-title { margin: 0 0 6px; font-size: 22px; font-weight: 700; letter-spacing: -0.02em; color: var(--text-primary); }
    h2.card-title { margin: 0 0 6px; font-size: 16px; font-weight: 600; color: var(--text-primary); }
    .meta-text { font-size: 12px; font-weight: 500; color: var(--text-muted); }
    .micro-badge {
      display: inline-flex; align-items: center; gap: 4px;
      font-size: 11px; font-weight: 600; letter-spacing: 0.04em;
      padding: 2px 8px; border-radius: var(--radius-pill);
      border: 1px solid var(--border-hairline); background: var(--bg-subtle); color: var(--text-secondary);
      white-space: nowrap;
    }
    .micro-badge.pos { background: var(--green-soft); color: var(--green); border-color: rgba(22,163,74,0.28); }
    .micro-badge.focal { background: var(--focal-soft); color: var(--focal); border-color: rgba(217,119,6,0.3); }

    /* Mandatory Global Button Rules */
    .btn {
      height: 36px; padding: 0 14px; font-size: 13px; font-weight: 600;
      border-radius: 8px; white-space: nowrap; cursor: pointer;
      display: inline-flex; align-items: center; justify-content: center;
      border: 1px solid var(--text-primary); background: var(--text-primary); color: #FFFFFF;
      transition: opacity 0.14s ease, background 0.14s ease;
    }
    .btn:disabled { opacity: 0.4; cursor: not-allowed; }
    .btn.primary { background: var(--accent); border-color: var(--accent); color: #FFFFFF; }
    .btn.secondary { background: var(--bg-card); border-color: var(--border-strong); color: var(--text-primary); }
    .btn.confirm { background: var(--accent-indigo); border-color: var(--accent-indigo); color: #FFFFFF; }
    .btn.watch { background: var(--focal-soft); border-color: rgba(217,119,6,0.35); color: #92400E; }
    .btn.compact { height: 28px; padding: 0 10px; font-size: 12px; }

    /* Left-Rail Sidebar */
    .sidebar {
      width: 244px; flex-shrink: 0; background: var(--bg-sidebar);
      border-right: 1px solid var(--border-hairline);
      display: flex; flex-direction: column; justify-content: space-between;
      padding: 18px 14px; position: sticky; top: 0; height: 100vh;
    }
    .brand { display: flex; align-items: center; gap: 11px; padding: 4px 8px 16px; border-bottom: 1px solid var(--border-hairline); }
    .brand-dot {
      width: 32px; height: 32px; border-radius: 9px; flex-shrink: 0;
      background: linear-gradient(135deg, #0284C7, #4F46E5);
      box-shadow: 0 2px 6px rgba(2, 132, 199, 0.25);
      display: grid; place-items: center;
    }
    .brand-name {
      font-family: 'Plus Jakarta Sans', 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
      font-size: 17px; font-weight: 800; letter-spacing: -0.03em; line-height: 1.1; color: #0F172A;
    }
    .brand-accent {
      background: linear-gradient(135deg, #0284C7, #4F46E5);
      -webkit-background-clip: text; -webkit-text-fill-color: transparent; color: #0284C7;
    }
    .brand-sub {
      font-size: 10px; color: #64748B; font-weight: 600;
      letter-spacing: 0.08em; text-transform: uppercase; margin-top: 2px;
    }

    .nav-list { display: flex; flex-direction: column; gap: 4px; margin-top: 14px; }
    .nav-btn {
      width: 100%; border: 1px solid transparent; background: transparent; color: var(--text-secondary);
      padding: 9px 11px; border-radius: var(--radius-md); font-size: 13px; font-weight: 600;
      display: flex; align-items: center; justify-content: space-between; cursor: pointer; text-align: left;
    }
    .nav-btn:hover { background: rgba(15, 23, 42, 0.04); color: var(--text-primary); }
    .nav-btn.active { background: var(--bg-card); color: var(--text-primary); border-color: var(--border-hairline); box-shadow: var(--shadow-sm); }

    .badge-count {
      background: var(--red); color: #FFFFFF; border-radius: var(--radius-pill);
      padding: 1px 7px; font-size: 11px; font-weight: 700;
    }
    .badge-count.zero { background: var(--green-soft); color: var(--green); }

    .anchor-card {
      background: var(--bg-card); border: 1px solid var(--border-hairline); border-radius: var(--radius-md);
      padding: 11px 12px; cursor: pointer; box-shadow: var(--shadow-sm);
    }
    .anchor-card:hover { border-color: var(--focal); }

    /* Main Workspace */
    .workspace {
      flex: 1; min-width: 0; display: flex; flex-direction: column;
      background-color: var(--bg-canvas);
      background-image: radial-gradient(#CBD5E1 1px, transparent 1px);
      background-size: 20px 20px;
    }
    .topbar {
      height: 52px; padding: 0 22px; background: var(--bg-glass); backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border-hairline); display: flex; align-items: center; justify-content: space-between;
      position: sticky; top: 0; z-index: 20;
    }
    .topbar-title { font-size: 14px; font-weight: 600; color: var(--text-primary); }
    .topbar-metrics { display: flex; gap: 8px; flex-wrap: wrap; }
    .metric-chip {
      font-size: 12px; font-weight: 500; color: var(--text-muted); background: var(--bg-card);
      border: 1px solid var(--border-hairline); border-radius: var(--radius-pill); padding: 3px 10px;
    }
    .metric-chip strong { color: var(--text-primary); }

    .view { display: none; flex: 1; }
    .view.active { display: block; }
    .view-pad { max-width: 1160px; margin: 0 auto; padding: 24px; }

    /* Page 1: Graph Hero Canvas */
    .graph-stage { position: relative; width: 100%; height: calc(100vh - 52px); overflow: hidden; }
    #cy { width: 100%; height: 100%; }

    .hud-top {
      position: absolute; top: 14px; left: 16px; right: 16px; z-index: 10;
      display: flex; justify-content: space-between; align-items: center; gap: 10px; pointer-events: none; flex-wrap: wrap;
    }
    .hud-box {
      pointer-events: auto; background: var(--bg-glass); backdrop-filter: blur(12px);
      border: 1px solid var(--border-hairline); border-radius: var(--radius-md); box-shadow: var(--shadow-float);
      padding: 5px 8px; display: flex; align-items: center; gap: 4px; flex-wrap: wrap;
    }
    .search-wrap { position: relative; width: 320px; }
    .search-wrap input {
      border: none; background: transparent; outline: none; font-size: 13px; width: 100%;
      color: var(--text-primary); padding: 5px 48px 5px 6px;
    }
    .kbd-hint {
      position: absolute; right: 8px; top: 50%; transform: translateY(-50%);
      font-size: 11px; font-weight: 600; color: var(--text-muted);
      border: 1px solid var(--border-strong); border-radius: 5px; padding: 1px 6px; background: var(--bg-card);
    }
    .filter-pill {
      border: 1px solid transparent; background: transparent; color: var(--text-secondary);
      font-size: 12px; font-weight: 600; padding: 5px 9px; border-radius: 7px; cursor: pointer;
      display: inline-flex; align-items: center; gap: 5px;
    }
    .filter-pill:hover { background: rgba(15, 23, 42, 0.04); color: var(--text-primary); }
    .filter-pill.active { background: var(--text-primary); color: #FFFFFF; }
    .dot { width: 7px; height: 7px; border-radius: var(--radius-pill); display: inline-block; flex-shrink: 0; }

    .focus-banner {
      position: absolute; top: 64px; left: 50%; transform: translateX(-50%); z-index: 12;
      background: var(--text-primary); color: #FFFFFF; border-radius: var(--radius-pill); padding: 5px 14px;
      font-size: 12px; font-weight: 600; box-shadow: var(--shadow-float);
      display: none; align-items: center; gap: 10px;
    }
    .focus-banner.open { display: inline-flex; }
    .focus-banner button {
      background: rgba(255,255,255,0.18); color: #FFFFFF; border: none; border-radius: var(--radius-pill);
      padding: 3px 10px; font-size: 11px; font-weight: 600; cursor: pointer;
    }

    .hud-rivals {
      position: absolute; bottom: 16px; left: 16px; z-index: 10; width: 320px; max-height: 270px;
      overflow-y: auto; background: var(--bg-glass); backdrop-filter: blur(12px);
      border: 1px solid var(--border-hairline); border-radius: var(--radius-lg); box-shadow: var(--shadow-float); padding: 12px 14px;
    }
    .hud-rivals h3 { margin: 0 0 8px; font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; color: var(--text-muted); }
    .rival-row {
      display: flex; justify-content: space-between; align-items: center; gap: 10px;
      padding: 6px 8px; border-radius: 8px; cursor: pointer;
    }
    .rival-row:hover { background: var(--accent-soft); }
    .rival-info { min-width: 0; flex: 1; }
    .rival-name { font-size: 13px; font-weight: 600; color: var(--text-primary); }
    .rival-meta { font-size: 12px; color: var(--text-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .score-pill {
      white-space: nowrap; flex-shrink: 0; padding: 2px 9px; border-radius: var(--radius-pill);
      font-size: 11px; font-weight: 600; border: 1px solid var(--border-hairline); background: var(--bg-subtle); color: var(--text-primary);
    }

    .hud-controls {
      position: absolute; bottom: 16px; left: 50%; transform: translateX(-50%); z-index: 10;
      background: var(--bg-glass); backdrop-filter: blur(12px); border: 1px solid var(--border-hairline);
      border-radius: var(--radius-pill); box-shadow: var(--shadow-float); padding: 4px 8px; display: flex; gap: 4px;
    }
    .hud-controls button {
      border: none; background: transparent; color: var(--text-primary); font-size: 12px; font-weight: 600;
      padding: 5px 10px; border-radius: var(--radius-pill); cursor: pointer;
    }
    .hud-controls button:hover { background: rgba(15, 23, 42, 0.06); }

    /* Right Slide-Over Entity Dossier / Directory Drawer */
    .dossier-drawer {
      position: absolute; top: 66px; right: 16px; bottom: 16px; width: 380px; z-index: 15;
      background: var(--bg-glass); backdrop-filter: blur(16px); border: 1px solid var(--border-hairline);
      border-radius: var(--radius-lg); box-shadow: var(--shadow-float); padding: 18px; overflow-y: auto;
      display: none;
    }
    .dossier-drawer.open { display: block; }
    .dossier-kv { width: 100%; border-collapse: collapse; margin-top: 6px; }
    .dossier-kv th {
      width: 112px; font-size: 12px; font-weight: 500; color: var(--text-muted);
      padding: 6px 8px 6px 0; text-align: left; vertical-align: top; background: transparent; border-bottom: 1px solid var(--border-hairline);
    }
    .dossier-kv td {
      font-size: 13px; color: var(--text-primary); padding: 6px 0; border-bottom: 1px solid var(--border-hairline);
    }
    .entity-link {
      color: var(--accent); font-weight: 500; cursor: pointer; text-decoration: none;
    }
    .entity-link:hover { text-decoration: underline; }

    /* Cards, Inputs, Accordions */
    .card {
      background: var(--bg-card); border: 1px solid var(--border-hairline); border-radius: var(--radius-lg);
      padding: 20px; box-shadow: var(--shadow-sm); margin-bottom: 16px;
    }
    input[type="text"], input[type="date"], textarea {
      width: 100%; background: var(--bg-card); color: var(--text-primary); border: 1px solid var(--border-strong);
      border-radius: 8px; padding: 9px 12px; font-family: inherit; font-size: 14px;
    }
    textarea.mono { font-family: var(--font-mono); font-size: 12px; }
    .chips { display: flex; gap: 7px; flex-wrap: wrap; margin: 12px 0; }
    .chip {
      background: var(--bg-card); border: 1px solid var(--border-strong); color: var(--text-secondary);
      border-radius: var(--radius-pill); padding: 5px 12px; font-size: 12px; font-weight: 500; cursor: pointer;
    }
    .chip:hover { border-color: var(--accent); color: var(--accent); }

    details {
      background: var(--bg-subtle); border: 1px solid var(--border-hairline); border-radius: var(--radius-md);
      padding: 10px 14px; margin-top: 10px;
    }
    details summary { cursor: pointer; font-weight: 600; font-size: 13px; color: var(--text-primary); }
    pre {
      background: #0F172A; color: #E2E8F0; border-radius: 8px; padding: 12px;
      overflow-x: auto; font-size: 12px;
    }

    /* Page 3: Segmented Control & Selectable Source Cards */
    .segmented {
      display: inline-flex; background: var(--bg-sidebar); border: 1px solid var(--border-hairline);
      border-radius: 9px; padding: 3px; gap: 3px;
    }
    .seg-btn {
      border: none; background: transparent; color: var(--text-secondary); font-weight: 600; font-size: 12px;
      padding: 6px 12px; border-radius: 7px; cursor: pointer;
    }
    .seg-btn.active { background: var(--bg-card); color: var(--text-primary); box-shadow: var(--shadow-sm); }

    .vs-grid { display: grid; grid-template-columns: 1fr auto 1fr; gap: 14px; align-items: stretch; margin-top: 12px; }
    .vs-divider { display: grid; place-items: center; font-weight: 700; font-size: 11px; color: var(--text-muted); }
    .source-card {
      background: var(--bg-subtle); border: 1px solid var(--border-hairline); border-radius: var(--radius-md);
      padding: 14px; cursor: pointer; transition: all 0.14s ease;
    }
    .source-card:hover { border-color: var(--accent); }
    .source-card.selected { border: 2px solid var(--accent-indigo); background: rgba(79, 70, 229, 0.04); }
    .radio-row { display: flex; align-items: center; gap: 8px; font-size: 12px; font-weight: 600; color: var(--text-primary); }
    .radio-circle {
      width: 18px; height: 18px; border-radius: var(--radius-pill); border: 1.5px solid var(--border-strong);
      display: grid; place-items: center; font-size: 11px; font-weight: 700; color: #FFFFFF; background: var(--bg-card);
    }
    .source-card.selected .radio-circle { background: var(--accent-indigo); border-color: var(--accent-indigo); }

    /* Page 4: Sample Cards & Metric Tiles */
    .sample-grid { display: grid; grid-template-columns: 1fr; gap: 8px; margin: 12px 0; }
    .sample-card {
      border: 1px solid var(--border-strong); border-radius: var(--radius-md); padding: 10px 12px;
      background: var(--bg-subtle); cursor: pointer; display: flex; justify-content: space-between; align-items: center; gap: 10px;
    }
    .sample-card:hover { border-color: var(--accent); }
    .sample-card.active { border-color: var(--accent); background: var(--accent-soft); }
    .metric-tiles { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 14px; }
    .metric-tile { background: var(--bg-subtle); border: 1px solid var(--border-hairline); border-radius: var(--radius-md); padding: 9px 10px; }
    .metric-tile small { display: block; font-size: 11px; font-weight: 600; color: var(--text-muted); }
    .metric-tile strong { font-size: 16px; color: var(--text-primary); }

    .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
    @media (max-width: 960px) {
      .sidebar { display: none; }
      .grid-2, .vs-grid, .metric-tiles { grid-template-columns: 1fr; }
    }
    table.data-table { width: 100%; border-collapse: collapse; font-size: 12px; }
    table.data-table th, table.data-table td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border-hairline); }
    table.data-table th { color: var(--text-muted); font-weight: 600; background: var(--bg-subtle); }
    .timeline-step { border-left: 2px solid var(--border-strong); padding-left: 12px; margin: 8px 0; }
    .timeline-step.current { border-left-color: var(--green); }
  </style>
</head>
<body>
  <aside class="sidebar">
    <div>
      <div class="brand">
        <div class="brand-dot" aria-hidden="true">
          <svg viewBox="0 0 32 32" width="32" height="32" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M8.5 22.5C11.5 14 14.5 20.5 17 15.5C19.5 10.5 21.5 11.5 23.5 9.5" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" opacity="0.92"/>
            <circle cx="8.5" cy="22.5" r="2.6" fill="#FFFFFF"/>
            <circle cx="16.5" cy="16" r="2.6" fill="#FFFFFF"/>
            <circle cx="23.5" cy="9.5" r="3.2" fill="#F59E0B" stroke="#FFFFFF" stroke-width="1.3"/>
          </svg>
        </div>
        <div>
          <div class="brand-name">Cura<span class="brand-accent">Thread</span></div>
          <div class="brand-sub">Clinical Intelligence</div>
        </div>
      </div>
      <div class="nav-list">
        <button class="nav-btn active" data-tab="landscape" onclick="showTab('landscape')">
          <span>Competitive Landscape</span>
        </button>
        <button class="nav-btn" data-tab="ask" onclick="showTab('ask')">
          <span>Ask CuraThread</span>
        </button>
        <button class="nav-btn" data-tab="needs-attention" onclick="showTab('needs-attention')">
          <span>Needs Attention</span>
          <span class="badge-count" id="sidebar-badge">0</span>
        </button>
        <button class="nav-btn" data-tab="feed" onclick="showTab('feed')">
          <span>Market Feed &amp; Inspector</span>
        </button>
      </div>
    </div>

    <div class="anchor-card" onclick="showTab('landscape'); openDossier('CT-101')">
      <span class="micro-badge focal">FOCAL ASSET</span>
      <div style="font-weight:700; font-size:13px; margin-top:4px;">CT-101 &bull; Phase 2a</div>
      <div class="meta-text">Oral GLP-1/GIP &bull; Obesity &amp; MASH</div>
    </div>
  </aside>

  <div class="workspace">
    <header class="topbar">
      <div class="topbar-title" id="topbar-title">Competitive Landscape</div>
      <div class="topbar-metrics" id="topbar-metrics">
        <span class="metric-chip">Loading...</span>
      </div>
    </header>

    <!-- Page 1: Competitive Landscape -->
    <section id="tab-landscape" class="view active">
      <div class="graph-stage">
        <div class="hud-top">
          <div class="hud-box search-wrap">
            <input type="text" id="graph-search" placeholder="Search drugs, companies, trials..." oninput="searchGraph(this.value)" onkeydown="if(event.key==='Enter') selectTopSearchMatch()" />
            <span class="kbd-hint">&#8984;K</span>
          </div>
          <div class="hud-box">
            <button class="filter-pill active" onclick="filterLayer('All', this)">All</button>
            <button class="filter-pill" onclick="filterLayer('Drug', this)"><span class="dot" style="background:#0284C7;"></span>Drugs</button>
            <button class="filter-pill" onclick="filterLayer('Company', this)"><span class="dot" style="background:#7C3AED;"></span>Companies</button>
            <button class="filter-pill" onclick="filterLayer('Executive', this)"><span class="dot" style="background:#DB2777;"></span>Leaders</button>
            <button class="filter-pill" onclick="filterLayer('MoA', this)"><span class="dot" style="background:#059669;"></span>MoAs</button>
            <button class="filter-pill" onclick="filterLayer('Indication', this)"><span class="dot" style="background:#0D9488;"></span>Indications</button>
            <button class="filter-pill" onclick="filterLayer('ClinicalTrial', this)"><span class="dot" style="background:#475569;"></span>Trials</button>
          </div>
        </div>

        <div class="focus-banner" id="focus-banner">
          <span id="focus-banner-label">Focused Subgraph</span>
          <button onclick="resetFullGraph()">Reset Graph</button>
        </div>

        <div id="cy"></div>

        <div class="hud-rivals">
          <h3>Closest Rivals to CT-101</h3>
          <div id="rivals-list"></div>
        </div>

        <div class="hud-controls">
          <button onclick="zoomGraph(1.2)">+</button>
          <button onclick="zoomGraph(0.8)">&minus;</button>
          <button onclick="fitGraph()">Fit</button>
          <button onclick="relayoutGraph()">Relayout</button>
        </div>

        <aside class="dossier-drawer" id="dossier-drawer">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
            <h2 class="card-title" id="dossier-title" style="margin:0;">Entity Dossier</h2>
            <button class="btn secondary compact" onclick="closeDossier()">Close</button>
          </div>
          <div id="dossier-body"></div>
        </aside>
      </div>
    </section>

    <!-- Page 2: Ask CuraThread -->
    <section id="tab-ask" class="view">
      <div class="view-pad">
        <div class="card">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:14px;">
            <div>
              <h1 class="page-title">Ask CuraThread</h1>
              <p class="meta-text" style="margin:0;">Verified intelligence briefings grounded in Relate with multi-turn thread memory.</p>
            </div>
            <button class="btn secondary compact" onclick="resetAskThread()">New Thread</button>
          </div>
          <div style="display:flex; gap:10px;">
            <input type="text" id="ask-input" placeholder="Ask about current CEOs, trial phases, timelines, conflicts, or follow-ups..." onkeydown="if(event.key==='Enter') runAsk()" />
            <button class="btn primary" id="ask-btn" onclick="runAsk()">Ask</button>
          </div>
          <div class="chips" id="ask-chips">
            <button class="chip" onclick="askPreset('Who is the current CEO of Novo Nordisk?')">Current CEO of Novo Nordisk?</button>
            <button class="chip" onclick="askPreset('What is the latest status of CT-101?')">Latest status of CT-101?</button>
            <button class="chip" onclick="askPreset('Show the timeline of MariTide')">Timeline of MariTide</button>
            <button class="chip" onclick="askPreset('What active contradictions exist?')">Open market conflicts?</button>
            <button class="chip" onclick="askPreset('Which competitors are closest to CT-101?')">Closest rivals to CT-101?</button>
            <button class="chip" onclick="askPreset('Which drugs have GI tolerability or nausea issues?')">GI tolerability &amp; nausea?</button>
          </div>
          <div id="ask-output" style="margin-top:16px; max-height:66vh; overflow-y:auto; display:flex; flex-direction:column; gap:14px;"></div>
        </div>
      </div>
    </section>

    <!-- Page 3: Needs Attention -->
    <section id="tab-needs-attention" class="view">
      <div class="view-pad">
        <div class="card">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
            <div>
              <h1 class="page-title">Needs Attention</h1>
              <p class="meta-text" style="margin:0;">Select the authoritative source to resolve a conflict, or add a note to keep watching.</p>
            </div>
            <div class="segmented" id="triage-segments">
              <button class="seg-btn active" onclick="setTriageView('open', this)">Open (<span id="seg-open-n">0</span>)</button>
              <button class="seg-btn" onclick="setTriageView('monitoring', this)">Monitoring (<span id="seg-mon-n">0</span>)</button>
              <button class="seg-btn" onclick="setTriageView('resolved', this)">Resolved (<span id="seg-res-n">0</span>)</button>
            </div>
          </div>
          <div id="triage-list" style="margin-top:16px;"></div>
        </div>
      </div>
    </section>

    <!-- Page 4: Market Feed & Relate Inspector -->
    <section id="tab-feed" class="view">
      <div class="view-pad">
        <div class="grid-2">
          <div class="card">
            <h2 class="card-title">Add Market Update</h2>
            <p class="meta-text" style="margin:0;">1. Pick a pending update or paste text &rarr; 2. Review source &amp; date &rarr; 3. Publish to Relate.</p>
            <div class="meta-text" style="font-weight:600; text-transform:uppercase; letter-spacing:0.04em; margin-top:12px;">Pending Market Updates</div>
            <div class="sample-grid" id="pending-feed-grid"></div>
            <div style="display:grid; grid-template-columns: 1fr 150px; gap:10px; margin-bottom:10px;">
              <input type="text" id="ingest-source" placeholder="Source Title" />
              <input type="date" id="ingest-date" />
            </div>
            <textarea id="ingest-text" rows="5" placeholder="Paste press release, conference abstract, or earnings snippet..."></textarea>
            <div style="margin-top:12px;">
              <button class="btn primary" id="ingest-btn" onclick="runIngest()">Publish Update</button>
            </div>
            <div id="ingest-output" style="margin-top:14px;"></div>
            <div class="meta-text" style="font-weight:600; text-transform:uppercase; letter-spacing:0.04em; margin-top:16px;">Processed &amp; Flagged Updates</div>
            <div class="sample-grid" id="processed-feed-grid"></div>
          </div>

          <div class="card">
            <h2 class="card-title">Relate Inspector</h2>
            <p class="meta-text" style="margin:0 0 12px;">Live single-file Relate metrics and read-only Cypher 25 query runner.</p>
            <div class="metric-tiles" id="inspector-tiles"></div>
            <div class="chips">
              <button class="chip" onclick="setCypher('MATCH (c:SignalClaim)-[:ABOUT]->(e) WHERE NOT ()-[:SUPERSEDES]->(c) RETURN e.name AS entity, c.claim_type AS type, c.valid_from AS since, c.source_title AS source ORDER BY c.valid_from DESC LIMIT 12')">Latest Verified Truths</button>
              <button class="chip" onclick="setCypher('MATCH (a:SignalClaim)-[r:CONTRADICTS]->(b:SignalClaim) MATCH (a)-[:ABOUT]->(e) RETURN e.name AS entity, coalesce(r.status, \\'OPEN\\') AS status, r.dimension AS dimension, a.source_title AS source_a, b.source_title AS source_b')">Conflict Edges</button>
              <button class="chip" onclick="setCypher('MATCH (d:Drug)-[:EVALUATED_IN]->(t:ClinicalTrial) RETURN d.name AS drug, t.name AS trial, t.nct_id AS nct_id, t.phase AS phase, t.status AS status ORDER BY d.name')">Clinical Trials</button>
              <button class="chip" onclick="setCypher('MATCH (c:SignalClaim)-[:ABOUT]->(e) WHERE c.is_current = true AND c.embedding IS NOT NULL RETURN e.name AS entity, c.claim_type AS type, size(c.embedding) AS vector_dims, c.statement AS statement ORDER BY c.valid_from DESC LIMIT 10')">Semantic Vector Search</button>
            </div>
            <textarea id="cypher-input" class="mono" rows="4">MATCH (c:SignalClaim)-[:ABOUT]->(e)
WHERE NOT ()-[:SUPERSEDES]->(c)
RETURN e.name AS entity, c.claim_type AS type, c.valid_from AS since, c.source_title AS source
ORDER BY c.valid_from DESC LIMIT 12</textarea>
            <div style="margin-top:10px;">
              <button class="btn secondary" onclick="runCypher()">Run Cypher</button>
            </div>
            <div id="cypher-output" style="margin-top:14px; overflow-x:auto;"></div>
          </div>
        </div>
      </div>
    </section>
  </div>

  <script>
    const HUMAN_LABELS = {
      TRIAL_PHASE: 'Clinical Trial Phase',
      LEADERSHIP: 'Executive Leadership',
      SAFETY: 'Safety & Tolerability',
      EFFICACY: 'Clinical Efficacy',
      COMMERCIAL: 'Commercial & Sales',
      SUPPLY: 'Supply & Manufacturing',
      DEVELOPS: 'Developed By',
      HAS_MOA: 'Mechanism',
      ADMINISTERED_VIA: 'Delivery Route',
      TARGETS_INDICATION: 'Indication',
      EVALUATED_IN: 'Clinical Trial',
      LEADS: 'Leads',
      PREVIOUSLY_AT: 'Previously At',
      DISCUSSES: 'Discusses',
      MENTIONS: 'Mentions',
      REPORTED: 'Reported',
      FOR_DRUG: 'For Drug',
      ASSERTS: 'Asserts',
      ABOUT: 'About',
      SUPERSEDES: 'Supersedes',
      CONTRADICTS: 'Contradicts',
      CORROBORATES: 'Corroborates'
    };

    const NODE_COLORS = {
      FocalDrug: '#D97706',
      Drug: '#0284C7',
      Company: '#7C3AED',
      Executive: '#DB2777',
      MoA: '#059669',
      Indication: '#0D9488',
      RouteOfAdmin: '#4F46E5',
      ClinicalTrial: '#475569'
    };

    const FILTER_TITLES = {
      Drug: 'Drugs',
      Company: 'Companies',
      Executive: 'Leaders',
      MoA: 'Mechanisms of Action',
      Indication: 'Indications',
      ClinicalTrial: 'Clinical Trials'
    };

    function humanLabel(key) {
      return HUMAN_LABELS[key] || key;
    }

    let cyInstance = null;
    let triageData = { open: [], monitoring: [], resolved: [] };
    let selectedDecisions = {};
    let currentTriageTab = 'open';
    let corpusFiles = [];
    let lastSearchMatches = [];

    const TAB_TITLES = {
      'landscape': 'Competitive Landscape',
      'ask': 'Ask CuraThread',
      'needs-attention': 'Needs Attention',
      'feed': 'Market Feed & Relate Inspector'
    };

    function showTab(name) {
      document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
      document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
      const view = document.getElementById('tab-' + name);
      if (view) view.classList.add('active');
      const btn = document.querySelector(`.nav-btn[data-tab="${name}"]`);
      if (btn) btn.classList.add('active');
      document.getElementById('topbar-title').textContent = TAB_TITLES[name] || 'CuraThread';
      if (window.location.hash !== '#' + name) history.replaceState(null, '', '#' + name);
      if (name === 'needs-attention') loadCuratorQueue();
      if (name === 'landscape' && cyInstance) setTimeout(() => cyInstance.resize(), 60);
    }

    document.addEventListener('keydown', (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        showTab('landscape');
        document.getElementById('graph-search').focus();
      }
    });

    function updateStats(stats) {
      if (!stats) return;
      const openN = stats.open_contradictions ?? stats.contradictions ?? 0;
      const badge = document.getElementById('sidebar-badge');
      badge.textContent = openN;
      badge.className = 'badge-count' + (openN === 0 ? ' zero' : '');
      document.getElementById('topbar-metrics').innerHTML = `
        <span class="metric-chip">Competitors: <strong>${stats.competitors_tracked ?? 11}</strong></span>
        <span class="metric-chip">Verified Updates: <strong>${stats.verified_updates ?? stats.active_claims}</strong></span>
        <span class="metric-chip">Needs Attention: <strong>${openN}</strong></span>
      `;
      document.getElementById('inspector-tiles').innerHTML = `
        <div class="metric-tile"><small>Nodes</small><strong>${stats.nodes}</strong></div>
        <div class="metric-tile"><small>Relationships</small><strong>${stats.relationships}</strong></div>
        <div class="metric-tile"><small>Superseded</small><strong>${stats.superseded_claims}</strong></div>
        <div class="metric-tile"><small>Open Conflicts</small><strong>${openN}</strong></div>
      `;
    }

    async function loadRadar() {
      const res = await fetch('/api/radar');
      const data = await res.json();
      updateStats(data.stats);

      const rivalsEl = document.getElementById('rivals-list');
      rivalsEl.innerHTML = data.radar.competitors.slice(0, 6).map(c => `
        <div class="rival-row" onclick="focusSubgraph('${c.name.replace(/'/g, "\\'")}')">
          <div class="rival-info">
            <div class="rival-name">${c.name}</div>
            <div class="rival-meta">${c.sponsor || ''} &bull; ${c.current_phase}</div>
          </div>
          <span class="score-pill">Score ${c.proximity_score}</span>
        </div>
      `).join('');

      renderGraph(data.graph);
    }

    function renderGraph(graph) {
      if (typeof cytoscape === 'undefined') {
        document.getElementById('cy').innerHTML = '<p class="meta-text" style="padding:24px;">Graph visualization library offline.</p>';
        return;
      }
      const elements = [];
      const seen = new Set();
      for (const n of graph.nodes) {
        if (seen.has(n.id)) continue;
        seen.add(n.id);
        let color = NODE_COLORS[n.label] || '#059669';
        let size = 34;
        if (n.label === 'Drug') {
          color = n.is_focal ? NODE_COLORS.FocalDrug : NODE_COLORS.Drug;
          size = n.is_focal ? 48 : 38;
        } else if (n.label === 'Company') size = 40;
        else if (n.label === 'Executive') size = 34;
        else if (n.label === 'ClinicalTrial') size = 34;
        elements.push({ data: { id: n.id, label: n.name, nodeType: n.label, color, size, is_focal: !!n.is_focal } });
      }
      for (const e of graph.edges) {
        if (seen.has(e.source) && seen.has(e.target)) {
          elements.push({
            data: {
              source: e.source,
              target: e.target,
              relType: e.rel_type,
              relLabel: humanLabel(e.rel_type)
            }
          });
        }
      }

      cyInstance = cytoscape({
        container: document.getElementById('cy'),
        elements,
        style: [
          {
            selector: 'node',
            style: {
              'background-color': 'data(color)',
              'width': 'data(size)', 'height': 'data(size)',
              'label': 'data(label)',
              'color': '#0F172A', 'font-size': '12.5px', 'font-weight': '600',
              'text-valign': 'bottom', 'text-margin-y': '5px',
              'text-max-width': '96px', 'text-wrap': 'wrap',
              'text-background-color': 'rgba(255,255,255,0.92)',
              'text-background-opacity': 1, 'text-background-padding': '3px',
              'border-width': 2.5, 'border-color': '#FFFFFF'
            }
          },
          {
            selector: 'edge',
            style: {
              'width': 1.3, 'line-color': 'rgba(100,116,139,0.34)',
              'target-arrow-color': 'rgba(100,116,139,0.40)', 'target-arrow-shape': 'triangle',
              'curve-style': 'bezier', 'label': ''
            }
          },
          {
            selector: 'edge.hovered',
            style: {
              'width': 2.4, 'line-color': '#0284C7', 'target-arrow-color': '#0284C7',
              'label': 'data(relLabel)', 'font-size': '11px', 'font-weight': '600',
              'color': '#0F172A', 'text-background-color': '#FFFFFF', 'text-background-opacity': 1,
              'text-background-padding': '3px', 'text-border-width': 1, 'text-border-color': 'rgba(15,23,42,0.14)'
            }
          },
          { selector: '.dimmed', style: { 'opacity': 0.2 } },
          { selector: '.highlighted', style: { 'opacity': 1 } }
        ],
        layout: {
          name: 'cose',
          animate: false,
          nodeRepulsion: 450000,
          idealEdgeLength: 150,
          nodeOverlap: 40,
          componentSpacing: 110,
          padding: 60
        }
      });

      // Center comfortably on CT-101 so labels are immediately readable on load
      const focalNode = cyInstance.nodes().filter(n => n.data('is_focal'));
      if (focalNode.length) {
        cyInstance.zoom(0.95);
        cyInstance.center(focalNode);
      }

      cyInstance.on('mouseover', 'edge', (evt) => evt.target.addClass('hovered'));
      cyInstance.on('mouseout', 'edge', (evt) => evt.target.removeClass('hovered'));

      cyInstance.on('mouseover', 'node', (evt) => {
        const hood = evt.target.closedNeighborhood();
        cyInstance.elements().addClass('dimmed');
        hood.removeClass('dimmed').addClass('highlighted');
      });
      cyInstance.on('mouseout', 'node', () => {
        cyInstance.elements().removeClass('dimmed highlighted');
      });
      cyInstance.on('tap', 'node', (evt) => {
        const d = evt.target.data();
        if (d.label) openDossier(d.label);
      });
    }

    function zoomGraph(factor) { if (cyInstance) cyInstance.zoom(cyInstance.zoom() * factor); }
    function fitGraph() { if (cyInstance) cyInstance.fit(cyInstance.elements(':visible'), 55); }
    function relayoutGraph() {
      if (!cyInstance) return;
      cyInstance.layout({
        name: 'cose', animate: true,
        nodeRepulsion: 450000, idealEdgeLength: 150, nodeOverlap: 40, componentSpacing: 110, padding: 60
      }).run();
    }

    function filterLayer(layer, btn) {
      document.querySelectorAll('.filter-pill').forEach(b => b.classList.remove('active'));
      if (btn) btn.classList.add('active');
      document.getElementById('focus-banner').classList.remove('open');
      if (!cyInstance) return;

      if (layer === 'All') {
        cyInstance.elements().style('display', 'element');
        closeDossier();
        fitGraph();
        return;
      }

      const matching = [];
      cyInstance.nodes().forEach(n => {
        const isLayerMatch = n.data('nodeType') === layer;
        if (isLayerMatch) matching.push(n.data('label'));
        const show = isLayerMatch || n.data('is_focal');
        n.style('display', show ? 'element' : 'none');
      });
      cyInstance.edges().forEach(e => {
        const visible = e.source().style('display') === 'element' && e.target().style('display') === 'element';
        e.style('display', visible ? 'element' : 'none');
      });
      fitGraph();
      openDirectoryDrawer(layer, matching.sort());
    }

    function openDirectoryDrawer(layer, names) {
      const drawer = document.getElementById('dossier-drawer');
      drawer.classList.add('open');
      const title = FILTER_TITLES[layer] || layer;
      document.getElementById('dossier-title').textContent = `${title} (${names.length})`;
      const dotColor = NODE_COLORS[layer] || '#0284C7';
      document.getElementById('dossier-body').innerHTML = `
        <p class="meta-text" style="margin:0 0 10px;">Select any entity below to inspect its dossier and verified facts.</p>
        <div style="display:flex; flex-direction:column; gap:6px;">
          ${names.map(name => `
            <div class="sample-card" style="padding:8px 12px;" onclick="focusSubgraph('${name.replace(/'/g, "\\'")}')">
              <span style="display:flex; align-items:center; gap:8px; font-weight:600; font-size:13px;">
                <span class="dot" style="background:${dotColor};"></span>${name}
              </span>
              <span class="meta-text">Inspect &rarr;</span>
            </div>
          `).join('')}
        </div>
      `;
    }

    function searchGraph(q) {
      if (!cyInstance) return;
      const term = q.trim().toLowerCase();
      if (!term) {
        lastSearchMatches = [];
        cyInstance.elements().removeClass('dimmed highlighted');
        return;
      }
      const matched = cyInstance.nodes().filter(n => (n.data('label') || '').toLowerCase().includes(term));
      lastSearchMatches = matched.map(n => n.data('label'));
      cyInstance.elements().addClass('dimmed');
      matched.closedNeighborhood().removeClass('dimmed').addClass('highlighted');
    }

    function selectTopSearchMatch() {
      if (!lastSearchMatches.length) return;
      const topName = lastSearchMatches[0];
      const node = cyInstance.nodes().filter(n => n.data('label') === topName);
      if (node.length) {
        cyInstance.animate({ center: { eles: node }, zoom: 1.15 }, { duration: 250 });
      }
      openDossier(topName);
    }

    function focusSubgraph(entityName) {
      showTab('landscape');
      openDossier(entityName);
      if (!cyInstance) return;

      const targetNodes = cyInstance.nodes().filter(n => (n.data('label') || '').toLowerCase() === entityName.toLowerCase());
      const focalNodes = cyInstance.nodes().filter(n => n.data('is_focal'));
      if (!targetNodes.length) return;

      const keepNodes = targetNodes.closedNeighborhood().nodes().union(focalNodes);
      cyInstance.nodes().forEach(n => n.style('display', keepNodes.has(n) ? 'element' : 'none'));
      cyInstance.edges().forEach(e => {
        const visible = keepNodes.has(e.source()) && keepNodes.has(e.target());
        e.style('display', visible ? 'element' : 'none');
      });

      document.getElementById('focus-banner-label').textContent = `Focused Subgraph: ${entityName}`;
      document.getElementById('focus-banner').classList.add('open');
      setTimeout(() => cyInstance.fit(cyInstance.elements(':visible'), 80), 80);
    }

    function resetFullGraph() {
      document.getElementById('focus-banner').classList.remove('open');
      if (!cyInstance) return;
      cyInstance.elements().style('display', 'element').removeClass('dimmed highlighted');
      const focalNode = cyInstance.nodes().filter(n => n.data('is_focal'));
      if (focalNode.length) {
        cyInstance.zoom(0.95);
        cyInstance.center(focalNode);
      } else {
        fitGraph();
      }
    }

    async function openDossier(entityName) {
      const drawer = document.getElementById('dossier-drawer');
      drawer.classList.add('open');
      document.getElementById('dossier-title').textContent = entityName;
      document.getElementById('dossier-body').innerHTML = '<p class="meta-text">Loading dossier...</p>';

      const res = await fetch('/api/dossier/' + encodeURIComponent(entityName));
      const data = await res.json();
      const ent = data.entity || {};

      const metaPills = [ent.label, ent.phase, ent.modality, ent.ticker, ent.nct_id, ent.role]
        .filter(Boolean).map(v => `<span class="micro-badge">${v}</span>`).join(' ');

      // Group neighbors into a clean 2-column Key-Value table
      const groups = [
        { title: 'Sponsor', types: ['DEVELOPS'], labels: ['Company'] },
        { title: 'Drugs', types: ['DEVELOPS', 'TARGETS_INDICATION', 'HAS_MOA', 'ADMINISTERED_VIA', 'EVALUATED_IN'], labels: ['Drug'] },
        { title: 'Mechanism', types: ['HAS_MOA'], labels: ['MoA'] },
        { title: 'Delivery', types: ['ADMINISTERED_VIA'], labels: ['RouteOfAdmin'] },
        { title: 'Indications', types: ['TARGETS_INDICATION'], labels: ['Indication'] },
        { title: 'Clinical Trials', types: ['EVALUATED_IN'], labels: ['ClinicalTrial'] },
        { title: 'Leadership', types: ['LEADS', 'PREVIOUSLY_AT'], labels: ['Executive', 'Company'] },
      ];
      const kvRows = [];
      const usedIds = new Set();
      for (const g of groups) {
        const items = (data.neighbors || []).filter(n => g.types.includes(n.rel_type) && g.labels.includes(n.label) && n.name !== entityName);
        if (items.length) {
          items.forEach(n => usedIds.add(n.id));
          const links = items.map(n => `<a class="entity-link" onclick="openDossier('${n.name.replace(/'/g, "\\'")}')">${n.name}</a>`).join(', ');
          kvRows.push(`<tr><th>${g.title}</th><td>${links}</td></tr>`);
        }
      }
      const remaining = (data.neighbors || []).filter(n => !usedIds.has(n.id) && n.name !== entityName);
      if (remaining.length) {
        const links = remaining.map(n => `<a class="entity-link" onclick="openDossier('${n.name.replace(/'/g, "\\'")}')">${n.name}</a>`).join(', ');
        kvRows.push(`<tr><th>Related</th><td>${links}</td></tr>`);
      }
      const kvTableHtml = kvRows.length
        ? `<table class="dossier-kv">${kvRows.join('')}</table>`
        : '<p class="meta-text">No connected entities recorded.</p>';

      const truthHtml = (data.latest_truth || []).map(c => `
        <div style="background:var(--bg-subtle); border:1px solid var(--border-hairline); border-radius:8px; padding:10px; margin-top:8px;">
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <span class="micro-badge pos">${humanLabel(c.type)}</span>
            <span class="meta-text">${c.since}</span>
          </div>
          <div style="margin-top:6px; font-size:13.5px;">${c.statement}</div>
          <div class="meta-text" style="margin-top:4px;">Source: ${c.source}</div>
        </div>
      `).join('') || '<p class="meta-text">No active updates recorded directly on this node.</p>';

      const histHtml = (data.timeline || []).map(t => `
        <div style="margin-bottom:10px;">
          <strong style="font-size:12px;">${humanLabel(t.claim_type)}</strong>
          ${t.chain.map((s, i) => `
            <div class="timeline-step ${i === 0 ? 'current' : ''}">
              <span class="micro-badge ${i === 0 ? 'pos' : ''}">${i === 0 ? 'CURRENT' : 'SUPERSEDED'}</span>
              <span class="meta-text"> ${s.valid_from} &bull; ${s.source_title}</span>
              <div style="font-size:13px; margin-top:2px;">${s.statement}</div>
            </div>
          `).join('')}
        </div>
      `).join('') || '<p class="meta-text">No prior superseded history.</p>';

      const trialTableHtml = ent.label === 'ClinicalTrial' ? `
        <div class="meta-text" style="font-weight:600; text-transform:uppercase; letter-spacing:0.04em; margin-bottom:4px;">Trial Details</div>
        <table class="dossier-kv" style="margin-bottom:14px;">
          <tr><th>NCT ID</th><td>${ent.nct_id || 'N/A'}</td></tr>
          <tr><th>Phase</th><td>${ent.phase || 'N/A'}</td></tr>
          <tr><th>Status</th><td>${ent.status || 'N/A'}</td></tr>
          <tr><th>Enrolled</th><td>${ent.enrollment != null ? Number(ent.enrollment).toLocaleString() + ' patients' : 'N/A'}</td></tr>
          <tr><th>Primary Endpoint</th><td>${ent.primary_endpoint || 'N/A'}</td></tr>
          <tr><th>Readout</th><td>${ent.readout_date || 'TBD'}</td></tr>
        </table>
      ` : '';

      document.getElementById('dossier-body').innerHTML = `
        <div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:14px;">${metaPills}</div>
        ${trialTableHtml}
        <div class="meta-text" style="font-weight:600; text-transform:uppercase; letter-spacing:0.04em; margin-bottom:4px;">Current Verified Facts</div>
        ${truthHtml}
        <div class="meta-text" style="font-weight:600; text-transform:uppercase; letter-spacing:0.04em; margin:16px 0 4px;">Connected Entities</div>
        ${kvTableHtml}
        <details style="margin-top:14px;">
          <summary>History &amp; Sources</summary>
          <div style="margin-top:8px;">${histHtml}</div>
        </details>
      `;
    }
    function closeDossier() { document.getElementById('dossier-drawer').classList.remove('open'); }

    let askThread = [];

    function resetAskThread() {
      askThread = [];
      document.getElementById('ask-output').innerHTML = '';
      document.getElementById('ask-input').value = '';
    }

    function setAskLocked(locked) {
      const inp = document.getElementById('ask-input');
      const btn = document.getElementById('ask-btn');
      if (inp) inp.disabled = locked;
      if (btn) {
        btn.disabled = locked;
        btn.textContent = locked ? 'Thinking...' : 'Ask';
      }
      document.querySelectorAll('#ask-chips .chip').forEach(c => { c.disabled = locked; });
    }

    function askPreset(q) { document.getElementById('ask-input').value = q; runAsk(); }

    async function runAsk() {
      const inp = document.getElementById('ask-input');
      const q = inp.value.trim();
      if (!q) return;
      const out = document.getElementById('ask-output');
      setAskLocked(true);

      const pendingEl = document.createElement('div');
      pendingEl.className = 'meta-text';
      pendingEl.textContent = `Asking: "${q}"...`;
      out.appendChild(pendingEl);
      out.scrollTop = out.scrollHeight;

      try {
        const res = await fetch('/api/ask', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ question: q, history: askThread })
        });
        const data = await res.json();
        pendingEl.remove();
        if (!res.ok) {
          const errEl = document.createElement('p');
          errEl.style.color = 'var(--red)';
          errEl.textContent = data.detail;
          out.appendChild(errEl);
          return;
        }

        const primaryEntity = (data.highlights && data.highlights[0] && data.highlights[0].entity) || '';
        askThread.push({ role: 'user', text: q, entity: primaryEntity });
        askThread.push({ role: 'assistant', text: data.summary || data.answer, entity: primaryEntity });

        const highlightsHtml = (data.highlights || []).map(h => {
          const cleanLabel = h.label.replace(/\\b(TRIAL_PHASE|LEADERSHIP|SAFETY|EFFICACY|COMMERCIAL|SUPPLY)\\b/g, m => humanLabel(m));
          const entEsc = (h.entity || '').replace(/'/g, "\\'");
          const srcLine = h.source ? `Source: ${h.source}${h.date ? ' &bull; ' + h.date : ''}` : '';
          return `
            <div style="padding:12px 14px; border:1px solid var(--border-hairline); border-radius:10px; background:var(--bg-subtle); margin-top:10px;">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
                <span style="font-size:12px; font-weight:600; color:var(--text-secondary);">${cleanLabel}</span>
                ${h.entity ? `<button class="btn secondary compact" onclick="focusSubgraph('${entEsc}')">Focus in Graph</button>` : ''}
              </div>
              <div style="margin-top:5px; font-size:14px; color:var(--text-primary);">${h.text}</div>
              ${srcLine ? `<div class="meta-text" style="margin-top:6px;">${srcLine}</div>` : ''}
            </div>
          `;
        }).join('');

        const histHtml = (data.timeline && data.timeline.length)
          ? data.timeline.map(t => `
              <div style="margin-bottom:10px;">
                <strong style="font-size:12px;">${humanLabel(t.claim_type)}</strong>
                ${t.chain.map((s, i) => `
                  <div class="timeline-step ${i === 0 ? 'current' : ''}">
                    <span class="micro-badge ${i === 0 ? 'pos' : ''}">${i === 0 ? 'CURRENT' : 'HISTORICAL'}</span>
                    <span class="meta-text"> ${s.valid_from} &bull; ${s.source_title}</span>
                    <div style="font-size:13px; margin-top:2px;">${s.statement}</div>
                  </div>
                `).join('')}
              </div>
            `).join('')
          : '<p class="meta-text">All surfaced facts are current with no superseded history on this query.</p>';

        const stepsHtml = (data.reasoning_steps && data.reasoning_steps.length)
          ? `<div style="margin-bottom:10px;"><strong>Multi-Step Reasoning Chain:</strong>${data.reasoning_steps.map(s => `
              <div style="margin-top:6px; padding:8px 10px; background:var(--bg-card); border:1px solid var(--border-hairline); border-radius:8px;">
                <div style="font-size:12px; font-weight:600;">Step ${s.step}: ${s.title}</div>
                <div class="meta-text">${s.summary}</div>
              </div>
            `).join('')}</div>`
          : '';

        const badgeMap = {
          hybrid_vector: 'Hybrid Vector + GraphRAG',
          multi_step: 'Multi-Step Insights',
          guardrail: 'Safety Guardrail',
          out_of_scope: 'Domain Scope'
        };
        const badgeLabel = badgeMap[data.mode] || 'Verified Briefing';
        const turnEl = document.createElement('div');
        turnEl.className = 'card';
        turnEl.style.marginBottom = '0';
        turnEl.innerHTML = `
          <div class="meta-text" style="margin-bottom:6px;">You asked: <strong>${q}</strong></div>
          <span class="micro-badge pos">${badgeLabel}</span>
          <h2 class="card-title" style="margin-top:8px;">${data.summary || data.answer}</h2>
          ${highlightsHtml}
          <details>
            <summary>Why this changed (Source History)</summary>
            <div style="margin-top:8px;">${histHtml}</div>
          </details>
          <details>
            <summary>Relate Cypher vs. Keyword Search</summary>
            <div style="margin-top:8px;">
              ${stepsHtml}
              <p class="meta-text" style="margin:0 0 8px;"><strong>Why Keyword Search Fails:</strong> ${data.flat_search_comparison}</p>
              ${data.cypher ? `<pre>${data.cypher}</pre>` : ''}
            </div>
          </details>
        `;
        out.appendChild(turnEl);
        inp.value = '';
        out.scrollTop = out.scrollHeight;
      } finally {
        setAskLocked(false);
      }
    }

    async function loadCuratorQueue() {
      const res = await fetch('/api/curator/queue');
      const data = await res.json();
      updateStats(data.stats);
      triageData = { open: data.open || [], monitoring: data.monitoring || [], resolved: data.resolved || [] };
      selectedDecisions = {};
      document.getElementById('seg-open-n').textContent = triageData.open.length;
      document.getElementById('seg-mon-n').textContent = triageData.monitoring.length;
      document.getElementById('seg-res-n').textContent = triageData.resolved.length;
      renderTriageList();
    }

    function setTriageView(tab, btn) {
      currentTriageTab = tab;
      document.querySelectorAll('.seg-btn').forEach(b => b.classList.remove('active'));
      if (btn) btn.classList.add('active');
      renderTriageList();
    }

    function selectSourceCard(idx, choice) {
      selectedDecisions[idx] = choice;
      const cardA = document.getElementById(`card-${idx}-a`);
      const cardB = document.getElementById(`card-${idx}-b`);
      const radioA = document.getElementById(`radio-${idx}-a`);
      const radioB = document.getElementById(`radio-${idx}-b`);
      cardA.classList.toggle('selected', choice === 'accept_a');
      cardB.classList.toggle('selected', choice === 'accept_b');
      radioA.textContent = choice === 'accept_a' ? '✓' : '';
      radioB.textContent = choice === 'accept_b' ? '✓' : '';
      const confirmBtn = document.getElementById(`confirm-${idx}`);
      if (confirmBtn) confirmBtn.disabled = false;
    }

    function onNoteInput(idx, val) {
      const watchBtn = document.getElementById(`watch-${idx}`);
      if (watchBtn) watchBtn.disabled = !val.trim();
    }

    function renderTriageList() {
      const el = document.getElementById('triage-list');
      const items = triageData[currentTriageTab] || [];
      if (!items.length) {
        el.innerHTML = `<div class="source-card" style="cursor:default;"><span class="micro-badge pos">All Clear</span> No items in ${currentTriageTab}.</div>`;
        return;
      }
      if (currentTriageTab === 'open') {
        el.innerHTML = items.map((c, idx) => `
          <div class="card">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
              <div>
                <strong style="font-size:16px; cursor:pointer;" onclick="focusSubgraph('${c.entity.replace(/'/g, "\\'")}')">${c.entity}</strong>
                <span style="font-size:13px; color:var(--text-muted); margin-left:6px;">&bull; ${c.dimension}</span>
              </div>
              <span style="font-size:12px; font-weight:600; color:var(--focal);">Impacts CT-101</span>
            </div>
            <div class="vs-grid">
              <div class="source-card" id="card-${idx}-a" onclick="selectSourceCard(${idx}, 'accept_a')">
                <div class="radio-row">
                  <span class="radio-circle" id="radio-${idx}-a"></span>
                  <span>Source A &bull; ${c.date_a || 'Recent'}</span>
                </div>
                <div class="meta-text" style="margin-top:6px;">${c.source_a}</div>
                <div style="margin-top:6px; font-size:14px;">${c.claim_a}</div>
              </div>
              <div class="vs-divider">VS</div>
              <div class="source-card" id="card-${idx}-b" onclick="selectSourceCard(${idx}, 'accept_b')">
                <div class="radio-row">
                  <span class="radio-circle" id="radio-${idx}-b"></span>
                  <span>Source B &bull; ${c.date_b || 'Earlier'}</span>
                </div>
                <div class="meta-text" style="margin-top:6px;">${c.source_b}</div>
                <div style="margin-top:6px; font-size:14px;">${c.claim_b}</div>
              </div>
            </div>
            <div style="margin-top:14px;">
              <input type="text" id="note-${idx}" oninput="onNoteInput(${idx}, this.value)" placeholder="Add curator note..." />
              <div class="meta-text" style="margin-top:4px;">Add curator note &mdash; required to Keep Watching, optional when resolving.</div>
            </div>
            <div style="display:flex; justify-content:flex-end; gap:10px; margin-top:10px;">
              <button class="btn watch" id="watch-${idx}" disabled onclick="resolveConflict('${c.claim_a_id}', '${c.claim_b_id}', 'monitoring', ${idx})">Keep Watching</button>
              <button class="btn confirm" id="confirm-${idx}" disabled onclick="resolveConflict('${c.claim_a_id}', '${c.claim_b_id}', selectedDecisions[${idx}], ${idx})">Confirm</button>
            </div>
          </div>
        `).join('');
      } else {
        el.innerHTML = items.map(h => `
          <div class="card">
            <span class="micro-badge ${h.status === 'RESOLVED' ? 'pos' : 'focal'}">${h.status}</span>
            <strong style="margin-left:8px; font-size:15px;">${h.entity}</strong>
            <span class="meta-text"> &bull; ${h.dimension} &bull; ${h.resolved_by} (${h.resolved_at})</span>
            <div class="meta-text" style="margin-top:6px;">Note: ${h.resolution_note}</div>
            <div style="margin-top:6px; font-size:13px;"><strong>Source A:</strong> ${h.claim_a}</div>
            <div style="margin-top:4px; font-size:13px;"><strong>Source B:</strong> ${h.claim_b}</div>
          </div>
        `).join('');
      }
    }

    async function resolveConflict(claimAId, claimBId, decision, idx) {
      if (!decision) return;
      const note = document.getElementById('note-' + idx)?.value || '';
      const res = await fetch('/api/curator/resolve', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ claim_a_id: claimAId, claim_b_id: claimBId, decision, note })
      });
      const data = await res.json();
      if (!res.ok) { alert(data.detail); return; }
      updateStats(data.stats);
      triageData = { open: data.open || [], monitoring: data.monitoring || [], resolved: data.resolved || [] };
      selectedDecisions = {};
      document.getElementById('seg-open-n').textContent = triageData.open.length;
      document.getElementById('seg-mon-n').textContent = triageData.monitoring.length;
      document.getElementById('seg-res-n').textContent = triageData.resolved.length;
      renderTriageList();
      loadRadar();
      loadCorpusList();
    }

    async function loadCorpusList() {
      const res = await fetch('/api/corpus');
      const data = await res.json();
      corpusFiles = data.files || [];

      const pending = corpusFiles.map((f, i) => ({ f, i })).filter(x => x.f.ingest_status === 'pending');
      const processed = corpusFiles.map((f, i) => ({ f, i })).filter(x => x.f.ingest_status !== 'pending');

      const pendingGrid = document.getElementById('pending-feed-grid');
      pendingGrid.innerHTML = pending.length
        ? pending.map(({ f, i }) => `
            <div class="sample-card" id="sample-${i}" onclick="selectSampleFile(${i})">
              <span style="font-weight:600; font-size:13px; color:var(--text-primary);">${f.title}</span>
              <span class="micro-badge">${f.category || 'Market Update'}</span>
            </div>
          `).join('')
        : '<div class="meta-text" style="padding:8px 10px; background:var(--bg-subtle); border-radius:8px; border:1px solid var(--border-hairline);">All staged market updates have been published to Relate.</div>';

      const processedGrid = document.getElementById('processed-feed-grid');
      processedGrid.innerHTML = processed.length
        ? processed.map(({ f }) => {
            const isConflict = f.ingest_status === 'in_conflict';
            const entEsc = (f.target_entity || '').replace(/'/g, "\\'");
            return `
              <div class="sample-card" style="cursor:default;">
                <div style="min-width:0; flex:1;">
                  <div style="font-weight:600; font-size:13px; color:var(--text-primary);">${f.title}</div>
                  <div style="margin-top:4px; display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
                    <span class="micro-badge ${isConflict ? 'focal' : 'pos'}">${isConflict ? 'Needs Attention' : 'Published'}</span>
                    <span class="meta-text">${[f.target_entity, f.category].filter(Boolean).join(' • ')}</span>
                  </div>
                </div>
                ${isConflict
                  ? `<button class="btn primary compact" onclick="showTab('needs-attention')">Review</button>`
                  : `<button class="btn secondary compact" onclick="focusSubgraph('${entEsc}')">Focus in Graph</button>`}
              </div>
            `;
          }).join('')
        : '<div class="meta-text">No processed updates yet.</div>';
    }

    function selectSampleFile(idx) {
      document.querySelectorAll('.sample-card').forEach(c => c.classList.remove('active'));
      const card = document.getElementById('sample-' + idx);
      if (card) card.classList.add('active');
      const content = corpusFiles[idx].content;
      document.getElementById('ingest-text').value = content;
      const srcMatch = content.match(/^SOURCE:\\s*(.+)$/m);
      const dateMatch = content.match(/^DATE:\\s*(.+)$/m);
      document.getElementById('ingest-source').value = srcMatch ? srcMatch[1].trim() : corpusFiles[idx].title;
      document.getElementById('ingest-date').value = dateMatch ? dateMatch[1].trim() : '';
    }

    function setIngestLocked(locked) {
      const btn = document.getElementById('ingest-btn');
      const src = document.getElementById('ingest-source');
      const dt = document.getElementById('ingest-date');
      const txt = document.getElementById('ingest-text');
      if (btn) {
        btn.disabled = locked;
        btn.textContent = locked ? 'Publishing...' : 'Publish Update';
      }
      if (src) src.disabled = locked;
      if (dt) dt.disabled = locked;
      if (txt) txt.disabled = locked;
      document.querySelectorAll('#pending-feed-grid .sample-card').forEach(c => {
        c.style.pointerEvents = locked ? 'none' : 'auto';
        c.style.opacity = locked ? '0.55' : '1';
      });
    }

    async function runIngest() {
      const raw_text = document.getElementById('ingest-text').value.trim();
      if (!raw_text) return;
      const outEl = document.getElementById('ingest-output');
      const source_title = document.getElementById('ingest-source').value.trim() || null;
      const source_date = document.getElementById('ingest-date').value.trim() || null;

      setIngestLocked(true);
      outEl.innerHTML = '<div class="meta-text">Extracting claims &amp; updating Relate...</div>';

      try {
        const res = await fetch('/api/ingest', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ raw_text, source_title, source_date })
        });
        const data = await res.json();
        if (!res.ok) {
          outEl.innerHTML = `<div class="meta-text" style="color:var(--red);">${data.detail}</div>`;
          return;
        }
        updateStats(data.stats);
        const isConflict = data.linked_relation === 'CONTRADICTS';
        outEl.innerHTML = `
          <div style="display:flex; align-items:center; gap:8px; padding:8px 12px; border-radius:8px; background:var(--bg-subtle); border:1px solid var(--border-hairline);">
            <span class="micro-badge ${isConflict ? 'focal' : 'pos'}">${isConflict ? 'Needs Attention' : 'Published'}</span>
            <span class="meta-text" style="color:var(--text-primary);">${isConflict ? 'Flagged in Needs Attention' : 'Published to Relate'} &mdash; <strong>${data.target_entity}</strong></span>
          </div>
        `;
        document.getElementById('ingest-source').value = '';
        document.getElementById('ingest-date').value = '';
        document.getElementById('ingest-text').value = '';
        loadRadar();
        loadCorpusList();
      } finally {
        setIngestLocked(false);
      }
    }

    function setCypher(q) { document.getElementById('cypher-input').value = q; runCypher(); }

    async function runCypher() {
      const cypher = document.getElementById('cypher-input').value;
      const res = await fetch('/api/cypher', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cypher })
      });
      const data = await res.json();
      if (!res.ok) {
        document.getElementById('cypher-output').innerHTML = `<p style="color:var(--red)">${data.detail}</p>`;
        return;
      }
      if (!data.rows.length) {
        document.getElementById('cypher-output').innerHTML = `<p class="meta-text">0 rows returned (${data.elapsed_ms ?? 0} ms).</p>`;
        return;
      }
      const cols = Object.keys(data.rows[0]);
      document.getElementById('cypher-output').innerHTML = `
        <div class="meta-text" style="margin-bottom:6px;">${data.count} row(s) &bull; ${data.elapsed_ms ?? 0} ms</div>
        <table class="data-table">
          <thead><tr>${cols.map(c => `<th>${c}</th>`).join('')}</tr></thead>
          <tbody>${data.rows.map(r => `<tr>${cols.map(c => `<td>${r[c] ?? ''}</td>`).join('')}</tr>`).join('')}</tbody>
        </table>
      `;
    }

    loadRadar();
    loadCorpusList();
    const initialHash = window.location.hash.replace('#', '');
    if (['landscape', 'ask', 'needs-attention', 'feed'].includes(initialHash)) {
      showTab(initialHash);
    }
  </script>
</body>
</html>
"""
