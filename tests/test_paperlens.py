"""Automated unit & integration tests for PaperLens (stdlib unittest, zero extra deps)."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from paperlens.analyzer import analyze_paper, run_batch_analysis
from paperlens.analytics import compute_corpus_analytics, render_analytics_markdown
from paperlens.benchmark import benchmark_manuscript, render_benchmark_markdown
from paperlens.cli import main as cli_main
from paperlens.maintenance import build_sanitized_sample_db, run_doctor
from paperlens.profiles import load_profile_overrides, route_profile
from paperlens.retrieval import TfidfMatcher, search_papers
from paperlens.schema import connect, ensure_schema, now_iso
from paperlens.sections import parse_document


def _seed_test_db(db_path: Path) -> None:
    conn = connect(db_path)
    ensure_schema(conn, with_fts=True)
    papers = [
        (
            "doi:10.1016/j.ssci.2025.00001",
            "10.1016/j.ssci.2025.00001",
            "Paired agent-based simulation of hospital wheelchair evacuation handovers",
            "A. Author; B. Researcher",
            2025,
            "Safety Science",
            "Safety Science",
            "evacuation_safety",
            "hospital_evacuation",
            18,
            1,
            "We developed an agent-based simulation using parameters derived from the literature and "
            "conducted 300 paired simulation replications with common random numbers and Sobol global "
            "sensitivity analysis. Stylized ward layout and lack of field evacuation drill validation "
            "are acknowledged limitations. Code is available at https://github.com/example/hosp-evac.",
        ),
        (
            "doi:10.1137/24m00002",
            "10.1137/24m00002",
            "A posteriori error estimates for discontinuous Galerkin discretization of stiff PDEs",
            "C. Mathematician",
            2024,
            "SIAM Journal on Numerical Analysis",
            "Numerical Analysis & Scientific Computing",
            "numerical_analysis",
            "pde_fem",
            31,
            1,
            "Theorem 3.1 establishes optimal L2 error bounds and stability for our discontinuous Galerkin "
            "finite element scheme. Numerical experiments with mesh refinement confirm the theoretical "
            "order of accuracy on benchmark instances.",
        ),
        (
            "doi:10.1038/s41586-025-00003",
            "10.1038/s41586-025-00003",
            "Reinforcement learning for verifiable reasoning in large language models",
            "D. Scientist; E. Engineer",
            2025,
            "Nature",
            "AI & Foundation Models",
            "foundation_reasoning",
            "llm_reasoning",
            240,
            1,
            "We train a large language model with GRPO reinforcement learning and evaluate across 6 benchmarks "
            "including GSM8K and SWE-bench with systematic ablation studies across multiple random seeds. "
            "Open weights and scripts are released at https://github.com/example/reasoning-rl.",
        ),
        (
            "doi:10.1007/s11948-024-00004",
            "10.1007/s11948-024-00004",
            "Risk imposition, corridor care, and bystander consent in overloaded hospitals",
            "F. Ethicist",
            2024,
            "Science and Engineering Ethics",
            "Philosophy / Risk Ethics",
            "philosophy_risk_ethics",
            "risk_ethics",
            12,
            1,
            "Drawing on contractualism and NHS England corridor care guidance, this normative analysis "
            "examines whether a patient's informed consent can justify imposing evacuation risk on "
            "non-consenting bedridden bystanders, addressing objections via structured counterexamples.",
        ),
    ]
    for p in papers:
        conn.execute(
            """INSERT INTO papers (
                   paper_id, doi, title, authors, year, journal, journal_group,
                   domain_tag, subtopic_tag, cited_by_count, is_oa, abstract,
                   fulltext_source, fulltext_path, fulltext_chars, imported_at
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'none',NULL,0,?)""",
            (*p, now_iso()),
        )
    # Also seed a legacy curated distillation row to verify non-destructive preservation
    conn.execute(
        """INSERT INTO distillations (paper_id, method_family, vv_level, distill_source, distilled_at)
           VALUES (?, 'CURATED_LEGACY_LABEL', 2, 'manual', ?)""",
        ("doi:10.1016/j.ssci.2025.00001", now_iso()),
    )
    conn.commit()
    conn.close()


class PaperLensTestSuite(unittest.TestCase):
    def test_profile_routing_across_domains(self) -> None:
        self.assertEqual(
            route_profile("evacuation_safety", "Safety Science", "Safety Science", "Hospital egress", "").profile_id,
            "safety_evacuation",
        )
        self.assertEqual(
            route_profile("numerical_analysis", "Numerical Analysis", "SIAM J. Numer. Anal.", "FEM", "").profile_id,
            "math_stat_numerical",
        )
        self.assertEqual(
            route_profile("foundation_reasoning", "AI", "Nature", "LLM reasoning", "").profile_id,
            "ai_cs_systems",
        )
        self.assertEqual(
            route_profile("philosophy_risk_ethics", "Ethics", "Bioethics", "Consent", "").profile_id,
            "philosophy_ethics",
        )
        # External JSON profile extension without touching source code
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "custom_profiles.json"
            cfg.write_text(
                json.dumps({"extend": {"safety_evacuation": {"domain_tags": ["custom_lab_tag"]}}}),
                encoding="utf-8",
            )
            custom = load_profile_overrides(cfg)
            self.assertEqual(
                route_profile("custom_lab_tag", "", "", "Unrelated title", "", profiles=custom).profile_id,
                "safety_evacuation",
            )

    def test_section_parser_strips_references_and_isolates_methods(self) -> None:
        fake_fulltext = (
            "1. Introduction\n"
            "Previous papers used fire drills and real hospital evacuations.\n\n"
            "2. Methodology\n"
            "We build an agent-based simulation calibrated from the literature with Monte Carlo replications.\n\n"
            "3. Limitations\n"
            "Our stylized ward geometry lacks real-world empirical validation.\n\n"
            "4. Data Availability\n"
            "Code is at https://github.com/test/repo-demo\n\n"
            "References\n"
            "[1] Smith et al. Controlled evacuation drill in a hospital.\n"
        )
        # Pad length so strip_references triggers the back-half check
        padded = fake_fulltext.replace("Introduction\n", "Introduction\n" + ("context text " * 250) + "\n")
        doc = parse_document("Test Paper", "Abstract text", padded, "fulltext")
        self.assertNotIn("Smith et al.", doc.body_no_refs)
        self.assertIn("agent-based simulation", doc.own_method_text.lower())
        self.assertIn("stylized ward geometry", doc.limitations_text.lower())
        self.assertEqual(doc.repo_urls, ["https://github.com/test/repo-demo"])

    def test_non_destructive_analysis_fts_and_manual_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite"
            _seed_test_db(db_path)

            conn = connect(db_path)
            try:
                summary = run_batch_analysis(conn, db_path, rebuild_fts=True)
                self.assertEqual(summary["papers_analyzed"], 4)
                self.assertTrue(summary["fts_rebuilt"])

                # Verify legacy curated `distillations` row was NEVER overwritten
                legacy = conn.execute(
                    "SELECT method_family, vv_level FROM distillations WHERE paper_id=?",
                    ("doi:10.1016/j.ssci.2025.00001",),
                ).fetchone()
                self.assertEqual(legacy["method_family"], "CURATED_LEGACY_LABEL")
                self.assertEqual(legacy["vv_level"], 2)

                # Verify each domain got domain-appropriate profile & validation tier
                rows = {
                    r["paper_id"]: dict(r)
                    for r in conn.execute("SELECT * FROM paper_analyses").fetchall()
                }
                self.assertEqual(rows["doi:10.1016/j.ssci.2025.00001"]["profile_id"], "safety_evacuation")
                self.assertEqual(rows["doi:10.1016/j.ssci.2025.00001"]["code_repo_detected"], 1)
                self.assertEqual(rows["doi:10.1137/24m00002"]["profile_id"], "math_stat_numerical")
                self.assertGreaterEqual(rows["doi:10.1137/24m00002"]["validation_tier"], 3)
                self.assertEqual(rows["doi:10.1038/s41586-025-00003"]["profile_id"], "ai_cs_systems")
                self.assertEqual(rows["doi:10.1007/s11948-024-00004"]["profile_id"], "philosophy_ethics")

                # Verify manual override precedence
                conn.execute(
                    "INSERT INTO manual_overrides VALUES (?,?,?,?,?)",
                    ("doi:10.1016/j.ssci.2025.00001", "validation_tier", "2", "Verified against IMO curve", now_iso()),
                )
                conn.commit()
                run_batch_analysis(conn, db_path, rebuild_fts=True)
                ov_row = conn.execute(
                    "SELECT validation_tier, source_layer FROM paper_analyses WHERE paper_id=?",
                    ("doi:10.1016/j.ssci.2025.00001",),
                ).fetchone()
                self.assertEqual(ov_row["validation_tier"], 2)
                self.assertEqual(ov_row["source_layer"], "manual_override")

                # Verify FTS5 BM25 search
                hits = search_papers(conn, "wheelchair evacuation handover", limit=5)
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0].paper_id, "doi:10.1016/j.ssci.2025.00001")

                # Verify analytics & markdown rendering
                report = compute_corpus_analytics(conn)
                self.assertEqual(report["overall"]["n_total"], 4)
                md = render_analytics_markdown(report)
                self.assertIn("PaperLens Multi-Domain Corpus Analytics Report", md)

                # Verify doctor
                diag = run_doctor(conn, db_path)
                self.assertEqual(diag["status"], "healthy")
                self.assertEqual(diag["v2_paper_analyses_papers"], 4)
            finally:
                conn.close()

    def test_manuscript_benchmark_and_sanitized_sample_builder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_path = tmp_dir / "source.sqlite"
            _seed_test_db(db_path)

            conn = connect(db_path)
            run_batch_analysis(conn, db_path, rebuild_fts=True)

            ms_path = tmp_dir / "draft.md"
            ms_path.write_text(
                "# Family Assistance and Two-Stage Handovers in Hospital Evacuation\n\n"
                "## Abstract\n"
                "We evaluate paired agent-based simulations of hospital wheelchair evacuation handovers "
                "using common random numbers and Sobol sensitivity analysis.\n\n"
                "## Limitations\n"
                "Stylized layout without real-world drill validation. Data available upon reasonable request.\n",
                encoding="utf-8",
            )
            res = benchmark_manuscript(conn, ms_path, target_journal="Safety Science", top_k=5)
            self.assertEqual(res["manuscript"]["profile_id"], "safety_evacuation")
            self.assertTrue(res["manuscript"]["desk_checks"]["has_upon_reasonable_request"])
            self.assertEqual(len(res["target_venue_comparators"]), 1)
            md = render_benchmark_markdown(res)
            self.assertIn("PaperLens Manuscript Benchmark Report", md)
            conn.close()

            # Build sanitized sample DB and verify CLI doctor passes on it
            sample_path = tmp_dir / "sample.sqlite"
            info = build_sanitized_sample_db(db_path, sample_path, per_profile=5)
            self.assertEqual(info["papers_included"], 4)
            rc = cli_main(["doctor", "--db", str(sample_path)])
            self.assertEqual(rc, 0)


    def test_scientific_stats_exports_dashboard_and_gold_eval(self) -> None:
        from paperlens.dashboard import write_dashboard
        from paperlens.evaluate import evaluate_against_gold, render_evaluation_markdown
        from paperlens.exports import fetch_records_for_export, save_citation_export
        from paperlens.stats import (
            classification_metrics,
            cohens_kappa,
            fisher_exact_2x2,
            g_index,
            h_index,
            pielou_evenness,
            shannon_diversity,
            shannon_entropy,
            two_proportion_z_test,
            weighted_ordinal_kappa,
            wilson_ci,
        )

        # Stats unit checks
        pct, lo, hi = wilson_ci(15, 20)
        self.assertEqual(pct, 75.0)
        self.assertLess(lo, 75.0)
        self.assertGreater(hi, 75.0)
        self.assertEqual(h_index([10, 8, 5, 4, 3]), 4)
        self.assertEqual(g_index([10, 8, 5, 4, 3]), 5)
        self.assertGreater(pielou_evenness([10, 10, 10]), 0.99)
        self.assertEqual(shannon_diversity([10, 10, 10]), pielou_evenness([10, 10, 10]))
        self.assertAlmostEqual(shannon_entropy([10, 10, 10]), 1.099, places=3)
        ztest = two_proportion_z_test(40, 100, 10, 100)
        self.assertLess(ztest["p_value"], 0.001)
        self.assertFalse(ztest["small_sample_warning"])
        self.assertEqual(ztest["recommended_test"], "two_proportion_z")
        zsmall = two_proportion_z_test(2, 10, 1, 10)
        self.assertTrue(zsmall["small_sample_warning"])
        self.assertEqual(zsmall["recommended_test"], "fisher_exact")
        self.assertAlmostEqual(zsmall["fisher_p_value"], 1.0, places=3)
        # Classic Lady Tasting Tea table [[4, 0], [0, 4]]: exact two-sided p = 2 / C(8,4) = 2/70 = 0.028571
        tea = fisher_exact_2x2(4, 0, 0, 4)
        self.assertAlmostEqual(tea["p_value"], 2.0 / 70.0, places=5)
        self.assertEqual(cohens_kappa(["a", "b", "a"], ["a", "b", "a"]), 1.0)
        self.assertGreater(weighted_ordinal_kappa([0, 1, 2, 3, 4], [0, 1, 2, 3, 3]), 0.85)
        self.assertGreater(weighted_ordinal_kappa([0, 1, 2, 3, 4], [0, 1, 2, 3, 3], weights="quadratic"), 0.90)
        cm = classification_metrics(["a", "b", "a"], ["a", "b", "b"])
        self.assertEqual(cm["n"], 3)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_path = tmp_dir / "sci.sqlite"
            _seed_test_db(db_path)
            conn = connect(db_path)
            try:
                run_batch_analysis(conn, db_path, rebuild_fts=True)

                # Citation exports (BibTeX, RIS, PRISMA Matrix)
                recs = fetch_records_for_export(conn, limit=10)
                self.assertEqual(len(recs), 4)
                bib_p = save_citation_export(recs, tmp_dir / "refs.bib", "bib")
                ris_p = save_citation_export(recs, tmp_dir / "refs.ris", "ris")
                mat_p = save_citation_export(recs, tmp_dir / "matrix.md", "matrix")
                self.assertIn("@article{", bib_p.read_text(encoding="utf-8"))
                self.assertIn("TY  - JOUR", ris_p.read_text(encoding="utf-8"))
                self.assertIn("Evidence Synthesis Matrix", mat_p.read_text(encoding="utf-8"))

                # Test local BibTeX & RIS ingestion + deduplication
                from paperlens.ingest import ingest_file, parse_ris_text
                ingest_db = tmp_dir / "ingested.sqlite"
                iconn = connect(ingest_db)
                try:
                    res1 = ingest_file(iconn, bib_p, domain_tag="evacuation_safety")
                    self.assertEqual(res1["inserted"], 4)
                    res2 = ingest_file(iconn, bib_p, domain_tag="evacuation_safety")
                    self.assertEqual(res2["inserted"], 0)
                    self.assertEqual(res2["skipped_duplicates"], 4)
                    # Verify RIS parser round-trip from exported RIS file
                    ris_rows = parse_ris_text(ris_p.read_text(encoding="utf-8"))
                    self.assertEqual(len(ris_rows), 4)
                    ris_db = tmp_dir / "ris_ingested.sqlite"
                    rconn = connect(ris_db)
                    try:
                        res_ris = ingest_file(rconn, ris_p, domain_tag="evacuation_safety")
                        self.assertEqual(res_ris["inserted"], 4)
                    finally:
                        rconn.close()
                finally:
                    iconn.close()

                # Verify paper_dimensions population, manual preservation & radar chart rendering
                dim_count = conn.execute("SELECT COUNT(*) FROM paper_dimensions WHERE framework_id='paperlens_6d'").fetchone()[0]
                self.assertEqual(dim_count, 24)  # 4 papers * 6 dimensions
                rc_dim = cli_main([
                    "score-dimension", "--db", str(db_path),
                    "--paper-id", "doi:10.1016/j.ssci.2025.00001",
                    "--framework", "paperlens_6d",
                    "--dim-key", "empirical_validation",
                    "--dim-label", "Empirical Validation",
                    "--score", "4.8",
                    "--rationale", "Expert verified",
                ])
                self.assertEqual(rc_dim, 0)
                run_batch_analysis(conn, db_path, rebuild_fts=False)
                kept = conn.execute(
                    "SELECT score, source_layer FROM paper_dimensions WHERE paper_id=? AND framework_id='paperlens_6d' AND dim_key='empirical_validation'",
                    ("doi:10.1016/j.ssci.2025.00001",),
                ).fetchone()
                self.assertEqual(kept["score"], 4.8)
                self.assertEqual(kept["source_layer"], "manual")

                # Verify --explain rule provenance (API + CLI)
                from paperlens.analyzer import explain_paper, render_explain_markdown
                trace = explain_paper(conn, db_path, "doi:10.1016/j.ssci.2025.00001")
                self.assertEqual(trace["routing"]["profile_id"], "safety_evacuation")
                self.assertTrue(len(trace["rules_matched"]["methods"]) >= 1)
                self.assertIn("final_confidence", trace["confidence_breakdown"])
                self.assertIn("Rule Provenance Trace", render_explain_markdown(trace))
                self.assertEqual(cli_main(["explain", "--db", str(db_path), "10.1016/j.ssci.2025.00001"]), 0)

                # Standalone offline HTML dashboard (EN + ZH) including Radar Chart
                dash_p = write_dashboard(conn, tmp_dir / "obs.html", title="Test Observatory", lang="en")
                dash_txt = dash_p.read_text(encoding="utf-8")
                self.assertIn("Test Observatory", dash_txt)
                self.assertIn("Multi-Dimension Rigor Profile", dash_txt)
                self.assertIn("Copy Filtered BibTeX", dash_txt)
                self.assertIn("Download Filtered CSV", dash_txt)
                self.assertNotIn("https://cdn.", dash_txt)

                dash_zh = write_dashboard(conn, tmp_dir / "obs_zh.html", lang="zh")
                dash_zh_txt = dash_zh.read_text(encoding="utf-8")
                self.assertIn("PaperLens 科研文献可视化分析看板", dash_zh_txt)
                self.assertIn("多维科研质量与稳健性雷达图", dash_zh_txt)
                self.assertIn("导出当前筛选 CSV", dash_zh_txt)
                self.assertIn("各学科验证等级（L0–L4）结构占比", dash_zh_txt)
                self.assertNotIn("https://cdn.", dash_zh_txt)

                # Gold-standard evaluation harness
                gold_p = tmp_dir / "gold.jsonl"
                gold_p.write_text(
                    "\n".join(
                        json.dumps(x)
                        for x in [
                            {"paper_id": "doi:10.1016/j.ssci.2025.00001", "profile_id": "safety_evacuation", "validation_tier": 1, "code_repo_detected": 1},
                            {"paper_id": "doi:10.1137/24m00002", "profile_id": "math_stat_numerical", "validation_tier": 3, "code_repo_detected": 0},
                            {"paper_id": "doi:10.1038/s41586-025-00003", "profile_id": "ai_cs_systems", "validation_tier": 3, "code_repo_detected": 1},
                            {"paper_id": "doi:10.1007/s11948-024-00004", "profile_id": "philosophy_ethics", "validation_tier": 3, "code_repo_detected": 0},
                        ]
                    ),
                    encoding="utf-8",
                )
                ev = evaluate_against_gold(conn, db_path, gold_p)
                self.assertEqual(ev["profile_routing"]["accuracy"], 1.0)
                self.assertEqual(ev["code_repo_detection"]["f1"], 1.0)
                self.assertIn("Summary Metrics", render_evaluation_markdown(ev))
            finally:
                conn.close()

    def test_v05_trigram_cjk_search_and_short_fallback(self):
        """Verify zero-dependency SQLite FTS5 trigram tokenizer for CJK + 1-2 char LIKE fallback."""
        import sqlite3
        from paperlens.schema import get_fts_tokenizer

        if sqlite3.sqlite_version_info < (3, 34, 0):
            self.skipTest("SQLite < 3.34.0 does not ship trigram tokenizer")

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "cjk.sqlite"
            conn = connect(db_path)
            try:
                ensure_schema(conn, with_fts=True, fts_tokenizer="trigram")
                self.assertEqual(get_fts_tokenizer(conn), "trigram")
                conn.execute(
                    """INSERT INTO papers (paper_id, title, authors, year, journal, journal_group, domain_tag, abstract, fulltext_source)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                    (
                        "cn:001",
                        "大型综合医院火灾疏散多智能体仿真与轮椅护送调度研究",
                        "张三; 李四",
                        2025,
                        "中国安全科学学报",
                        "中文安全期刊",
                        "evacuation_safety",
                        "本文针对高层住院楼提出基于元胞自动机和混合整数规划的协同疏散模型，并在真实演练中验证。",
                        "none",
                    ),
                )
                conn.commit()
                run_batch_analysis(conn, db_path, rebuild_fts=True, fts_tokenizer="trigram")

                # 3+ char CJK substring search via FTS5 trigram
                hits_long = search_papers(conn, "医院火灾疏散", limit=5)
                self.assertEqual(len(hits_long), 1)
                self.assertEqual(hits_long[0].paper_id, "cn:001")

                # 1-2 char CJK short query automatic LIKE fallback
                hits_short = search_papers(conn, "轮椅", limit=5)
                self.assertEqual(len(hits_short), 1)
                self.assertEqual(hits_short[0].paper_id, "cn:001")

                # CLI rebuild-fts switching back to porter and then trigram
                self.assertEqual(cli_main(["rebuild-fts", "--db", str(db_path), "--fts-tokenizer", "porter"]), 0)
                self.assertEqual(get_fts_tokenizer(conn), "porter unicode61")
                self.assertEqual(cli_main(["rebuild-fts", "--db", str(db_path), "--fts-tokenizer", "trigram"]), 0)
                self.assertEqual(get_fts_tokenizer(conn), "trigram")
            finally:
                conn.close()

    def test_v05_team_dimensions_csv_roundtrip(self):
        """Verify UTF-8 BOM CSV export/import workflow for team multi-dimension scoring (manual > auto)."""
        import csv

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_path = tmp_dir / "team.sqlite"
            _seed_test_db(db_path)
            conn = connect(db_path)
            try:
                run_batch_analysis(conn, db_path, rebuild_fts=False)
                out_csv = tmp_dir / "review_sheet.csv"
                self.assertEqual(
                    cli_main([
                        "export-dimensions-template",
                        "--db", str(db_path),
                        "--framework", "paperlens_6d",
                        "-o", str(out_csv),
                    ]),
                    0,
                )
                self.assertTrue(out_csv.is_file())
                # Verify UTF-8 BOM so Excel opens cleanly
                raw_bytes = out_csv.read_bytes()
                self.assertTrue(raw_bytes.startswith(b"\xef\xbb\xbf"))

                # Edit one row as a human reviewer and import back
                with out_csv.open("r", encoding="utf-8-sig", newline="") as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(len(rows), 24)  # 4 papers * 6 dims
                for r in rows:
                    if r["paper_id"] == "doi:10.1016/j.ssci.2025.00001" and r["dim_key"] == "empirical_validation":
                        r["score"] = "4.75"
                        r["rationale"] = "Verified against fulltext"
                        r["reviewer"] = "Alice"
                edited_csv = tmp_dir / "reviewed.csv"
                with edited_csv.open("w", encoding="utf-8-sig", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                    w.writeheader()
                    w.writerows(rows)

                self.assertEqual(
                    cli_main([
                        "import-dimensions",
                        "--db", str(db_path),
                        "--file", str(edited_csv),
                        "--framework", "paperlens_6d",
                    ]),
                    0,
                )

                # Re-run automated analysis and verify manual CSV score is preserved
                run_batch_analysis(conn, db_path, rebuild_fts=False)
                row = conn.execute(
                    """SELECT score, rationale, source_layer FROM paper_dimensions
                       WHERE paper_id = ? AND framework_id = 'paperlens_6d' AND dim_key = 'empirical_validation'""",
                    ("doi:10.1016/j.ssci.2025.00001",),
                ).fetchone()
                self.assertEqual(row["score"], 4.75)
                self.assertEqual(row["source_layer"], "manual")
                self.assertIn("[Alice]", row["rationale"])
            finally:
                conn.close()

    def test_v05_pdf_dir_ingest_mocked_and_missing_pypdf(self):
        """Verify local PDF folder ingestion with mocked pypdf + graceful error when pypdf is absent."""
        import sys
        import types
        from unittest import mock
        from paperlens.ingest import ingest_pdf_dir

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pdf_dir = tmp_dir / "pdfs"
            pdf_dir.mkdir()
            (pdf_dir / "sample_evac_2025.pdf").write_bytes(b"%PDF-1.4 mock")
            db_path = tmp_dir / "pdf_test.sqlite"

            # 1. Missing pypdf raises helpful RuntimeError
            conn = connect(db_path)
            try:
                with mock.patch.dict(sys.modules, {"pypdf": None}):
                    with self.assertRaises(RuntimeError) as ctx:
                        ingest_pdf_dir(conn, db_path, pdf_dir)
                self.assertIn("paperlens[pdf]", str(ctx.exception))

                # 2. Mocked pypdf extracts fulltext, DOI, caches text & deduplicates on re-run
                class _FakePage:
                    def extract_text(self):
                        return (
                            "Hospital Evacuation Simulation Under Staff Constraints\n"
                            "DOI: 10.1016/j.ssci.2025.99999\n\n"
                            "Abstract\n"
                            "We present an agent-based evacuation simulation calibrated with hospital drill data "
                            "and Monte Carlo sensitivity analysis.\n\n"
                            "1. Introduction\nBackground text here.\n\n"
                            "2. Methods\nAgent-based cellular automata with sensitivity analysis.\n"
                        )

                class _FakePdfReader:
                    def __init__(self, path):
                        self.pages = [_FakePage()]
                        self.metadata = {"/Title": "Hospital Evacuation Simulation Under Staff Constraints", "/Author": "Jane Doe"}

                fake_pypdf = types.ModuleType("pypdf")
                fake_pypdf.PdfReader = _FakePdfReader  # type: ignore[attr-defined]
                with mock.patch.dict(sys.modules, {"pypdf": fake_pypdf}):
                    res1 = ingest_pdf_dir(conn, db_path, pdf_dir, domain_tag="evacuation_safety")
                    self.assertEqual(res1["total_pdfs"], 1)
                    self.assertEqual(res1["inserted"], 1)
                    self.assertEqual(res1["errors"], [])

                    res2 = ingest_pdf_dir(conn, db_path, pdf_dir, domain_tag="evacuation_safety")
                    self.assertEqual(res2["inserted"], 0)
                    self.assertEqual(res2["skipped_duplicates"], 1)

                row = conn.execute("SELECT paper_id, doi, fulltext_source, fulltext_path, fulltext_chars FROM papers").fetchone()
                self.assertEqual(row["paper_id"], "doi:10.1016/j.ssci.2025.99999")
                self.assertEqual(row["fulltext_source"], "local_pdf")
                self.assertGreater(row["fulltext_chars"], 100)
                self.assertTrue((tmp_dir / row["fulltext_path"]).is_file())
            finally:
                conn.close()

    def test_v05_community_profile_templates_valid(self):
        """Ensure all 8 community JSON templates in examples/profiles/ load, compile, and route cleanly."""
        from paperlens.profiles import load_profile_overrides, route_profile

        repo_root = Path(__file__).resolve().parents[1]
        profiles_dir = repo_root / "examples" / "profiles"
        expected = {
            "biomedicine_clinical.json": (
                "biomedicine_clinical",
                "Double-blind placebo-controlled Phase III clinical trial of novel biomarker therapy",
                "Randomized controlled trial in patients reporting hazard ratio and intention-to-treat analysis on ClinicalTrials.gov.",
            ),
            "economics_causal.json": (
                "economics_causal",
                "Staggered Difference-in-Differences Evidence on Minimum Wage Policy",
                "We exploit a natural experiment using instrumental variable and regression discontinuity designs with parallel trends and placebo test.",
            ),
            "materials_chemistry.json": (
                "materials_chemistry",
                "Operando X-ray Diffraction and DFT Study of Perovskite Electrocatalyst",
                "Density functional theory and in-situ TEM characterization demonstrate high cycling stability and low overpotential.",
            ),
            "psychology_education.json": (
                "psychology_education",
                "Pre-Registered Randomized Intervention on Working Memory and Learning Outcomes",
                "Using structural equation modeling and fMRI with Cronbach's alpha reliability and Cohen's d effect size, we test cognitive load theory.",
            ),
            "management_business.json": (
                "management_business",
                "Digital Transformation, ESG and Firm Performance in Platform Ecosystems",
                "Using panel regression, PLS-SEM, and fsQCA grounded in dynamic capabilities and resource-based view, we analyze supply chain and consumer behavior.",
            ),
            "engineering_energy_robotics.json": (
                "engineering_energy_robotics",
                "Hardware-in-the-Loop Model Predictive Control for Autonomous UAV and Microgrid Integration",
                "Validated via finite element analysis, computational fluid dynamics, SLAM lidar testbed, and physical prototype deployment.",
            ),
            "environmental_climate.json": (
                "environmental_climate",
                "Life Cycle Assessment and Sentinel-2 Remote Sensing of Carbon Neutrality Pathways",
                "Combining CMIP6 climate projections, Landsat GIS monitoring, PM2.5 and microplastics sampling, we evaluate greenhouse gas and ecosystem services.",
            ),
            "law_public_policy.json": (
                "law_public_policy",
                "Conjoint Survey Experiment on EU AI Act Governance and Regulatory Compliance",
                "We analyze judicial court rulings, legislative policy diffusion, GDPR regulation, and public administration reform.",
            ),
        }
        for fname, (pid, title, abstract) in expected.items():
            cfg_path = profiles_dir / fname
            self.assertTrue(cfg_path.is_file(), f"Missing profile template: {cfg_path}")
            loaded = load_profile_overrides(cfg_path)
            self.assertIn(pid, loaded)
            # Ensure all built-in 5 profiles remain intact
            for builtin_id in ("safety_evacuation", "ai_cs_systems", "math_stat_numerical", "philosophy_ethics", "interdisciplinary_science"):
                self.assertIn(builtin_id, loaded)
            prof = loaded[pid]
            # Compile every regex rule
            for r in prof.method_rules + prof.outcome_rules + prof.theory_rules + prof.design_rules + prof.rigor_rules + prof.limitation_rules:
                r.compiled()
            routed = route_profile(None, None, None, title, abstract, profiles=loaded)
            self.assertEqual(routed.profile_id, pid)

    def test_v051_fulltext_fts5_indexing_and_reference_stripping(self):
        """P0-1: Terms unique to the PDF full-text body are indexed in FTS5 while References are stripped."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_path = tmp_dir / "ft_fts.sqlite"
            ft_rel = "raw_fulltext/pdf_ingest/demo_body.txt"
            ft_file = tmp_dir / ft_rel
            ft_file.parent.mkdir(parents=True, exist_ok=True)
            body_filler = ("Experimental evaluation across multi-resolution grids confirms steady convergence. " * 45)
            ft_file.write_text(
                "1. Introduction\nThis paper introduces a novel framework.\n\n"
                "2. Methods\nWe evaluate the HyperbolicVoxelMesh algorithm on 12 benchmark datasets "
                "using stratified cross-validation. " + body_filler + "\n\n"
                "References\n[1] Smith et al. (2020) ObsoleteReferenceOnlyToken in Journal of Citations.\n",
                encoding="utf-8",
            )
            conn = connect(db_path)
            try:
                ensure_schema(conn, with_fts=True)
                conn.execute(
                    """INSERT INTO papers (
                           paper_id, doi, title, authors, year, journal, journal_group,
                           domain_tag, abstract, fulltext_source, fulltext_path, fulltext_chars, imported_at
                       ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        "doi:10.5555/ft.2026.001",
                        "10.5555/ft.2026.001",
                        "Benchmarking Scalable Spatial Encoders",
                        "A. Researcher",
                        2026,
                        "Journal of Computing",
                        "CS",
                        "ai_cs_systems",
                        "Short abstract without algorithm code name.",
                        "local_pdf",
                        ft_rel,
                        ft_file.stat().st_size,
                        now_iso(),
                    ),
                )
                conn.commit()

                summary = run_batch_analysis(conn, db_path, rebuild_fts=True, include_fulltext_in_fts=True)
                self.assertEqual(summary["fts_fulltext_indexed"], 1)

                # Term unique to Methods section in fulltext_body MUST match with highlighted snippet
                hits = search_papers(conn, "HyperbolicVoxelMesh", limit=5)
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0].paper_id, "doi:10.5555/ft.2026.001")
                self.assertIn("[HyperbolicVoxelMesh]", hits[0].snippet or "")

                # Term occurring ONLY inside References MUST NOT pollute search results
                ref_hits = search_papers(conn, "ObsoleteReferenceOnlyToken", limit=5)
                self.assertEqual(len(ref_hits), 0)

                # Opt-out flag (--no-fulltext-index) excludes body text
                summary_no_ft = run_batch_analysis(conn, db_path, rebuild_fts=True, include_fulltext_in_fts=False)
                self.assertEqual(summary_no_ft["fts_fulltext_indexed"], 0)
                self.assertEqual(len(search_papers(conn, "HyperbolicVoxelMesh", limit=5)), 0)
            finally:
                conn.close()

    def test_v051_zotero_ris_and_pdf_smart_merge(self):
        """P0-2: Importing RIS then local PDFs merges fulltext_path & missing fields on DOI or title match."""
        import sys
        import types
        from unittest import mock
        from paperlens.ingest import ingest_file, ingest_pdf_dir

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_path = tmp_dir / "merge.sqlite"
            ris_path = tmp_dir / "zotero.ris"
            ris_path.write_text(
                "TY  - JOUR\n"
                "TI  - Causal Forest Estimation of Heterogeneous Policy Effects\n"
                "AU  - Doe, Jane\n"
                "PY  - 2025\n"
                "JO  - Econometrica\n"
                "DO  - 10.1234/econ.2025.001\n"
                "AB  - Original Zotero abstract describing causal forests.\n"
                "ER  -\n\n"
                "TY  - JOUR\n"
                "TI  - Graph Neural Solvers for Multi-Scale Fluid Dynamics Benchmarks\n"
                "AU  - Roe, Richard\n"
                "PY  - 2024\n"
                "JO  - Journal of Computational Physics\n"
                "ER  -\n",
                encoding="utf-8",
            )
            pdf_dir = tmp_dir / "pdfs"
            pdf_dir.mkdir()
            (pdf_dir / "paper_with_doi.pdf").write_bytes(b"%PDF-1.4")
            (pdf_dir / "paper_title_only.pdf").write_bytes(b"%PDF-1.4")

            class _FakePage:
                def __init__(self, text: str):
                    self._t = text

                def extract_text(self) -> str:
                    return self._t

            class _FakePdfReader:
                def __init__(self, path: str):
                    if "paper_with_doi" in path:
                        self.pages = [_FakePage("DOI: 10.1234/econ.2025.001\n\nMethods\nUniqueZoteroMergeBodyToken in econometrics.\n")]
                        self.metadata = {"/Title": "Causal Forest Estimation of Heterogeneous Policy Effects"}
                    else:
                        self.pages = [_FakePage("Graph Neural Solvers for Multi-Scale Fluid Dynamics Benchmarks\n\nAbstract\nDetailed fluid dynamics benchmark abstract extracted from PDF fulltext.\n\nMethods\nNavier-Stokes solver with TitleMatchBodyToken.\n")]
                        self.metadata = {"/Title": "Graph Neural Solvers for Multi-Scale Fluid Dynamics Benchmarks"}

            fake_pypdf = types.ModuleType("pypdf")
            fake_pypdf.PdfReader = _FakePdfReader  # type: ignore[attr-defined]

            conn = connect(db_path)
            try:
                res_ris = ingest_file(conn, ris_path)
                self.assertEqual(res_ris["inserted"], 2)

                with mock.patch.dict(sys.modules, {"pypdf": fake_pypdf}):
                    res_pdf = ingest_pdf_dir(conn, db_path, pdf_dir)

                # Both PDFs should merge into existing Zotero records instead of duplicating or skipping
                self.assertEqual(res_pdf["inserted"], 0)
                self.assertEqual(res_pdf["merged_existing"], 2)
                self.assertEqual(res_pdf["skipped_duplicates"], 0)

                total = conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
                self.assertEqual(total, 2)
                rows = conn.execute("SELECT title, journal, fulltext_source, fulltext_chars, abstract FROM papers ORDER BY year DESC").fetchall()
                for r in rows:
                    self.assertEqual(r["fulltext_source"], "local_pdf")
                    self.assertGreater(r["fulltext_chars"], 40)
                # Zotero journal name must be preserved and missing abstract backfilled on paper 2
                self.assertEqual(rows[0]["journal"], "Econometrica")
                self.assertEqual(rows[1]["journal"], "Journal of Computational Physics")
                self.assertIn("Detailed fluid dynamics benchmark", rows[1]["abstract"] or "")

                # Full-text body from merged PDFs is immediately searchable after analysis
                run_batch_analysis(conn, db_path, rebuild_fts=True)
                self.assertEqual(len(search_papers(conn, "UniqueZoteroMergeBodyToken")), 1)
                self.assertEqual(len(search_papers(conn, "TitleMatchBodyToken")), 1)
            finally:
                conn.close()

    def test_v051_pdf_boilerplate_metadata_cleaning(self):
        """P0-3: Publisher banners, URLs, arXiv stamps & bad PDF metadata are filtered out."""
        from paperlens.ingest import _clean_pdf_metadata

        noisy_page1 = (
            "Contents lists available at ScienceDirect\n"
            "Safety Science\n"
            "journal homepage: www.elsevier.com/locate/safety\n"
            "Downloaded from https://www.sciencedirect.com/science/article/pii/S092575352500001X\n"
            "arXiv:2501.01234v2 [cs.AI] 12 Jan 2025\n"
            "RESEARCH ARTICLE\n"
            "Attention-Guided Multi-Agent Planning for Large-Scale\n"
            "Urban Transit Resilience Under Disruptions\n"
            "Alice Smith*, Bob Chen, Carol Patel\n"
            "Department of Civil Engineering, Example University\n"
            "Abstract\n"
            "We propose an attention-guided multi-agent planning algorithm evaluated on real urban transit networks.\n"
        )
        title, authors, abstract, doi = _clean_pdf_metadata(
            noisy_page1,
            "DOI: 10.1016/j.ssci.2025.106001",
            noisy_page1,
            meta_title="S0925-7535(25)00001-X",
            meta_author="Administrator",
            fallback_stem="raw_download",
        )
        self.assertEqual(
            title,
            "Attention-Guided Multi-Agent Planning for Large-Scale Urban Transit Resilience Under Disruptions",
        )
        self.assertIn("Alice Smith", authors)
        self.assertIn("attention-guided multi-agent planning", abstract.lower())
        self.assertEqual(doi, "10.1016/j.ssci.2025.106001")

    def test_v051_local_web_studio_api(self):
        """P0-5: Zero-dependency `paperlens serve` HTTP API supports upload, analyze, search, explain & dashboard."""
        import base64
        import threading
        import urllib.request
        from paperlens.web import create_server

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "studio.sqlite"
            srv = create_server(db_path, host="127.0.0.1", port=0, lang="zh")
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            base_url = f"http://127.0.0.1:{port}"
            try:
                # 1. Studio HTML page loads cleanly
                with urllib.request.urlopen(f"{base_url}/", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    html_txt = resp.read().decode("utf-8")
                    self.assertIn("PaperLens Local Studio", html_txt)

                # 2. Upload a RIS file via JSON base64 API
                ris_bytes = (
                    "TY  - JOUR\n"
                    "TI  - Zero-Dependency Studio Integration Test Study\n"
                    "AU  - Lin, Wei\n"
                    "PY  - 2026\n"
                    "JO  - Nature Methods\n"
                    "DO  - 10.1038/nmeth.2026.0001\n"
                    "AB  - Randomized empirical validation with open source code at https://github.com/example/studio-test.\n"
                    "ER  -\n"
                ).encode("utf-8")
                req_up = urllib.request.Request(
                    f"{base_url}/api/upload",
                    data=json.dumps({
                        "files": [{"name": "zotero.ris", "content_base64": base64.b64encode(ris_bytes).decode("ascii")}],
                        "fts_tokenizer": "porter",
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req_up, timeout=5) as resp:
                    up_data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(up_data["inserted"], 1)

                # 3. Trigger analysis & FTS5 rebuild
                req_an = urllib.request.Request(
                    f"{base_url}/api/analyze",
                    data=json.dumps({"fts_tokenizer": "porter", "include_fulltext": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req_an, timeout=5) as resp:
                    an_data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(an_data["papers_analyzed"], 1)

                # 4. Search via API
                with urllib.request.urlopen(f"{base_url}/api/search?q=Zero-Dependency", timeout=5) as resp:
                    s_data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(len(s_data["hits"]), 1)
                    pid = s_data["hits"][0]["paper_id"]

                # 5. Explain via API
                with urllib.request.urlopen(f"{base_url}/api/explain?paper_id={pid}", timeout=5) as resp:
                    ex_data = json.loads(resp.read().decode("utf-8"))
                    self.assertIn("routing", ex_data)

                # 6. Dashboard endpoint renders standalone offline HTML
                with urllib.request.urlopen(f"{base_url}/dashboard?lang=zh", timeout=5) as resp:
                    dash_html = resp.read().decode("utf-8")
                    self.assertIn("PaperLens 科研文献可视化分析看板", dash_html)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_v052_same_title_different_doi_or_authors_never_false_merge(self):
        """v0.5.2 Fix 1: Identical titles with conflicting DOIs, years, or authors must stay separate."""
        from paperlens.ingest import _upsert_paper

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "conflict.sqlite"
            conn = connect(db_path)
            try:
                ensure_schema(conn, with_fts=True)
                shared_title = "A Systematic Study of Resilience in Complex Urban Infrastructure Networks"

                s1 = _upsert_paper(conn, {
                    "doi": "10.1000/paper.one.2020",
                    "title": shared_title,
                    "authors": "Alice Smith; Bob Jones",
                    "year": 2020,
                    "journal": "Journal A",
                    "abstract": "",
                })
                # Same title, DIFFERENT DOI, DIFFERENT author, DIFFERENT year -> MUST NOT merge!
                s2 = _upsert_paper(conn, {
                    "doi": "10.2000/paper.two.2025",
                    "title": shared_title,
                    "authors": "Carlos Ruiz; Diana Chen",
                    "year": 2025,
                    "journal": "Journal B",
                    "abstract": "Second paper abstract that must never contaminate first paper.",
                })
                # Same title without DOI, different author & year -> MUST NOT merge either!
                s3 = _upsert_paper(conn, {
                    "title": shared_title,
                    "authors": "Eva Müller",
                    "year": 2014,
                    "journal": "Journal C",
                    "abstract": "Third distinct paper from 2014.",
                })
                conn.commit()
                self.assertEqual(s1, "inserted")
                self.assertEqual(s2, "inserted")
                self.assertEqual(s3, "inserted")
                rows = conn.execute("SELECT doi, year, abstract FROM papers ORDER BY year ASC").fetchall()
                self.assertEqual(len(rows), 3)
                # Verify first paper (2020) was NOT contaminated with second paper's abstract
                row_2020 = [r for r in rows if r["year"] == 2020][0]
                self.assertEqual(row_2020["doi"], "10.1000/paper.one.2020")
                self.assertIsNone(row_2020["abstract"])
            finally:
                conn.close()

    def test_v052_unclipped_fulltext_beyond_80k_chars(self):
        """v0.5.2 Fix 2: Full-text FTS5 indexes beyond 80,000 chars by default (both EN and CJK)."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_path = tmp_dir / "long_ft.sqlite"
            ft_rel = "raw_fulltext/pdf_ingest/long_paper.txt"
            ft_file = tmp_dir / ft_rel
            ft_file.parent.mkdir(parents=True, exist_ok=True)
            # Place unique EN & CJK tokens past character 110,000 (well beyond old 80k cap)
            prefix_body = ("Detailed empirical evaluation across multi-scale urban networks. " * 1900)
            self.assertGreater(len(prefix_body), 110_000)
            ft_file.write_text(
                "1. Introduction\n" + prefix_body + "\n\n"
                "5. Discussion\nTailSectionTokenBeyond110K and 尾部超长正文中文术语验证 appear here.\n\n"
                "References\n[1] Doe (2020) RefTailShouldBeStripped999.\n",
                encoding="utf-8",
            )
            conn = connect(db_path)
            try:
                ensure_schema(conn, with_fts=True, fts_tokenizer="trigram")
                conn.execute(
                    """INSERT INTO papers (
                           paper_id, doi, title, authors, year, journal, journal_group,
                           domain_tag, abstract, fulltext_source, fulltext_path, fulltext_chars, imported_at
                       ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        "doi:10.5555/long.2026",
                        "10.5555/long.2026",
                        "Long Monograph on Urban Systems",
                        "A. Author",
                        2026,
                        "Complex Systems",
                        "Systems",
                        "interdisciplinary_science",
                        "Short abstract.",
                        "local_pdf",
                        ft_rel,
                        ft_file.stat().st_size,
                        now_iso(),
                    ),
                )
                conn.commit()
                run_batch_analysis(conn, db_path, rebuild_fts=True, fts_tokenizer="trigram")
                self.assertEqual(len(search_papers(conn, "TailSectionTokenBeyond110K")), 1)
                self.assertEqual(len(search_papers(conn, "尾部超长正文中文术语验证")), 1)
                # References tail still stripped
                self.assertEqual(len(search_papers(conn, "RefTailShouldBeStripped999")), 0)
            finally:
                conn.close()

    def test_v052_legacy_9col_fts_auto_repopulates_on_studio_start(self):
        """v0.5.2 Fix 3: Starting `paperlens serve` on a legacy 9-col FTS5 DB upgrades AND repopulates FTS5."""
        import threading
        import urllib.request
        from paperlens.web import create_server

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "legacy.sqlite"
            conn = connect(db_path)
            try:
                ensure_schema(conn, with_fts=False)
                # Create legacy v0.5.0 9-column papers_fts table (without fulltext_body)
                conn.execute(
                    """CREATE VIRTUAL TABLE papers_fts USING fts5(
                           paper_id UNINDEXED, title, abstract, journal, journal_group,
                           domain_tag, subtopic_tag, method_tags, core_contribution,
                           tokenize='porter unicode61'
                       )"""
                )
                conn.execute(
                    """INSERT INTO papers (
                           paper_id, doi, title, authors, year, journal, journal_group,
                           domain_tag, abstract, fulltext_source, imported_at
                       ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        "doi:10.5555/legacy.001",
                        "10.5555/legacy.001",
                        "Hospital Evacuation Simulation Under Legacy Schema",
                        "L. Legacy",
                        2024,
                        "Safety Science",
                        "Safety Science",
                        "evacuation_safety",
                        "Emergency evacuation modeling in multi-floor wards.",
                        "none",
                        now_iso(),
                    ),
                )
                conn.execute(
                    "INSERT INTO papers_fts VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        "doi:10.5555/legacy.001",
                        "Hospital Evacuation Simulation Under Legacy Schema",
                        "Emergency evacuation modeling in multi-floor wards.",
                        "Safety Science",
                        "Safety Science",
                        "evacuation_safety",
                        "",
                        "",
                        "",
                    ),
                )
                conn.commit()
            finally:
                conn.close()

            # Launch studio server directly on the legacy DB: MUST immediately return hits for 'evacuation'
            srv = create_server(db_path, host="127.0.0.1", port=0, lang="zh")
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/search?q=evacuation", timeout=5) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(len(data["hits"]), 1)
                    self.assertEqual(data["hits"][0]["paper_id"], "doi:10.5555/legacy.001")
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=5) as resp:
                    st = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(st["fts_indexed_rows"], 1)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_v060_l3_pure_structural_analogy_zero_jargon_overlap(self):
        """v0.6.0: Hospital evacuation query discovers semiconductor blocking flowshop via L3 motifs despite near-zero lexical overlap."""
        from paperlens.discover import run_discovery
        from paperlens.motifs import rebuild_discovery_motifs

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "analogy.sqlite"
            conn = connect(db_path)
            try:
                ensure_schema(conn, with_fts=True)
                ts = now_iso()
                papers = [
                    # Target domain: hospital evacuation (Chinese/English terms, no semiconductor jargon)
                    ("doi:10.1/hosp.1", "10.1/hosp.1", "Hospital ICU Evacuation Under Limited Beds", "A. Med", 2023, "Safety Science", "Safety Science", "safety_evacuation",
                     "Critical patients cannot leave the ward until a receiving bed becomes available; fairness for vulnerable groups is essential.", 50, "safety_evacuation", "Agent-Based / Cellular Automata Simulation", 2, "Evacuation Time", "Balanced", 0),
                    # Source domain 1: semiconductor blocking flowshop (zero hospital words, exact L3 capacity blocking + priority aging!)
                    ("doi:10.1/semi.1", "10.1/semi.1", "Blocking Flowshop Scheduling With Finite Buffers and Priority Aging", "B. Fab", 2024, "IEEE TSM", "IEEE TSM", "engineering_energy_robotics",
                     "A completed wafer job remains occupied on its machine whenever the finite downstream buffer is full; aging scheduling prevents low-priority job starvation.", 40, "engineering_energy_robotics", "Mathematical Optimization / Scheduling", 4, "Makespan", "Cautious", 1),
                    # Source domain 2: financial CVaR tail-risk control (zero hospital words, exact L3 tail risk)
                    ("doi:10.1/fin.1", "10.1/fin.1", "Distributionally Robust CVaR Control for Heavy-Tailed Portfolio Losses", "C. Fin", 2024, "Management Science", "Management Science", "math_stat_numerical",
                     "Minimizes conditional value-at-risk (CVaR) and worst-case heavy-tail loss under stochastic uncertainty.", 65, "math_stat_numerical", "Mathematical Optimization / Scheduling", 4, "Tail Risk", "Cautious", 1),
                    # Source domain 3: irrelevant paper (no shared motif, no shared words)
                    ("doi:10.1/irr.1", "10.1/irr.1", "Aesthetic Symbolism in Renaissance Oil Painting", "D. Art", 2022, "Art History", "Art History", "philosophy_ethics",
                     "Analyzes pigment brushwork and iconographic motifs in fifteenth century portraiture.", 10, "philosophy_ethics", "Normative / Philosophical Analysis", 1, "Interpretation", "Balanced", 0),
                ]
                for pid, doi, title, auth, yr, jn, jg, dom, abs_t, cites, prof, meth, tier, out, claim, code in papers:
                    conn.execute(
                        "INSERT INTO papers (paper_id,doi,title,authors,year,journal,journal_group,domain_tag,abstract,cited_by_count,fulltext_source,imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, doi, title, auth, yr, jn, jg, dom, abs_t, cites, "none", ts),
                    )
                    conn.execute(
                        "INSERT INTO paper_analyses (paper_id,profile_id,analyzer_version,evidence_scope,method_primary,method_tags_json,validation_tier,validation_label,validation_evidence,primary_outcome,theoretical_lens,causal_or_design,sensitivity_rigor,open_science_tier,code_repo_detected,code_urls_json,ethics_irb_detected,limitations_json,claim_calibration,domain_metrics_json,evidence_snippets_json,confidence,source_layer,analyzed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, prof, "0.6.0", "abstract", meth, "[]", tier, f"L{tier}", "", out, "", "", "Sensitivity", "Public Code" if code else "None", code, "[]", 0, '["lim"]', claim, "{}", "{}", 0.85, "auto", ts),
                    )
                rebuild_discovery_motifs(conn)
                conn.commit()

                res = run_discovery(
                    conn,
                    query="如何在人员、转运设备和接收能力有限的情况下，提高医院危重患者的疏散效率，同时兼顾公平性与极端尾部风险？",
                    target_profile="safety_evacuation",
                    top_k=5,
                    lang="zh",
                )
                cards = res["transfers"]["transfer_cards"]
                self.assertGreaterEqual(len(cards), 2)
                source_profs = {c["source_profile"] for c in cards}
                self.assertIn("engineering_energy_robotics", source_profs)
                self.assertIn("math_stat_numerical", source_profs)
                self.assertNotIn("philosophy_ethics", source_profs)
                # Confirm pure structural analogy flag triggers despite zero lexical overlap between Chinese query & English semiconductor/finance papers
                self.assertTrue(any(c["pure_structural_analogy"] for c in cards))
                # Confirm L4 assumption-conflict feasibility block is present
                self.assertIn("validation_blueprint", cards[0]["feasibility"])
                self.assertEqual(cards[0]["gap_grade"], "insufficient_evidence")  # tiny target_n=1 MUST NOT claim world-first gap!
            finally:
                conn.close()

    def test_v060_historical_cutoff_future_data_invariance_and_backtest(self):
        """v0.6.0 P0 Regression: Appending future (2021-2026) papers + huge citations MUST NOT alter `as_of_year=2020` predictions."""
        from paperlens.discover import backtest_discovery, run_discovery
        from paperlens.motifs import rebuild_discovery_motifs

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "temporal.sqlite"
            conn = connect(db_path)
            try:
                ensure_schema(conn, with_fts=True)
                ts = now_iso()
                # Pre-2021 corpus: safety_evacuation uses ABM; ai_cs_systems has RL with blocking/fairness motifs
                pre_papers = [
                    ("doi:10.2/s.1", "safety_evacuation", 2018, "Hospital evacuation capacity bottleneck simulation", "Finite receiving capacity causes ward congestion during evacuation.", "Agent-Based / Cellular Automata Simulation", 2, 10),
                    ("doi:10.2/s.2", "safety_evacuation", 2019, "Emergency triage fairness under limited beds", "Vulnerable patient priority scheduling with limited beds.", "Agent-Based / Cellular Automata Simulation", 2, 12),
                    ("doi:10.2/rl.1", "ai_cs_systems", 2019, "Backpressure routing and reinforcement learning with finite buffers", "Buffer blocking and priority aging prevent starvation under congestion.", "Reinforcement Learning", 4, 25),
                    ("doi:10.2/opt.1", "math_stat_numerical", 2020, "CVaR distributionally robust flowshop scheduling", "Conditional value-at-risk minimizes worst-case tail delay under finite capacity.", "Mathematical Optimization / Scheduling", 4, 15),
                ]
                for pid, prof, yr, title, abs_t, meth, tier, cites in pre_papers:
                    conn.execute(
                        "INSERT INTO papers (paper_id,doi,title,authors,year,journal,journal_group,domain_tag,abstract,cited_by_count,fulltext_source,imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, pid.replace("doi:", ""), title, "A. Hist", yr, "J", "J", prof, abs_t, cites, "none", ts),
                    )
                    conn.execute(
                        "INSERT INTO paper_analyses (paper_id,profile_id,analyzer_version,evidence_scope,method_primary,method_tags_json,validation_tier,validation_label,validation_evidence,primary_outcome,theoretical_lens,causal_or_design,sensitivity_rigor,open_science_tier,code_repo_detected,code_urls_json,ethics_irb_detected,limitations_json,claim_calibration,domain_metrics_json,evidence_snippets_json,confidence,source_layer,analyzed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, prof, "0.6.0", "abstract", meth, "[]", tier, f"L{tier}", "", "Efficiency", "", "", "Sensitivity", "Public Code", 1, "[]", 0, "[]", "Balanced", "{}", "{}", 0.8, "auto", ts),
                    )
                rebuild_discovery_motifs(conn)
                conn.commit()

                before = run_discovery(conn, query="finite receiving capacity blocking fairness", target_profile="safety_evacuation", as_of_year=2020, top_k=5)

                # Now append 2022-2025 future papers (including RL adoption in safety_evacuation) + massive citation spikes
                future_papers = [
                    ("doi:10.2/fut.1", "safety_evacuation", 2023, "Reinforcement learning for hospital evacuation under congestion", "Uses RL to adaptively route critical patients.", "Reinforcement Learning", 3, 9999),
                    ("doi:10.2/fut.2", "ai_cs_systems", 2024, "Next-gen blocking buffer transformer scheduling", "Massive new blocking buffer method with huge citations.", "Deep Learning", 4, 88888),
                ]
                for pid, prof, yr, title, abs_t, meth, tier, cites in future_papers:
                    conn.execute(
                        "INSERT INTO papers (paper_id,doi,title,authors,year,journal,journal_group,domain_tag,abstract,cited_by_count,fulltext_source,imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, pid.replace("doi:", ""), title, "B. Fut", yr, "J", "J", prof, abs_t, cites, "none", ts),
                    )
                    conn.execute(
                        "INSERT INTO paper_analyses (paper_id,profile_id,analyzer_version,evidence_scope,method_primary,method_tags_json,validation_tier,validation_label,validation_evidence,primary_outcome,theoretical_lens,causal_or_design,sensitivity_rigor,open_science_tier,code_repo_detected,code_urls_json,ethics_irb_detected,limitations_json,claim_calibration,domain_metrics_json,evidence_snippets_json,confidence,source_layer,analyzed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, prof, "0.6.0", "abstract", meth, "[]", tier, f"L{tier}", "", "Efficiency", "", "", "Sensitivity", "Public Code", 1, "[]", 0, "[]", "Balanced", "{}", "{}", 0.9, "auto", ts),
                    )
                # Also simulate cumulative citation growth on pre-2021 papers
                conn.execute("UPDATE papers SET cited_by_count = cited_by_count + 50000 WHERE year <= 2020")
                rebuild_discovery_motifs(conn)
                conn.commit()

                after = run_discovery(conn, query="finite receiving capacity blocking fairness", target_profile="safety_evacuation", as_of_year=2020, top_k=5)

                # Strict future-data invariance: scores, cards, gaps, and temporal counts MUST be identical!
                self.assertEqual(before["scale_metadata"]["temporal_eligible_rows"], after["scale_metadata"]["temporal_eligible_rows"])
                self.assertFalse(after["scale_metadata"]["citation_component_enabled"])
                self.assertEqual(
                    [(c["source_profile"], c["method_concept_id"], c["score"], c["gap_grade"]) for c in before["transfers"]["transfer_cards"]],
                    [(c["source_profile"], c["method_concept_id"], c["score"], c["gap_grade"]) for c in after["transfers"]["transfer_cards"]],
                )

                # Backtest must detect the 2023 RL adoption hit!
                bt = backtest_discovery(conn, cutoff_year=2020, horizon_years=5, target_profile="safety_evacuation", top_k=5, random_trials=50, seed=42)
                self.assertGreaterEqual(bt["metrics"]["adoption_hits"], 1)
                self.assertGreaterEqual(bt["metrics"]["validated_hits"], 1)
            finally:
                conn.close()

    def test_v060_web_studio_discover_endpoint_and_evidence_stratification(self):
        """v0.6.0: Web Studio `/api/discover` works end-to-end and never penalizes abstract-only papers for fulltext-only traits."""
        import threading
        import urllib.request
        from paperlens.web import create_server

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "studio_disc.sqlite"
            conn = connect(db_path)
            try:
                ensure_schema(conn, with_fts=True)
                ts = now_iso()
                # Abstract-only balanced paper (no code repo, no limitations — MUST NOT be flagged!)
                conn.execute(
                    "INSERT INTO papers (paper_id,doi,title,authors,year,journal,journal_group,domain_tag,abstract,cited_by_count,fulltext_source,imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("doi:10.3/ab.1", "10.3/ab.1", "Balanced Abstract Simulation Paper", "A. Ab", 2025, "Safety Science", "Safety Science", "safety_evacuation", "Exploratory simulation study of evacuation flows.", 5, "none", ts),
                )
                conn.execute(
                    "INSERT INTO paper_analyses (paper_id,profile_id,analyzer_version,evidence_scope,method_primary,method_tags_json,validation_tier,validation_label,validation_evidence,primary_outcome,theoretical_lens,causal_or_design,sensitivity_rigor,open_science_tier,code_repo_detected,code_urls_json,ethics_irb_detected,limitations_json,claim_calibration,domain_metrics_json,evidence_snippets_json,confidence,source_layer,analyzed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("doi:10.3/ab.1", "safety_evacuation", "0.6.0", "abstract", "Agent-Based Simulation", "[]", 1, "L1", "", "Evacuation Time", "", "", "None", "None", 0, "[]", 0, "[]", "Balanced", "{}", "{}", 0.6, "auto", ts),
                )
                # Fulltext paper with strong claim + L0 + no code + no limitations -> MUST be flagged as screening clue
                conn.execute(
                    "INSERT INTO papers (paper_id,doi,title,authors,year,journal,journal_group,domain_tag,abstract,cited_by_count,fulltext_source,imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("doi:10.3/ft.1", "10.3/ft.1", "Universally Optimal Evacuation Solver Without Validation", "B. Strong", 2025, "Safety Science", "Safety Science", "safety_evacuation", "Proves universally optimal solution for all hospitals.", 10, "local_pdf", ts),
                )
                conn.execute(
                    "INSERT INTO paper_analyses (paper_id,profile_id,analyzer_version,evidence_scope,method_primary,method_tags_json,validation_tier,validation_label,validation_evidence,primary_outcome,theoretical_lens,causal_or_design,sensitivity_rigor,open_science_tier,code_repo_detected,code_urls_json,ethics_irb_detected,limitations_json,claim_calibration,domain_metrics_json,evidence_snippets_json,confidence,source_layer,analyzed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("doi:10.3/ft.1", "safety_evacuation", "0.6.0", "fulltext", "Mathematical Optimization", "[]", 0, "L0", "", "Evacuation Time", "", "", "None", "None", 0, "[]", 0, "[]", "Strong / Overclaimed", "{}", "{}", 0.85, "auto", ts),
                )
                conn.commit()
            finally:
                conn.close()

            srv = create_server(db_path, host="127.0.0.1", port=0, lang="zh")
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/discover?lang=zh&target_profile=safety_evacuation", timeout=5) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    clues = data["evidence"]["screening_clues"]
                    clue_ids = [c["paper_id"] for c in clues]
                    self.assertIn("doi:10.3/ft.1", clue_ids)
                    self.assertNotIn("doi:10.3/ab.1", clue_ids)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_v061_p0_default_auto_routing_cli_and_web_en_zh(self):
        """v0.6.1 P0-1: Default discover without --target-profile MUST NOT crash and MUST route EN/ZH queries accurately."""
        import threading
        import urllib.parse
        import urllib.request
        from paperlens.discover import run_discovery
        from paperlens.motifs import rebuild_discovery_motifs
        from paperlens.web import create_server

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "autoroute.sqlite"
            conn = connect(db_path)
            try:
                ensure_schema(conn, with_fts=True)
                ts = now_iso()
                rows = [
                    ("doi:10.61/s.1", "safety_evacuation", 2022, "Hospital ICU emergency evacuation routing under finite bed capacity", "Evacuating critical patients with limited ambulances and triage.", "Agent-Based Simulation", 2),
                    ("doi:10.61/e.1", "engineering_energy_robotics", 2023, "Blocking flowshop scheduling with finite buffer capacity", "Job shop scheduling with finite intermediate buffers prevents blocking.", "Mathematical Optimization / Scheduling", 4),
                    ("doi:10.61/a.1", "ai_cs_systems", 2023, "Backpressure reinforcement learning for congested queues", "Dynamic queue control with fairness and starvation prevention.", "Reinforcement Learning", 4),
                ]
                for pid, prof, yr, title, abs_t, meth, tier in rows:
                    conn.execute(
                        "INSERT INTO papers (paper_id,doi,title,authors,year,journal,journal_group,domain_tag,abstract,cited_by_count,fulltext_source,imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, pid.replace("doi:", ""), title, "A. Test", yr, "J", "J", prof, abs_t, 10, "none", ts),
                    )
                    conn.execute(
                        "INSERT INTO paper_analyses (paper_id,profile_id,analyzer_version,evidence_scope,method_primary,method_tags_json,validation_tier,validation_label,validation_evidence,primary_outcome,theoretical_lens,causal_or_design,sensitivity_rigor,open_science_tier,code_repo_detected,code_urls_json,ethics_irb_detected,limitations_json,claim_calibration,domain_metrics_json,evidence_snippets_json,confidence,source_layer,analyzed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, prof, "0.6.1", "abstract", meth, "[]", tier, f"L{tier}", "", "Efficiency", "", "", "Sensitivity", "Public Code", 1, "[]", 0, "[]", "Balanced", "{}", "{}", 0.85, "auto", ts),
                    )
                rebuild_discovery_motifs(conn)
                conn.commit()

                # Direct Python call with target_profile=None (EN and ZH queries)
                res_en = run_discovery(conn, query="hospital ICU evacuation under finite receiving capacity and fairness", target_profile=None, top_k=5)
                self.assertEqual(res_en["target_profile"], "safety_evacuation")
                self.assertGreaterEqual(len(res_en["transfers"]["transfer_cards"]), 1)

                res_zh = run_discovery(conn, query="在有限接收容量和设备约束下，如何优化医院危重患者应急疏散并兼顾公平性？", target_profile=None, top_k=5, lang="zh")
                self.assertEqual(res_zh["target_profile"], "safety_evacuation")
                self.assertGreaterEqual(len(res_zh["transfers"]["transfer_cards"]), 1)
                # Ensure ZH colloquialisms trigger motifs
                zh_motif_keys = {m["key"] for m in res_zh["transfers"]["query_motifs"]}
                self.assertIn("constrained_capacity_blocking", zh_motif_keys)
                self.assertIn("priority_fairness_starvation", zh_motif_keys)
            finally:
                conn.close()

            # Web API default auto-routing (no target_profile param)
            srv = create_server(db_path, host="127.0.0.1", port=0, lang="zh")
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                q_enc = urllib.parse.quote("医院危重患者疏散排队拥堵与公平性")
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/discover?q={q_enc}&lang=zh", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(data["target_profile"], "safety_evacuation")
            finally:
                srv.shutdown()
                srv.server_close()

    def test_v061_p0_future_new_profile_quota_and_override_reanalysis_invariance(self):
        """v0.6.1 P0-2: Appending 211+ papers with brand-new future profiles AND materialized manual overrides + re-analysis MUST NOT change `as_of_year=2020` outputs."""
        from paperlens.discover import run_discovery
        from paperlens.motifs import rebuild_discovery_motifs

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "strict_invariance.sqlite"
            conn = connect(db_path)
            try:
                ensure_schema(conn, with_fts=True)
                ts = now_iso()
                # Create 220 historical papers across 2 source profiles + 1 target profile (> max_candidates=200 to trigger two-stage shortlist!)
                for i in range(15):
                    pid = f"doi:10.61/tgt.{i}"
                    conn.execute(
                        "INSERT INTO papers (paper_id,doi,title,authors,year,journal,journal_group,domain_tag,abstract,cited_by_count,fulltext_source,imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, f"10.61/tgt.{i}", f"Hospital evacuation bottleneck simulation {i}", "A. Tgt", 2018 + (i % 3), "Safety Science", "Safety Science", "safety_evacuation",
                         "Agent-based simulation of hospital evacuation with finite receiving capacity and wheelchair priority.", 5, "none", ts),
                    )
                for i in range(110):
                    pid = f"doi:10.61/eng.{i}"
                    conn.execute(
                        "INSERT INTO papers (paper_id,doi,title,authors,year,journal,journal_group,domain_tag,abstract,cited_by_count,fulltext_source,imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, f"10.61/eng.{i}", f"Blocking flowshop scheduling with finite buffers {i}", "B. Eng", 2017 + (i % 4), "IISE", "IISE", "engineering_energy_robotics",
                         "Mixed integer linear programming for blocking flowshop with finite buffer capacity and real-world factory field validation.", 10, "none", ts),
                    )
                for i in range(110):
                    pid = f"doi:10.61/cs.{i}"
                    conn.execute(
                        "INSERT INTO papers (paper_id,doi,title,authors,year,journal,journal_group,domain_tag,abstract,cited_by_count,fulltext_source,imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, f"10.61/cs.{i}", f"Backpressure reinforcement learning for fair queue routing {i}", "C. CS", 2017 + (i % 4), "IEEE", "IEEE", "ai_cs_systems",
                         "Reinforcement learning backpressure routing with finite buffers and tail-risk fairness evaluated on real-world datacenter trace.", 15, "none", ts),
                    )
                conn.commit()
                run_batch_analysis(conn, db_path, rebuild_fts=True)

                before = run_discovery(
                    conn,
                    query="hospital evacuation finite receiving capacity blocking fairness",
                    target_profile="safety_evacuation",
                    as_of_year=2020,
                    max_candidates=200,
                    top_k=6,
                )
                self.assertEqual(before["scale_metadata"]["retrieval_mode"], "two_stage_motif_historical")

                # 1. Insert 60 future (2023-2025) papers in BRAND-NEW profiles that did not exist in <= 2020!
                for idx, new_prof in enumerate(["materials_chemistry_physics", "economics_finance_management", "climate_earth_ecology"]):
                    for j in range(20):
                        pid = f"doi:10.61/fut.{idx}.{j}"
                        conn.execute(
                            "INSERT INTO papers (paper_id,doi,title,authors,year,journal,journal_group,domain_tag,abstract,cited_by_count,fulltext_source,imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (pid, f"10.61/fut.{idx}.{j}", f"Future {new_prof} blocking finite buffer fairness model {j}", "D. Fut", 2024, "Nature", "Nature", new_prof,
                             "Blocking finite capacity queue and CVaR tail-risk fairness under dynamic surge disruptions.", 99999, "none", ts),
                        )

                # 2. Apply post-hoc manual overrides on historical <=2020 papers AND run full batch re-analysis (materializing overrides into paper_analyses!)
                conn.execute(
                    "INSERT OR REPLACE INTO manual_overrides (paper_id, field_name, field_value, note, updated_at) VALUES (?,?,?,?,?)",
                    ("doi:10.61/eng.0", "validation_tier", "0", "post-hoc manual downgrade", ts),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO manual_overrides (paper_id, field_name, field_value, note, updated_at) VALUES (?,?,?,?,?)",
                    ("doi:10.61/cs.0", "method_primary", "Quantum Annealing", "post-hoc manual method relabel", ts),
                )
                conn.execute("UPDATE papers SET cited_by_count = cited_by_count + 99999 WHERE year <= 2020")
                conn.commit()
                run_batch_analysis(conn, db_path, rebuild_fts=True)

                after = run_discovery(
                    conn,
                    query="hospital evacuation finite receiving capacity blocking fairness",
                    target_profile="safety_evacuation",
                    as_of_year=2020,
                    max_candidates=200,
                    top_k=6,
                )

                # Total corpus rows, temporal eligible rows, candidate pool, channels, cards, and gaps MUST be bit-for-bit identical!
                self.assertEqual(before["scale_metadata"]["total_corpus_rows"], after["scale_metadata"]["total_corpus_rows"])
                self.assertEqual(before["scale_metadata"]["temporal_eligible_rows"], after["scale_metadata"]["temporal_eligible_rows"])
                self.assertEqual(before["scale_metadata"]["candidate_pool_size"], after["scale_metadata"]["candidate_pool_size"])
                self.assertEqual(before["scale_metadata"]["candidate_channels"], after["scale_metadata"]["candidate_channels"])
                self.assertEqual(
                    [(c["source_profile"], c["method_concept_id"], c["score"], c["gap_grade"]) for c in before["transfers"]["transfer_cards"]],
                    [(c["source_profile"], c["method_concept_id"], c["score"], c["gap_grade"]) for c in after["transfers"]["transfer_cards"]],
                )
                self.assertEqual(before["gaps"]["cross_profile_method_gaps"], after["gaps"]["cross_profile_method_gaps"])
            finally:
                conn.close()

    def test_v061_p1_honest_l0_gap_grading_and_f01_f08_polarity_guardrails(self):
        """v0.6.1 P1-3 & P1-4: L0 adjacent leads are never called L3/L4 validated; F01-F08 guardrails respect negation & verified alignments."""
        from paperlens.discover import grade_gap
        from paperlens.motifs import assess_transfer_feasibility

        # 1. L0-only adjacent leads MUST NOT claim L3/L4 validation!
        g_en, reason_en = grade_gap(
            direct_n=0, adjacent_total_n=5, adjacent_l34_n=0,
            target_n=30, fulltext_n=10, represented_years=5, text_coverage=0.9, lang="en",
        )
        self.assertEqual(g_en, "adjacent_only")
        self.assertIn("0 at L3/L4", reason_en)
        self.assertNotIn("validated", reason_en.lower())

        g_zh, reason_zh = grade_gap(
            direct_n=0, adjacent_total_n=4, adjacent_l34_n=0,
            target_n=30, fulltext_n=10, represented_years=5, text_coverage=0.9, lang="zh",
        )
        self.assertEqual(g_zh, "adjacent_only")
        self.assertIn("0 篇达到 L3/L4", reason_zh)

        # 2. F01 negation / alignment: "non-preemptive" + "finite buffers" + "CVaR" + "fairness" -> verified_alignments, ZERO false conflicts!
        feas_aligned = assess_transfer_feasibility(
            source_text=(
                "We formulate a non-preemptive blocking flowshop with strictly finite buffer capacity, "
                "real-time online dispatch, CVaR tail-risk constraints, and Jain's fairness index under heterogeneous servers."
            ),
            target_text="Hospital critical patient evacuation under finite receiving capacity, tail risk, and fairness.",
            source_profile="engineering_energy_robotics",
            target_profile="safety_evacuation",
            shared_motifs=["constrained_capacity_blocking", "priority_fairness_starvation"],
            lang="en",
        )
        self.assertEqual(feas_aligned["assumption_conflicts"], [])
        self.assertEqual(feas_aligned["status"], "plausible")
        aligned_ids = {va["rule_id"] for va in feas_aligned["verified_alignments"]}
        self.assertIn("F01", aligned_ids)
        self.assertIn("F02", aligned_ids)
        self.assertIn("F03", aligned_ids)
        self.assertIn("F04", aligned_ids)

        # 3. Real conflict: source explicitly allows preemptive dropping & unlimited buffers -> HIGH conflicts -> blocked_as_stated!
        feas_conflict = assess_transfer_feasibility(
            source_text="Our preemptive job scheduling algorithm assumes unlimited buffers and optimizes expected delay only.",
            target_text="Non-preemptive ICU patient evacuation with finite receiving capacity and extreme tail risk.",
            source_profile="ai_cs_systems",
            target_profile="safety_evacuation",
            shared_motifs=["constrained_capacity_blocking"],
            lang="en",
        )
        conflict_ids = {cf["rule_id"] for cf in feas_conflict["assumption_conflicts"]}
        self.assertIn("F01", conflict_ids)
        self.assertIn("F02", conflict_ids)
        self.assertIn("F03", conflict_ids)
        self.assertEqual(feas_conflict["status"], "blocked_as_stated")

    def test_v061_p1_concatenated_doi_and_comma_author_both_order_merge(self):
        """v0.6.1 P1-5: Concatenated `doi:10.1016/...` and comma-separated PDF author lines merge cleanly in BOTH import orders."""
        from paperlens.ingest import _clean_pdf_metadata, _extract_author_surnames, _upsert_paper
        from paperlens.schema import norm_doi

        # 1. Concatenated DOI extraction & norm_doi cleanup
        self.assertEqual(norm_doi("doi:10.1016/j.ssci.2024.106500."), "10.1016/j.ssci.2024.106500")
        self.assertEqual(norm_doi("https://doi.org/10.1007/s11069-024-06500-1)"), "10.1007/s11069-024-06500-1")
        _, _, _, doi_hit = _clean_pdf_metadata(
            "Safety Science\ndoi:10.1016/j.ssci.2024.106500\nHospital Evacuation Coordination Under Surge\nJane Müller, John Smith",
            "",
            "Full text body.",
        )
        self.assertEqual(doi_hit, "10.1016/j.ssci.2024.106500")

        # 2. Comma-separated PDF authors & diacritics match RIS inverted authors
        pdf_sn = _extract_author_surnames("Jane Müller, John Smith, and Alice Zhang")
        ris_sn = _extract_author_surnames("Muller, Jane; Smith, John; Zhang, Alice")
        self.assertEqual(pdf_sn, {"muller", "smith", "zhang"})
        self.assertEqual(ris_sn, {"muller", "smith", "zhang"})

        # 3. Both-order merge (RIS -> PDF and PDF -> RIS) with NO DOI, identical title, comma vs semicolon authors
        for order in ("ris_first", "pdf_first"):
            with tempfile.TemporaryDirectory() as tmp:
                conn = connect(Path(tmp) / f"{order}.sqlite")
                try:
                    ensure_schema(conn, with_fts=True)
                    ris_rec = {
                        "title": "Coordinated Wheelchair Evacuation Under Limited Hospital Receiving Capacity",
                        "authors": "Muller, Jane; Smith, John; Zhang, Alice",
                        "year": 2024,
                        "journal": "Safety Science",
                        "abstract": "Detailed RIS abstract about coordinated wheelchair evacuation.",
                    }
                    pdf_rec = {
                        "paper_id": "pdf:abc123456789",
                        "title": "Coordinated Wheelchair Evacuation Under Limited Hospital Receiving Capacity",
                        "authors": "Jane Müller, John Smith, Alice Zhang",
                        "year": 2024,
                        "fulltext_source": "local_pdf",
                        "fulltext_path": "raw_fulltext/pdf_ingest/test.txt",
                        "fulltext_chars": 15000,
                    }
                    first, second = (ris_rec, pdf_rec) if order == "ris_first" else (pdf_rec, ris_rec)
                    self.assertEqual(_upsert_paper(conn, first), "inserted")
                    self.assertEqual(_upsert_paper(conn, second), "merged")
                    rows = conn.execute("SELECT title, journal, fulltext_source, fulltext_chars FROM papers").fetchall()
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(rows[0]["journal"], "Safety Science")
                    self.assertEqual(rows[0]["fulltext_source"], "local_pdf")
                    self.assertEqual(rows[0]["fulltext_chars"], 15000)
                finally:
                    conn.close()

    def test_v061_frontier_sparse_window_and_web_backtest_validation(self):
        """v0.6.1 P2: Frontier spillovers handle 1-year windows safely; Web Studio exposes backtest UI and returns HTTP 400 on invalid cutoff years."""
        import threading
        import urllib.error
        import urllib.request
        from paperlens.discover import discover_frontier_spillovers
        from paperlens.web import create_server

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "edge_web.sqlite"
            conn = connect(db_path)
            try:
                ensure_schema(conn, with_fts=True)
                ts = now_iso()
                # Single-year corpus (all 2024)
                conn.execute(
                    "INSERT INTO papers (paper_id,doi,title,authors,year,journal,journal_group,domain_tag,abstract,cited_by_count,fulltext_source,imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("doi:10.61/y.1", "10.61/y.1", "Single year evacuation model", "A. One", 2024, "J", "J", "safety_evacuation", "Finite capacity evacuation.", 5, "none", ts),
                )
                conn.execute(
                    "INSERT INTO paper_analyses (paper_id,profile_id,analyzer_version,evidence_scope,method_primary,method_tags_json,validation_tier,validation_label,validation_evidence,primary_outcome,theoretical_lens,causal_or_design,sensitivity_rigor,open_science_tier,code_repo_detected,code_urls_json,ethics_irb_detected,limitations_json,claim_calibration,domain_metrics_json,evidence_snippets_json,confidence,source_layer,analyzed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("doi:10.61/y.1", "safety_evacuation", "0.6.1", "abstract", "Agent-Based Simulation", "[]", 2, "L2", "", "Efficiency", "", "", "None", "None", 0, "[]", 0, "[]", "Balanced", "{}", "{}", 0.7, "auto", ts),
                )
                conn.commit()
                fr = discover_frontier_spillovers(conn, target_profile="safety_evacuation")
                self.assertEqual(fr["spillovers"], [])
                self.assertEqual(fr["target_profile"], "safety_evacuation")
            finally:
                conn.close()

            srv = create_server(db_path, host="127.0.0.1", port=0, lang="en")
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                # 1. HTML includes inline Backtest button & runBacktest()
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
                    html = resp.read().decode("utf-8")
                    self.assertIn("runBacktest()", html)
                    self.assertIn("discBacktestOut", html)

                # 2. Malformed as_of_year -> HTTP 400 (never silently falls back to live corpus!)
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/api/discover?as_of_year=abc", timeout=5)
                self.assertEqual(ctx.exception.code, 400)

                # 3. Valid POST /api/discover/backtest with seed=0 returns 200 and clean null precision when evaluated_k==0
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/discover/backtest",
                    data=json.dumps({"cutoff_year": 2020, "horizon_years": 5, "seed": 0, "lang": "en"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    bt = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(bt["evaluated_k"], 0)
                    self.assertIsNone(bt["metrics"]["precision_at_k"])
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
