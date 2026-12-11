"""Deterministic builder for CuraThread's persistent Relate store (data/pharma_intel.rl)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import relate

from curathread.db import get_db_path
from curathread.embeddings import embed_text


def _create_base_entities(conn: Any) -> None:
    """Create MoAs, Indications, Routes of Administration, Companies, Executives, Drugs, and Trials."""
    moas = [
        {"id": "moa_glp1_gip", "name": "GLP-1 / GIP Dual Agonist", "target_pathway": "GLP1R + GIPR co-agonism"},
        {"id": "moa_glp1", "name": "GLP-1 Receptor Agonist", "target_pathway": "GLP1R selective agonism"},
        {"id": "moa_glp1_gip_ant", "name": "GLP-1R Agonist / GIPR Antagonist", "target_pathway": "GLP1R agonism + GIPR antagonism"},
        {"id": "moa_glp1_glucagon", "name": "GLP-1 / Glucagon Dual Agonist", "target_pathway": "GLP1R + GCGR co-agonism"},
        {"id": "moa_triple", "name": "GLP-1 / GIP / Glucagon Triple Agonist", "target_pathway": "GLP1R + GIPR + GCGR"},
        {"id": "moa_glp1_amylin", "name": "GLP-1 / Amylin Combination", "target_pathway": "GLP1R + Amylin receptor"},
    ]
    for m in moas:
        conn.execute("CREATE (:MoA {id: $id, name: $name, target_pathway: $target_pathway})", m)

    indications = [
        {"id": "ind_obesity", "name": "Obesity", "therapeutic_area": "Metabolic"},
        {"id": "ind_mash", "name": "MASH", "therapeutic_area": "Hepatology / Metabolic"},
        {"id": "ind_t2d", "name": "Type 2 Diabetes", "therapeutic_area": "Endocrinology"},
        {"id": "ind_cv", "name": "Cardiovascular Risk", "therapeutic_area": "Cardiometabolic"},
    ]
    for ind in indications:
        conn.execute("CREATE (:Indication {id: $id, name: $name, therapeutic_area: $therapeutic_area})", ind)

    routes = [
        {"id": "roa_oral_sm", "name": "Oral Small Molecule"},
        {"id": "roa_oral_pep", "name": "Oral Peptide"},
        {"id": "roa_weekly_sc", "name": "Weekly Subcutaneous"},
        {"id": "roa_monthly_sc", "name": "Monthly Injectable"},
    ]
    for r in routes:
        conn.execute("CREATE (:RouteOfAdmin {id: $id, name: $name})", r)

    companies = [
        {"id": "comp_curabio", "name": "CuraBio Therapeutics", "ticker": "CURA", "company_type": "Focal Biotech"},
        {"id": "comp_nvo", "name": "Novo Nordisk", "ticker": "NVO", "company_type": "Large Pharma"},
        {"id": "comp_lly", "name": "Eli Lilly", "ticker": "LLY", "company_type": "Large Pharma"},
        {"id": "comp_amgn", "name": "Amgen", "ticker": "AMGN", "company_type": "Large Biotech"},
        {"id": "comp_vktx", "name": "Viking Therapeutics", "ticker": "VKTX", "company_type": "Clinical Biotech"},
        {"id": "comp_gpcr", "name": "Structure Therapeutics", "ticker": "GPCR", "company_type": "Clinical Biotech"},
        {"id": "comp_zeal", "name": "Zealand Pharma", "ticker": "ZEAL", "company_type": "Clinical Biotech"},
        {"id": "comp_rhhby", "name": "Roche / Carmot", "ticker": "RHHBY", "company_type": "Large Pharma"},
    ]
    for c in companies:
        conn.execute("CREATE (:Company {id: $id, name: $name, ticker: $ticker, company_type: $company_type})", c)

    executives = [
        {"id": "exec_elena", "name": "Elena Vance", "role": "CEO"},
        {"id": "exec_lars", "name": "Lars Fruergaard Jorgensen", "role": "Former President & CEO"},
        {"id": "exec_maziar", "name": "Maziar Mike Doustdar", "role": "President & CEO"},
        {"id": "exec_ricks", "name": "David Ricks", "role": "Chair & CEO"},
        {"id": "exec_bradway", "name": "Robert Bradway", "role": "Chair & CEO"},
        {"id": "exec_lian", "name": "Brian Lian", "role": "President & CEO"},
        {"id": "exec_stevens", "name": "Raymond Stevens", "role": "Founder & CEO"},
        {"id": "exec_steensberg", "name": "Adam Steensberg", "role": "President & CEO"},
        {"id": "exec_schinecker", "name": "Thomas Schinecker", "role": "CEO"},
        {"id": "exec_schindler", "name": "Marcus Schindler", "role": "EVP & CSO"},
        {"id": "exec_skovronsky", "name": "Dan Skovronsky", "role": "EVP & CSO"},
        {"id": "exec_bradner", "name": "Jay Bradner", "role": "EVP R&D & CSO"},
        {"id": "exec_chakravarthy", "name": "Manu Chakravarthy", "role": "SVP Metabolic R&D"},
    ]
    for ex in executives:
        conn.execute("CREATE (:Executive {id: $id, name: $name, role: $role})", ex)

    leadership_links = [
        ("exec_elena", "comp_curabio", "2023-01-01", True),
        ("exec_lars", "comp_nvo", "2017-01-01", False),
        ("exec_maziar", "comp_nvo", "2025-08-07", True),
        ("exec_ricks", "comp_lly", "2017-01-01", True),
        ("exec_bradway", "comp_amgn", "2012-05-01", True),
        ("exec_lian", "comp_vktx", "2012-09-01", True),
        ("exec_stevens", "comp_gpcr", "2019-03-01", True),
        ("exec_steensberg", "comp_zeal", "2022-04-01", True),
        ("exec_schinecker", "comp_rhhby", "2023-03-01", True),
        ("exec_schindler", "comp_nvo", "2021-03-01", True),
        ("exec_skovronsky", "comp_lly", "2018-06-01", True),
        ("exec_bradner", "comp_amgn", "2024-01-01", True),
        ("exec_chakravarthy", "comp_rhhby", "2024-02-01", True),
    ]
    for exec_id, comp_id, since, is_current in leadership_links:
        conn.execute(
            """
            MATCH (e:Executive {id: $exec_id}), (c:Company {id: $comp_id})
            CREATE (e)-[:LEADS {since: $since, is_current: $is_current}]->(c)
            """,
            {"exec_id": exec_id, "comp_id": comp_id, "since": since, "is_current": is_current},
        )
    conn.execute(
        """
        MATCH (e:Executive {id: 'exec_lars'}), (c:Company {id: 'comp_nvo'})
        CREATE (e)-[:PREVIOUSLY_AT {period: '2017-2025', outcome: 'Stepped down Aug 2025'}]->(c)
        """
    )

    drugs = [
        {
            "id": "drug_ct101", "name": "CT-101", "is_focal": True,
            "modality": "Oral Small Molecule", "current_phase": "Phase 2a", "status": "Active",
            "company_id": "comp_curabio", "moa_id": "moa_glp1_gip",
            "route_ids": ["roa_oral_sm"], "indication_ids": ["ind_obesity", "ind_mash"],
        },
        {
            "id": "drug_orforglipron", "name": "Orforglipron", "is_focal": False,
            "modality": "Oral Small Molecule", "current_phase": "Phase 3", "status": "Active",
            "company_id": "comp_lly", "moa_id": "moa_glp1",
            "route_ids": ["roa_oral_sm"], "indication_ids": ["ind_obesity", "ind_t2d"],
        },
        {
            "id": "drug_vk2735", "name": "VK2735", "is_focal": False,
            "modality": "Peptide (Oral & SubQ)", "current_phase": "Phase 2", "status": "Active",
            "company_id": "comp_vktx", "moa_id": "moa_glp1_gip",
            "route_ids": ["roa_oral_pep", "roa_weekly_sc"], "indication_ids": ["ind_obesity", "ind_mash"],
        },
        {
            "id": "drug_aleniglipron", "name": "Aleniglipron", "is_focal": False,
            "modality": "Oral Small Molecule", "current_phase": "Phase 2b", "status": "Active",
            "company_id": "comp_gpcr", "moa_id": "moa_glp1",
            "route_ids": ["roa_oral_sm"], "indication_ids": ["ind_obesity"],
        },
        {
            "id": "drug_tirzepatide", "name": "Tirzepatide", "is_focal": False,
            "modality": "Peptide", "current_phase": "Approved", "status": "Marketed",
            "company_id": "comp_lly", "moa_id": "moa_glp1_gip",
            "route_ids": ["roa_weekly_sc"], "indication_ids": ["ind_obesity", "ind_mash", "ind_t2d", "ind_cv"],
        },
        {
            "id": "drug_semaglutide", "name": "Semaglutide", "is_focal": False,
            "modality": "Peptide", "current_phase": "Approved", "status": "Marketed",
            "company_id": "comp_nvo", "moa_id": "moa_glp1",
            "route_ids": ["roa_weekly_sc", "roa_oral_pep"], "indication_ids": ["ind_obesity", "ind_mash", "ind_t2d", "ind_cv"],
        },
        {
            "id": "drug_maritide", "name": "MariTide", "is_focal": False,
            "modality": "Antibody-Peptide Conjugate", "current_phase": "Phase 3", "status": "Active",
            "company_id": "comp_amgn", "moa_id": "moa_glp1_gip_ant",
            "route_ids": ["roa_monthly_sc"], "indication_ids": ["ind_obesity", "ind_cv"],
        },
        {
            "id": "drug_survodutide", "name": "Survodutide", "is_focal": False,
            "modality": "Peptide", "current_phase": "Phase 3", "status": "Active",
            "company_id": "comp_zeal", "moa_id": "moa_glp1_glucagon",
            "route_ids": ["roa_weekly_sc"], "indication_ids": ["ind_obesity", "ind_mash"],
        },
        {
            "id": "drug_ct996", "name": "CT-996", "is_focal": False,
            "modality": "Oral Small Molecule", "current_phase": "Phase 1b", "status": "Active",
            "company_id": "comp_rhhby", "moa_id": "moa_glp1",
            "route_ids": ["roa_oral_sm"], "indication_ids": ["ind_obesity"],
        },
        {
            "id": "drug_ct388", "name": "CT-388", "is_focal": False,
            "modality": "Peptide", "current_phase": "Phase 2", "status": "Active",
            "company_id": "comp_rhhby", "moa_id": "moa_glp1_gip",
            "route_ids": ["roa_weekly_sc"], "indication_ids": ["ind_obesity", "ind_t2d"],
        },
        {
            "id": "drug_cagrisema", "name": "CagriSema", "is_focal": False,
            "modality": "Peptide Combination", "current_phase": "Phase 3", "status": "Active",
            "company_id": "comp_nvo", "moa_id": "moa_glp1_amylin",
            "route_ids": ["roa_weekly_sc"], "indication_ids": ["ind_obesity", "ind_t2d"],
        },
        {
            "id": "drug_retatrutide", "name": "Retatrutide", "is_focal": False,
            "modality": "Peptide", "current_phase": "Phase 3", "status": "Active",
            "company_id": "comp_lly", "moa_id": "moa_triple",
            "route_ids": ["roa_weekly_sc"], "indication_ids": ["ind_obesity", "ind_mash", "ind_t2d"],
        },
    ]

    for d in drugs:
        conn.execute(
            """
            CREATE (:Drug {
                id: $id, name: $name, is_focal: $is_focal,
                modality: $modality, current_phase: $current_phase, status: $status
            })
            """,
            {k: d[k] for k in ("id", "name", "is_focal", "modality", "current_phase", "status")},
        )
        conn.execute(
            "MATCH (c:Company {id: $comp_id}), (d:Drug {id: $drug_id}) CREATE (c)-[:DEVELOPS]->(d)",
            {"comp_id": d["company_id"], "drug_id": d["id"]},
        )
        conn.execute(
            "MATCH (d:Drug {id: $drug_id}), (m:MoA {id: $moa_id}) CREATE (d)-[:HAS_MOA]->(m)",
            {"drug_id": d["id"], "moa_id": d["moa_id"]},
        )
        for roa_id in d["route_ids"]:
            conn.execute(
                "MATCH (d:Drug {id: $drug_id}), (r:RouteOfAdmin {id: $roa_id}) CREATE (d)-[:ADMINISTERED_VIA]->(r)",
                {"drug_id": d["id"], "roa_id": roa_id},
            )
        for ind_id in d["indication_ids"]:
            conn.execute(
                "MATCH (d:Drug {id: $drug_id}), (i:Indication {id: $ind_id}) CREATE (d)-[:TARGETS_INDICATION]->(i)",
                {"drug_id": d["id"], "ind_id": ind_id},
            )

    trials = [
        {"id": "trial_cura_obese_2", "nct_id": "NCT06101204", "name": "CURA-OBESE-2", "phase": "Phase 2a", "status": "Active", "enrollment": 240, "readout_date": "2025-06-21", "primary_endpoint": "16-week % weight loss", "drug_id": "drug_ct101"},
        {"id": "trial_cura_mash_2a", "nct_id": "NCT06101288", "name": "CURA-MASH-2A", "phase": "Phase 2a", "status": "Active", "enrollment": 180, "readout_date": "2025-06-21", "primary_endpoint": "MRI-PDFF liver fat reduction", "drug_id": "drug_ct101"},
        {"id": "trial_achieve", "nct_id": "NCT05869903", "name": "ACHIEVE-1", "phase": "Phase 3", "status": "Active", "enrollment": 559, "readout_date": "2025-09-17", "primary_endpoint": "HbA1c & weight change at 40 weeks", "drug_id": "drug_orforglipron"},
        {"id": "trial_attain", "nct_id": "NCT05869916", "name": "ATTAIN-1", "phase": "Phase 3", "status": "Active", "enrollment": 3000, "readout_date": "2026-04-01", "primary_endpoint": "72-week % weight loss in obesity", "drug_id": "drug_orforglipron"},
        {"id": "trial_surmount_1", "nct_id": "NCT04184622", "name": "SURMOUNT-1", "phase": "Phase 3", "status": "Completed", "enrollment": 2539, "readout_date": "2022-04-28", "primary_endpoint": "72-week % body weight change (20.9%)", "drug_id": "drug_tirzepatide"},
        {"id": "trial_surmount_2", "nct_id": "NCT04657003", "name": "SURMOUNT-2", "phase": "Phase 3", "status": "Completed", "enrollment": 938, "readout_date": "2023-06-26", "primary_endpoint": "72-week weight loss in T2D + obesity", "drug_id": "drug_tirzepatide"},
        {"id": "trial_synergy_nash", "nct_id": "NCT04166773", "name": "SYNERGY-NASH", "phase": "Phase 2", "status": "Completed", "enrollment": 190, "readout_date": "2024-06-24", "primary_endpoint": "MASH resolution & fibrosis improvement", "drug_id": "drug_tirzepatide"},
        {"id": "trial_step_1", "nct_id": "NCT03548935", "name": "STEP-1", "phase": "Phase 3", "status": "Completed", "enrollment": 1961, "readout_date": "2021-02-10", "primary_endpoint": "68-week % weight loss (14.9%)", "drug_id": "drug_semaglutide"},
        {"id": "trial_oasis_1", "nct_id": "NCT05035095", "name": "OASIS-1", "phase": "Phase 3", "status": "Completed", "enrollment": 667, "readout_date": "2023-06-25", "primary_endpoint": "Oral semaglutide 50mg weight loss (15.1%)", "drug_id": "drug_semaglutide"},
        {"id": "trial_select", "nct_id": "NCT03574597", "name": "SELECT", "phase": "Phase 3", "status": "Completed", "enrollment": 17604, "readout_date": "2023-11-11", "primary_endpoint": "20% MACE cardiovascular risk reduction", "drug_id": "drug_semaglutide"},
        {"id": "trial_maritime", "nct_id": "NCT05669599", "name": "MARITIME-1", "phase": "Phase 3", "status": "Recruiting", "enrollment": 3500, "readout_date": "2027-01-15", "primary_endpoint": "52-week % weight loss with monthly dosing", "drug_id": "drug_maritide"},
        {"id": "trial_venture", "nct_id": "NCT06068946", "name": "VENTURE", "phase": "Phase 2", "status": "Completed", "enrollment": 176, "readout_date": "2024-02-27", "primary_endpoint": "13-week SubQ weight loss (14.7%)", "drug_id": "drug_vk2735"},
        {"id": "trial_venture_oral", "nct_id": "NCT06244121", "name": "VENTURE-Oral", "phase": "Phase 2", "status": "Active", "enrollment": 280, "readout_date": "2025-11-05", "primary_endpoint": "Oral tablet weight reduction at 28 days", "drug_id": "drug_vk2735"},
        {"id": "trial_access", "nct_id": "NCT06693843", "name": "ACCESS-2b", "phase": "Phase 2b", "status": "Recruiting", "enrollment": 300, "readout_date": "2026-06-01", "primary_endpoint": "36-week % weight loss in obesity", "drug_id": "drug_aleniglipron"},
        {"id": "trial_liverage", "nct_id": "NCT06309992", "name": "LIVERAGE", "phase": "Phase 3", "status": "Active", "enrollment": 1800, "readout_date": "2027-03-01", "primary_endpoint": "MASH resolution without fibrosis worsening", "drug_id": "drug_survodutide"},
        {"id": "trial_synchronize", "nct_id": "NCT06066515", "name": "SYNCHRONIZE-1", "phase": "Phase 3", "status": "Active", "enrollment": 725, "readout_date": "2026-08-01", "primary_endpoint": "76-week % weight loss in obesity", "drug_id": "drug_survodutide"},
        {"id": "trial_redefine_1", "nct_id": "NCT05567796", "name": "REDEFINE-1", "phase": "Phase 3", "status": "Completed", "enrollment": 3417, "readout_date": "2024-12-20", "primary_endpoint": "68-week % weight loss (22.7% completers)", "drug_id": "drug_cagrisema"},
        {"id": "trial_triumph_1", "nct_id": "NCT05929066", "name": "TRIUMPH-1", "phase": "Phase 3", "status": "Recruiting", "enrollment": 2100, "readout_date": "2026-10-01", "primary_endpoint": "Triple-agonist weight loss at 72 weeks", "drug_id": "drug_retatrutide"},
        {"id": "trial_ct388_p2", "nct_id": "NCT06525935", "name": "CT-388-P2", "phase": "Phase 2", "status": "Active", "enrollment": 360, "readout_date": "2026-05-01", "primary_endpoint": "24-week weight reduction", "drug_id": "drug_ct388"},
    ]
    for t in trials:
        conn.execute(
            """
            CREATE (:ClinicalTrial {
                id: $id, nct_id: $nct_id, name: $name,
                phase: $phase, status: $status, enrollment: $enrollment,
                readout_date: $readout_date, primary_endpoint: $primary_endpoint
            })
            """,
            {k: t[k] for k in ("id", "nct_id", "name", "phase", "status", "enrollment", "readout_date", "primary_endpoint")},
        )
        conn.execute(
            "MATCH (d:Drug {id: $drug_id}), (t:ClinicalTrial {id: $trial_id}) CREATE (d)-[:EVALUATED_IN]->(t)",
            {"drug_id": t["drug_id"], "trial_id": t["id"]},
        )


def _create_events_and_claims(conn: Any) -> None:
    """Create ConferenceReports, NewsEvents, CommercialMetrics, SignalClaims, and temporal/epistemic links."""
    conferences = [
        {"id": "conf_ada_2024", "title": "ADA 2024: SYNERGY-NASH & SURMOUNT-2 Readouts", "conference": "ADA 2024", "date": "2024-06-24", "source_url": "https://diabetesjournals.org/ada-2024", "drug_id": "drug_tirzepatide"},
        {"id": "conf_acc_2024", "title": "ACC 2024: SELECT Cardiovascular Outcomes in Obesity", "conference": "ACC 2024", "date": "2024-04-06", "source_url": "https://acc.org/select-2024", "drug_id": "drug_semaglutide"},
        {"id": "conf_easd_2024", "title": "EASD 2024: Retatrutide & CT-388 Metabolic Updates", "conference": "EASD 2024", "date": "2024-09-12", "source_url": "https://easd.org/2024", "drug_id": "drug_retatrutide"},
        {"id": "conf_ow_2024", "title": "ObesityWeek 2024: VK2735 Oral & SubQ Data", "conference": "ObesityWeek 2024", "date": "2024-11-05", "source_url": "https://obesityweek.org/2024", "drug_id": "drug_vk2735"},
        {"id": "conf_ada_2025", "title": "ADA 2025 Abstract #1042: CT-101 Phase 2a Obesity & MASH", "conference": "ADA 2025", "date": "2025-06-21", "source_url": "https://diabetesjournals.org/ada-2025-ct101", "drug_id": "drug_ct101"},
        {"id": "conf_easl_2025", "title": "EASL 2025: Survodutide LIVERAGE MASH Fibrosis Update", "conference": "EASL 2025", "date": "2025-05-14", "source_url": "https://easl.eu/2025-survodutide", "drug_id": "drug_survodutide"},
        {"id": "conf_easd_2025", "title": "EASD 2025 Oral GLP-1 Symposium: Orforglipron 36-Week Data", "conference": "EASD 2025", "date": "2025-09-17", "source_url": "https://easd.org/2025-orforglipron", "drug_id": "drug_orforglipron"},
        {"id": "conf_obesityweek_2025", "title": "ObesityWeek 2025 Poster: MariTide Monthly Maintenance Tolerability", "conference": "ObesityWeek 2025", "date": "2025-11-04", "source_url": "https://obesityweek.org/2025-maritide", "drug_id": "drug_maritide"},
    ]
    for c in conferences:
        conn.execute(
            "CREATE (:ConferenceReport {id: $id, title: $title, conference: $conference, date: $date, source_url: $source_url})",
            {k: c[k] for k in ("id", "title", "conference", "date", "source_url")},
        )
        conn.execute(
            "MATCH (cr:ConferenceReport {id: $cid}), (d:Drug {id: $did}) CREATE (cr)-[:DISCUSSES]->(d)",
            {"cid": c["id"], "did": c["drug_id"]},
        )

    conference_trial_links = [
        ("conf_ada_2024", "trial_synergy_nash"),
        ("conf_ada_2024", "trial_surmount_2"),
        ("conf_acc_2024", "trial_select"),
        ("conf_acc_2024", "trial_step_1"),
        ("conf_easd_2024", "trial_triumph_1"),
        ("conf_easd_2024", "trial_ct388_p2"),
        ("conf_ow_2024", "trial_venture"),
        ("conf_ow_2024", "trial_venture_oral"),
        ("conf_ada_2025", "trial_cura_obese_2"),
        ("conf_ada_2025", "trial_cura_mash_2a"),
        ("conf_ada_2025", "trial_access"),
        ("conf_easl_2025", "trial_liverage"),
        ("conf_easl_2025", "trial_synchronize"),
        ("conf_easd_2025", "trial_achieve"),
        ("conf_easd_2025", "trial_attain"),
        ("conf_obesityweek_2025", "trial_maritime"),
    ]
    for cid, tid in conference_trial_links:
        conn.execute(
            "MATCH (cr:ConferenceReport {id: $cid}), (t:ClinicalTrial {id: $tid}) CREATE (cr)-[:DISCUSSES]->(t)",
            {"cid": cid, "tid": tid},
        )

    news_events = [
        {"id": "news_nvo_ceo_2017", "headline": "Novo Nordisk Appoints Lars Fruergaard Jorgensen as President & CEO", "date": "2017-01-01", "category": "Leadership", "source": "Novo Nordisk Press Release", "target_id": "comp_nvo"},
        {"id": "news_nvo_ceo_2025", "headline": "Novo Nordisk Names Maziar Mike Doustdar President & CEO", "date": "2025-08-07", "category": "Leadership", "source": "Novo Nordisk Press Release", "target_id": "comp_nvo"},
        {"id": "news_amgn_p2_2024", "headline": "Amgen Reports MariTide Phase 2 Topline 20% Weight Loss at 52 Weeks", "date": "2024-11-26", "category": "Clinical", "source": "Amgen Investor Relations", "target_id": "drug_maritide"},
        {"id": "news_amgn_p3_2025", "headline": "Amgen Initiates Phase 3 MARITIME Program for Monthly MariTide", "date": "2025-03-10", "category": "Clinical", "source": "Amgen Investor Relations", "target_id": "drug_maritide"},
        {"id": "news_amgn_q1_2026", "headline": "Amgen Q1 2026 Call Notes 11% GI Discontinuation in Non-Titrated MariTide Arms", "date": "2026-02-12", "category": "Safety", "source": "Amgen Q1 2026 Investor Q&A", "target_id": "drug_maritide"},
        {"id": "news_fda_supply_2025", "headline": "FDA Declares Semaglutide Injection Shortage Resolved", "date": "2025-02-21", "category": "Supply", "source": "FDA Drug Shortages Database", "target_id": "drug_semaglutide"},
        {"id": "news_lly_q4_2025", "headline": "Eli Lilly Q4 2025 Call Highlights Orforglipron Early-Titration GI Nuance", "date": "2026-01-29", "category": "Safety", "source": "Eli Lilly Q4 2025 Earnings Call", "target_id": "drug_orforglipron"},
        {"id": "news_ct101_p1_2024", "headline": "CuraBio Completes CT-101 Phase 1 SAD/MAD Oral PK Study", "date": "2024-03-15", "category": "Clinical", "source": "CuraBio Press Release", "target_id": "drug_ct101"},
        {"id": "news_cagrisema_2025", "headline": "Novo Nordisk REDEFINE-1 CagriSema Readout Sparks Market Debate", "date": "2025-12-20", "category": "Efficacy", "source": "Novo Nordisk REDEFINE-1 Release", "target_id": "drug_cagrisema"},
        {"id": "news_cagrisema_analyst_2026", "headline": "Street Analysts Flag CagriSema 20.4% ITT Efficacy vs 25% Target", "date": "2026-01-10", "category": "Efficacy", "source": "BioPharma Consensus Note", "target_id": "drug_cagrisema"},
        {"id": "news_vk2735_cmc_2025", "headline": "Analyst Call Questions High-Dose Oral Peptide COGS for VK2735", "date": "2025-11-18", "category": "Supply", "source": "VKTX Q3 2025 Analyst Call", "target_id": "drug_vk2735"},
        {"id": "news_lly_zep_supply_2025", "headline": "FDA Confirms Tirzepatide Supply Availability Across All Doses", "date": "2025-01-15", "category": "Supply", "source": "FDA Drug Shortages Database", "target_id": "drug_tirzepatide"},
        {"id": "news_roche_ct388_2025", "headline": "Roche Advances CT-388 into Phase 2 Obesity & T2D Studies", "date": "2025-04-22", "category": "Clinical", "source": "Roche Pipeline Update", "target_id": "drug_ct388"},
        {"id": "news_reta_triumph_2025", "headline": "Eli Lilly Expands Retatrutide Phase 3 TRIUMPH Enrollment", "date": "2025-08-19", "category": "Clinical", "source": "Eli Lilly Clinical Update", "target_id": "drug_retatrutide"},
    ]
    for ne in news_events:
        conn.execute(
            "CREATE (:NewsEvent {id: $id, headline: $headline, date: $date, category: $category, source: $source})",
            {k: ne[k] for k in ("id", "headline", "date", "category", "source")},
        )
        conn.execute(
            "MATCH (n:NewsEvent {id: $nid}), (t {id: $tid}) CREATE (n)-[:MENTIONS]->(t)",
            {"nid": ne["id"], "tid": ne["target_id"]},
        )

    extra_news_mentions = [
        ("news_nvo_ceo_2017", "exec_lars"),
        ("news_nvo_ceo_2025", "exec_maziar"),
        ("news_nvo_ceo_2025", "exec_lars"),
        ("news_amgn_p2_2024", "comp_amgn"),
        ("news_amgn_p3_2025", "comp_amgn"),
        ("news_amgn_p3_2025", "trial_maritime"),
        ("news_amgn_q1_2026", "comp_amgn"),
        ("news_fda_supply_2025", "comp_nvo"),
        ("news_lly_q4_2025", "comp_lly"),
        ("news_lly_q4_2025", "trial_achieve"),
        ("news_ct101_p1_2024", "comp_curabio"),
        ("news_cagrisema_2025", "comp_nvo"),
        ("news_cagrisema_2025", "trial_redefine_1"),
        ("news_cagrisema_analyst_2026", "comp_nvo"),
        ("news_vk2735_cmc_2025", "comp_vktx"),
        ("news_vk2735_cmc_2025", "trial_venture_oral"),
        ("news_lly_zep_supply_2025", "comp_lly"),
        ("news_roche_ct388_2025", "comp_rhhby"),
        ("news_roche_ct388_2025", "trial_ct388_p2"),
        ("news_reta_triumph_2025", "comp_lly"),
        ("news_reta_triumph_2025", "trial_triumph_1"),
        ("news_lly_q4_2025", "exec_ricks"),
        ("news_amgn_q1_2026", "exec_bradway"),
        ("news_cagrisema_2025", "exec_schindler"),
        ("news_reta_triumph_2025", "exec_skovronsky"),
    ]
    for nid, tid in extra_news_mentions:
        conn.execute(
            "MATCH (n:NewsEvent {id: $nid}), (t {id: $tid}) CREATE (n)-[:MENTIONS]->(t)",
            {"nid": nid, "tid": tid},
        )

    metrics = [
        {"id": "metric_wegovy_2024", "period": "Q1 2024", "revenue_est": "$1.35B quarterly Wegovy sales", "uptake_signal": "High US demand exceeding starter-dose supply", "supply_status": "Constrained", "company_id": "comp_nvo", "drug_id": "drug_semaglutide"},
        {"id": "metric_wegovy_2025", "period": "Q4 2025", "revenue_est": "$2.8B quarterly Wegovy sales", "uptake_signal": "Broadening US & EU commercial access post-Catalent expansion", "supply_status": "Resolved", "company_id": "comp_nvo", "drug_id": "drug_semaglutide"},
        {"id": "metric_zepbound_2024", "period": "Q2 2024", "revenue_est": "$1.24B quarterly Zepbound sales", "uptake_signal": "Rapid commercial ramp with intermittent vial constraints", "supply_status": "Tight", "company_id": "comp_lly", "drug_id": "drug_tirzepatide"},
        {"id": "metric_zepbound_2025", "period": "Q4 2025", "revenue_est": "$3.1B quarterly Zepbound sales", "uptake_signal": "Expanded US employer formulary coverage", "supply_status": "Resolved", "company_id": "comp_lly", "drug_id": "drug_tirzepatide"},
        {"id": "metric_oral_glp1_tam", "period": "2026 Forecast", "revenue_est": "$18B oral GLP-1 segment TAM", "uptake_signal": "High patient preference for needle-free daily oral therapy", "supply_status": "Scaling", "company_id": "comp_lly", "drug_id": "drug_orforglipron"},
    ]
    for m in metrics:
        conn.execute(
            "CREATE (:CommercialMetric {id: $id, period: $period, revenue_est: $revenue_est, uptake_signal: $uptake_signal, supply_status: $supply_status})",
            {k: m[k] for k in ("id", "period", "revenue_est", "uptake_signal", "supply_status")},
        )
        conn.execute(
            """
            MATCH (c:Company {id: $cid}), (cm:CommercialMetric {id: $mid}), (d:Drug {id: $did})
            CREATE (c)-[:REPORTED]->(cm)-[:FOR_DRUG]->(d)
            """,
            {"cid": m["company_id"], "mid": m["id"], "did": m["drug_id"]},
        )

    claims = [
        # 1. CT-101
        {"id": "claim_ct101_p1", "claim_type": "TRIAL_PHASE", "subject_id": "drug_ct101", "statement": "CT-101 completed Phase 1 SAD/MAD healthy volunteer dosing with once-daily oral PK.", "polarity": "Positive", "valid_from": "2024-03-15", "valid_to": "2025-06-21", "is_current": False, "source_title": "CuraBio Press Release", "source_date": "2024-03-15", "source_node_id": "news_ct101_p1_2024"},
        {"id": "claim_ct101_p2a", "claim_type": "TRIAL_PHASE", "subject_id": "drug_ct101", "statement": "CT-101 is in Phase 2a (CURA-OBESE-2, NCT06101204) showing 11.4% weight loss at 16 weeks and -34% MRI-PDFF liver fat in MASH.", "polarity": "Positive", "valid_from": "2025-06-21", "valid_to": "", "is_current": True, "source_title": "ADA 2025 Abstract #1042", "source_date": "2025-06-21", "source_node_id": "conf_ada_2025"},
        {"id": "claim_ct101_safety", "claim_type": "SAFETY", "subject_id": "drug_ct101", "statement": "CT-101 showed 18% mild-to-moderate nausea in Week 1-2 titration with a low 3.2% GI discontinuation rate.", "polarity": "Positive", "valid_from": "2025-06-21", "valid_to": "", "is_current": True, "source_title": "ADA 2025 Abstract #1042", "source_date": "2025-06-21", "source_node_id": "conf_ada_2025"},
        # 2. Novo Nordisk CEO & Semaglutide Supply/CV
        {"id": "claim_nvo_ceo_2017", "claim_type": "LEADERSHIP", "subject_id": "comp_nvo", "statement": "Lars Fruergaard Jorgensen is President and CEO of Novo Nordisk.", "polarity": "Neutral", "valid_from": "2017-01-01", "valid_to": "2025-08-07", "is_current": False, "source_title": "Novo Nordisk Press Release (2017)", "source_date": "2017-01-01", "source_node_id": "news_nvo_ceo_2017"},
        {"id": "claim_nvo_ceo_2025", "claim_type": "LEADERSHIP", "subject_id": "comp_nvo", "statement": "Maziar Mike Doustdar is President and CEO of Novo Nordisk, succeeding Lars Fruergaard Jorgensen.", "polarity": "Neutral", "valid_from": "2025-08-07", "valid_to": "", "is_current": True, "source_title": "Novo Nordisk Press Release (Aug 2025)", "source_date": "2025-08-07", "source_node_id": "news_nvo_ceo_2025"},
        {"id": "claim_sema_supply_2024", "claim_type": "SUPPLY", "subject_id": "drug_semaglutide", "statement": "Semaglutide (Wegovy) starter doses face US supply constraints despite $1.35B quarterly sales.", "polarity": "Risk", "valid_from": "2024-05-02", "valid_to": "2025-02-21", "is_current": False, "source_title": "Q1 2024 Commercial Update", "source_date": "2024-05-02", "source_node_id": "metric_wegovy_2024"},
        {"id": "claim_sema_supply_2025", "claim_type": "SUPPLY", "subject_id": "drug_semaglutide", "statement": "FDA declared the semaglutide injection shortage resolved following Novo Nordisk Catalent capacity expansion.", "polarity": "Positive", "valid_from": "2025-02-21", "valid_to": "", "is_current": True, "source_title": "FDA Drug Shortages Database", "source_date": "2025-02-21", "source_node_id": "news_fda_supply_2025"},
        {"id": "claim_sema_select_2024", "claim_type": "EFFICACY", "subject_id": "drug_semaglutide", "statement": "SELECT trial confirmed 20% MACE cardiovascular risk reduction for semaglutide 2.4mg in obesity.", "polarity": "Positive", "valid_from": "2024-04-06", "valid_to": "", "is_current": True, "source_title": "ACC 2024 SELECT Presentation", "source_date": "2024-04-06", "source_node_id": "conf_acc_2024"},
        {"id": "claim_sema_comm_2025", "claim_type": "COMMERCIAL", "subject_id": "drug_semaglutide", "statement": "Wegovy reached $2.8B quarterly sales in Q4 2025 as US supply normalized.", "polarity": "Positive", "valid_from": "2025-12-31", "valid_to": "", "is_current": True, "source_title": "Q4 2025 Commercial Metric", "source_date": "2025-12-31", "source_node_id": "metric_wegovy_2025"},
        # 3. MariTide 3-step phase + Safety CONTRADICTS
        {"id": "claim_maritide_p2_rec", "claim_type": "TRIAL_PHASE", "subject_id": "drug_maritide", "statement": "MariTide (AMG 133) is in Phase 2 recruiting with encouraging interim monthly dosing signals.", "polarity": "Positive", "valid_from": "2024-05-02", "valid_to": "2024-11-26", "is_current": False, "source_title": "Amgen Q1 2024 Update", "source_date": "2024-05-02", "source_node_id": "trial_maritime"},
        {"id": "claim_maritide_p2_top", "claim_type": "TRIAL_PHASE", "subject_id": "drug_maritide", "statement": "MariTide Phase 2 topline readout delivered ~20% average weight loss at 52 weeks with monthly dosing.", "polarity": "Positive", "valid_from": "2024-11-26", "valid_to": "2025-03-10", "is_current": False, "source_title": "Amgen Phase 2 Topline Release", "source_date": "2024-11-26", "source_node_id": "news_amgn_p2_2024"},
        {"id": "claim_maritide_p3", "claim_type": "TRIAL_PHASE", "subject_id": "drug_maritide", "statement": "MariTide has advanced to the Phase 3 MARITIME registration program (NCT05669599) with multi-step dose escalation.", "polarity": "Positive", "valid_from": "2025-03-10", "valid_to": "", "is_current": True, "source_title": "Amgen MARITIME Initiation Release", "source_date": "2025-03-10", "source_node_id": "news_amgn_p3_2025"},
        {"id": "claim_maritide_ow_tol", "claim_type": "SAFETY", "subject_id": "drug_maritide", "statement": "ObesityWeek 2025 poster highlighted durable monthly weight loss and favorable maintenance tolerability for MariTide.", "polarity": "Positive", "valid_from": "2025-11-04", "valid_to": "", "is_current": True, "source_title": "ObesityWeek 2025 Poster", "source_date": "2025-11-04", "source_node_id": "conf_obesityweek_2025"},
        {"id": "claim_maritide_q1_gi", "claim_type": "SAFETY", "subject_id": "drug_maritide", "statement": "Amgen Q1 2026 investor Q&A disclosed ~11% GI-related discontinuation in non-titrated MariTide cohorts, requiring slower escalation.", "polarity": "Risk", "valid_from": "2026-02-12", "valid_to": "", "is_current": True, "source_title": "Amgen Q1 2026 Investor Q&A", "source_date": "2026-02-12", "source_node_id": "news_amgn_q1_2026"},
        # 4. Orforglipron CONTRADICTS + CORROBORATES
        {"id": "claim_orfor_easd_eff", "claim_type": "EFFICACY", "subject_id": "drug_orforglipron", "statement": "Orforglipron achieved 14.7% mean weight reduction at 36 weeks with convenient once-daily oral dosing and no food restrictions.", "polarity": "Positive", "valid_from": "2025-09-17", "valid_to": "", "is_current": True, "source_title": "EASD 2025 Oral GLP-1 Symposium", "source_date": "2025-09-17", "source_node_id": "conf_easd_2025"},
        {"id": "claim_orfor_q4_gi", "claim_type": "SAFETY", "subject_id": "drug_orforglipron", "statement": "Eli Lilly Q4 2025 earnings commentary flagged competitive pressure around early-titration GI nausea/vomiting for Orforglipron.", "polarity": "Mixed", "valid_from": "2026-01-29", "valid_to": "", "is_current": True, "source_title": "Eli Lilly Q4 2025 Earnings Call", "source_date": "2026-01-29", "source_node_id": "news_lly_q4_2025"},
        {"id": "claim_orfor_tam", "claim_type": "COMMERCIAL", "subject_id": "drug_orforglipron", "statement": "Oral GLP-1 segment forecast at $18B+ TAM driven by needle-free convenience of small molecules like Orforglipron.", "polarity": "Positive", "valid_from": "2026-01-20", "valid_to": "", "is_current": True, "source_title": "2026 Oral GLP-1 Market Forecast", "source_date": "2026-01-20", "source_node_id": "metric_oral_glp1_tam"},
        # 5. CagriSema CONTRADICTS
        {"id": "claim_cagri_redefine", "claim_type": "EFFICACY", "subject_id": "drug_cagrisema", "statement": "CagriSema achieved 22.7% weight loss in REDEFINE-1 completers, demonstrating strong GLP-1/amylin synergy.", "polarity": "Positive", "valid_from": "2025-12-20", "valid_to": "", "is_current": True, "source_title": "Novo Nordisk REDEFINE-1 Release", "source_date": "2025-12-20", "source_node_id": "news_cagrisema_2025"},
        {"id": "claim_cagri_street", "claim_type": "EFFICACY", "subject_id": "drug_cagrisema", "statement": "BioPharma consensus noted CagriSema's 20.4% ITT efficacy fell short of the 25% benchmark expected by investors.", "polarity": "Risk", "valid_from": "2026-01-10", "valid_to": "", "is_current": True, "source_title": "BioPharma Consensus Note", "source_date": "2026-01-10", "source_node_id": "news_cagrisema_analyst_2026"},
        # 6. VK2735 CONTRADICTS (Efficacy vs Oral Peptide COGS/Supply)
        {"id": "claim_vk2735_p2", "claim_type": "TRIAL_PHASE", "subject_id": "drug_vk2735", "statement": "VK2735 (GLP-1/GIP dual agonist) is in Phase 2 VENTURE-Oral and SubQ trials, showing up to 14.7% weight loss at 13 weeks.", "polarity": "Positive", "valid_from": "2024-11-05", "valid_to": "", "is_current": True, "source_title": "ObesityWeek 2024 VK2735 Presentation", "source_date": "2024-11-05", "source_node_id": "conf_ow_2024"},
        {"id": "claim_vk2735_cogs", "claim_type": "SUPPLY", "subject_id": "drug_vk2735", "statement": "Analyst call flagged high-dose oral peptide manufacturing COGS and API scale-up risk for VK2735 vs. small molecules.", "polarity": "Risk", "valid_from": "2025-11-18", "valid_to": "", "is_current": True, "source_title": "VKTX Q3 2025 Analyst Call", "source_date": "2025-11-18", "source_node_id": "news_vk2735_cmc_2025"},
        # 7. Tirzepatide Supply SUPERSEDES + MASH CORROBORATES
        {"id": "claim_tirz_supply_2024", "claim_type": "SUPPLY", "subject_id": "drug_tirzepatide", "statement": "Zepbound experienced intermittent US vial supply constraints during Q2 2024 commercial ramp.", "polarity": "Risk", "valid_from": "2024-07-01", "valid_to": "2025-01-15", "is_current": False, "source_title": "Q2 2024 Commercial Update", "source_date": "2024-07-01", "source_node_id": "metric_zepbound_2024"},
        {"id": "claim_tirz_supply_2025", "claim_type": "SUPPLY", "subject_id": "drug_tirzepatide", "statement": "FDA confirmed Tirzepatide supply availability across all doses as Zepbound reached $3.1B quarterly sales.", "polarity": "Positive", "valid_from": "2025-01-15", "valid_to": "", "is_current": True, "source_title": "FDA Drug Shortages Database", "source_date": "2025-01-15", "source_node_id": "news_lly_zep_supply_2025"},
        {"id": "claim_tirz_synergy", "claim_type": "EFFICACY", "subject_id": "drug_tirzepatide", "statement": "SYNERGY-NASH Phase 2 showed up to 51.8% fibrosis improvement in MASH with GLP-1/GIP dual agonism.", "polarity": "Positive", "valid_from": "2024-06-24", "valid_to": "", "is_current": True, "source_title": "ADA 2024 SYNERGY-NASH", "source_date": "2024-06-24", "source_node_id": "conf_ada_2024"},
        {"id": "claim_tirz_comm_2025", "claim_type": "COMMERCIAL", "subject_id": "drug_tirzepatide", "statement": "Zepbound achieved $3.1B quarterly sales in Q4 2025 with expanded US employer formulary coverage.", "polarity": "Positive", "valid_from": "2025-12-31", "valid_to": "", "is_current": True, "source_title": "Q4 2025 Zepbound Commercial Metric", "source_date": "2025-12-31", "source_node_id": "metric_zepbound_2025"},
        # 8. Structure, Zealand, Roche, Retatrutide
        {"id": "claim_aleniglipron_p2b", "claim_type": "TRIAL_PHASE", "subject_id": "drug_aleniglipron", "statement": "Aleniglipron (GSBR-1290) is in Phase 2b ACCESS (NCT06693843) after 6.2% placebo-adjusted weight loss at 12 weeks.", "polarity": "Positive", "valid_from": "2025-06-03", "valid_to": "", "is_current": True, "source_title": "ADA 2025 Structure Therapeutics Update", "source_date": "2025-06-03", "source_node_id": "trial_access"},
        {"id": "claim_survodutide_p3", "claim_type": "TRIAL_PHASE", "subject_id": "drug_survodutide", "statement": "Survodutide is in Phase 3 LIVERAGE (MASH) and SYNCHRONIZE (Obesity) following 83% MASH improvement in Phase 2.", "polarity": "Positive", "valid_from": "2025-05-14", "valid_to": "", "is_current": True, "source_title": "EASL 2025 & Zealand Pharma Pipeline", "source_date": "2025-05-14", "source_node_id": "conf_easl_2025"},
        {"id": "claim_ct388_p2", "claim_type": "TRIAL_PHASE", "subject_id": "drug_ct388", "statement": "Roche advanced CT-388 into Phase 2 obesity & T2D trials after 18.8% placebo-adjusted weight loss at 24 weeks.", "polarity": "Positive", "valid_from": "2025-04-22", "valid_to": "", "is_current": True, "source_title": "Roche Pipeline Update", "source_date": "2025-04-22", "source_node_id": "news_roche_ct388_2025"},
        {"id": "claim_reta_p3", "claim_type": "TRIAL_PHASE", "subject_id": "drug_retatrutide", "statement": "Retatrutide (triple agonist) is enrolling Phase 3 TRIUMPH trials following 24.2% weight loss in Phase 2.", "polarity": "Positive", "valid_from": "2025-08-19", "valid_to": "", "is_current": True, "source_title": "Eli Lilly Clinical Update", "source_date": "2025-08-19", "source_node_id": "news_reta_triumph_2025"},
    ]

    for cl in claims:
        params = {k: cl[k] for k in ("id", "claim_type", "subject_id", "statement", "polarity", "valid_from", "valid_to", "is_current", "source_title", "source_date")}
        params["embedding"] = embed_text(cl["statement"])
        conn.execute(
            """
            CREATE (:SignalClaim {
                id: $id, claim_type: $claim_type, subject_id: $subject_id,
                statement: $statement, polarity: $polarity,
                valid_from: $valid_from, valid_to: $valid_to,
                is_current: $is_current, source_title: $source_title, source_date: $source_date,
                embedding: $embedding
            })
            """,
            params,
        )
        conn.execute(
            "MATCH (src {id: $src_id}), (c:SignalClaim {id: $cid}) CREATE (src)-[:ASSERTS]->(c)",
            {"src_id": cl["source_node_id"], "cid": cl["id"]},
        )
        conn.execute(
            "MATCH (c:SignalClaim {id: $cid}), (subj {id: $subj_id}) CREATE (c)-[:ABOUT]->(subj)",
            {"cid": cl["id"], "subj_id": cl["subject_id"]},
        )

    supersedes_edges = [
        ("claim_ct101_p2a", "claim_ct101_p1", "Phase 1 completed; advanced to Phase 2a CURA-OBESE-2", "2025-06-21"),
        ("claim_nvo_ceo_2025", "claim_nvo_ceo_2017", "Executive leadership transition at Novo Nordisk", "2025-08-07"),
        ("claim_sema_supply_2025", "claim_sema_supply_2024", "Manufacturing expansion resolved US shortage", "2025-02-21"),
        ("claim_tirz_supply_2025", "claim_tirz_supply_2024", "FDA confirmed Tirzepatide supply availability", "2025-01-15"),
        ("claim_maritide_p2_top", "claim_maritide_p2_rec", "Phase 2 topline 52-week readout reported", "2024-11-26"),
        ("claim_maritide_p3", "claim_maritide_p2_top", "Advanced into Phase 3 MARITIME registration trials", "2025-03-10"),
    ]
    for new_id, old_id, reason, changed_at in supersedes_edges:
        conn.execute(
            """
            MATCH (n:SignalClaim {id: $new_id}), (o:SignalClaim {id: $old_id})
            CREATE (n)-[:SUPERSEDES {reason: $reason, changed_at: $changed_at}]->(o)
            """,
            {"new_id": new_id, "old_id": old_id, "reason": reason, "changed_at": changed_at},
        )

    contradicts_edges = [
        ("claim_maritide_q1_gi", "claim_maritide_ow_tol", "GI Tolerability & Discontinuation"),
        ("claim_orfor_q4_gi", "claim_orfor_easd_eff", "Oral Convenience vs. Early-Titration GI"),
        ("claim_cagri_street", "claim_cagri_redefine", "Headline Efficacy vs. Street Benchmark"),
        ("claim_vk2735_cogs", "claim_vk2735_p2", "Oral Peptide COGS vs. Clinical Efficacy"),
    ]
    for a_id, b_id, dim in contradicts_edges:
        conn.execute(
            """
            MATCH (a:SignalClaim {id: $a_id}), (b:SignalClaim {id: $b_id})
            CREATE (a)-[:CONTRADICTS {dimension: $dim, status: 'OPEN'}]->(b)
            """,
            {"a_id": a_id, "b_id": b_id, "dim": dim},
        )

    corroborates_edges = [
        ("claim_sema_comm_2025", "claim_sema_supply_2025"),
        ("claim_tirz_comm_2025", "claim_tirz_supply_2025"),
        ("claim_orfor_tam", "claim_orfor_easd_eff"),
        ("claim_ct101_p2a", "claim_tirz_synergy"),
    ]
    for a_id, b_id in corroborates_edges:
        conn.execute(
            """
            MATCH (a:SignalClaim {id: $a_id}), (b:SignalClaim {id: $b_id})
            CREATE (a)-[:CORROBORATES]->(b)
            """,
            {"a_id": a_id, "b_id": b_id},
        )

    conn.execute("CREATE VECTOR INDEX claim_embedding FOR (c:SignalClaim) ON (c.embedding)")


def seed_database(db_path: str | Path | None = None, reset: bool = True) -> Path:
    """Deterministically build the persistent single-file Relate store."""
    target = get_db_path(db_path)
    if reset and target.exists():
        os.remove(target)

    conn = relate.connect(str(target))
    try:
        _create_base_entities(conn)
        _create_events_and_claims(conn)
    finally:
        conn.close()
    return target


if __name__ == "__main__":
    path = seed_database(reset=True)
    print(f"Seeded CuraThread Relate graph at: {path}")
