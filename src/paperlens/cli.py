"""Unified CLI entrypoint for PaperLens (`paperlens <command>`)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .analyzer import explain_paper, rebuild_fts_index, render_explain_markdown, run_batch_analysis
from .analytics import compute_corpus_analytics, render_analytics_markdown, save_analytics_outputs
from .benchmark import benchmark_manuscript, render_benchmark_markdown
from .dashboard import write_dashboard
from .discover import backtest_discovery, render_discovery_markdown, run_discovery
from .evaluate import evaluate_against_gold, render_evaluation_markdown
from .exports import fetch_records_for_export, save_citation_export
from .ingest import ingest_crossref, ingest_file, ingest_openalex, ingest_pdf_dir
from .maintenance import (
    build_sanitized_sample_db,
    export_csv_json,
    export_dimensions_template,
    import_dimensions_csv,
    run_doctor,
)
from .profiles import PROFILES, register_profile_overrides
from .retrieval import search_papers
from .schema import connect, ensure_schema, get_fts_tokenizer, now_iso
from .web import run_studio_server


def _ensure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def cmd_analyze(args: argparse.Namespace) -> int:
    if getattr(args, "profiles_config", None):
        register_profile_overrides(args.profiles_config)
    db_path = Path(args.db)
    if getattr(args, "explain", None):
        conn = connect(db_path, readonly=True)
        try:
            trace = explain_paper(conn, db_path, args.explain, profile_override=args.profile)
        finally:
            conn.close()
        if getattr(args, "json", False):
            print(json.dumps(trace, ensure_ascii=False, indent=2))
        else:
            print(render_explain_markdown(trace))
        return 0

    conn = connect(db_path, readonly=False)
    try:
        summary = run_batch_analysis(
            conn,
            db_path,
            profile_override=args.profile,
            domain_filter=args.domain,
            limit=args.limit,
            rebuild_fts=not args.no_fts,
            fts_tokenizer=getattr(args, "fts_tokenizer", None),
            include_fulltext_in_fts=not getattr(args, "no_fulltext_index", False),
            max_fulltext_chars=int(getattr(args, "max_fulltext_chars", 0) or 0),
        )
    finally:
        conn.close()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_rebuild_fts(args: argparse.Namespace) -> int:
    db_path = Path(args.db)
    conn = connect(db_path, readonly=False)
    try:
        details = rebuild_fts_index(
            conn,
            db_path=db_path,
            fts_tokenizer=args.fts_tokenizer,
            include_fulltext=not getattr(args, "no_fulltext_index", False),
            max_fulltext_chars=int(getattr(args, "max_fulltext_chars", 0) or 0),
            return_details=True,
        )
        active = get_fts_tokenizer(conn)
        conn.commit()
    finally:
        conn.close()
    print(
        json.dumps(
            {
                "fts5_indexed_rows": details["indexed_rows"],
                "fts5_fulltext_indexed": details["fulltext_indexed"],
                "fts_tokenizer": active,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_export_dimensions_template(args: argparse.Namespace) -> int:
    conn = connect(args.db, readonly=False)
    try:
        info = export_dimensions_template(
            conn,
            args.out,
            framework_id=args.framework,
            profile=args.profile,
            limit=args.limit,
            blank=args.blank,
        )
    finally:
        conn.close()
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_import_dimensions(args: argparse.Namespace) -> int:
    conn = connect(args.db, readonly=False)
    try:
        info = import_dimensions_csv(conn, args.file, framework_id=args.framework)
    finally:
        conn.close()
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    if getattr(args, "profiles_config", None):
        register_profile_overrides(args.profiles_config)
    db_path = Path(args.db)
    conn = connect(db_path, readonly=True)
    try:
        trace = explain_paper(conn, db_path, args.paper_id, profile_override=args.profile)
    finally:
        conn.close()
    if args.json:
        print(json.dumps(trace, ensure_ascii=False, indent=2))
    else:
        print(render_explain_markdown(trace))
    return 0


def cmd_score_dimension(args: argparse.Namespace) -> int:
    conn = connect(args.db, readonly=False)
    try:
        ensure_schema(conn, with_fts=False)
        conn.execute(
            """INSERT OR REPLACE INTO paper_dimensions
               (paper_id, framework_id, dim_key, dim_label, score, max_score, rationale, source_layer, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                args.paper_id,
                args.framework,
                args.dim_key,
                args.dim_label or args.dim_key,
                float(args.score),
                float(args.max_score),
                args.rationale or "",
                "manual",
                now_iso(),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    print(
        f"Saved manual dimension score: {args.paper_id} [{args.framework}.{args.dim_key}] = "
        f"{args.score}/{args.max_score}"
    )
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    conn = connect(args.db, readonly=True)
    try:
        hits = search_papers(
            conn,
            args.query,
            profile=args.profile,
            journal=args.journal,
            domain=args.domain,
            method=args.method,
            year_min=args.year_min,
            year_max=args.year_max,
            tier_min=args.tier_min,
            tier_max=args.tier_max,
            fulltext_only=args.fulltext,
            code_only=args.code_only,
            limit=args.limit,
        )
    finally:
        conn.close()

    if args.json:
        print(
            json.dumps(
                [
                    {
                        "paper_id": h.paper_id,
                        "score": h.score,
                        "year": h.year,
                        "journal": h.journal,
                        "profile": h.profile_id,
                        "method": h.method_primary,
                        "tier": h.validation_tier,
                        "fulltext": h.has_fulltext,
                        "citations": h.cited_by_count,
                        "doi": h.doi,
                        "title": h.title,
                        "snippet": h.snippet,
                    }
                    for h in hits
                ],
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    print(f"Found {len(hits)} matching papers:\n")
    for idx, h in enumerate(hits, 1):
        ft = "FT" if h.has_fulltext else "AB"
        tier_s = f"L{h.validation_tier}" if h.validation_tier is not None else "-"
        print(
            f"{idx:2d}. [{h.year or '----'}] ({ft} | {tier_s} | {h.profile_id or '-'} | score={h.score}) "
            f"{h.journal or h.journal_group}"
        )
        print(f"    {h.title}")
        print(f"    Method: {h.method_primary or '-'} | Cites: {h.cited_by_count} | DOI: {h.doi or '-'}")
        if h.snippet:
            print(f"    Snippet: {h.snippet[:180]}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    conn = connect(args.db, readonly=True)
    try:
        report = compute_corpus_analytics(
            conn,
            profile_filter=args.profile,
            journal_filter=args.journal,
        )
    finally:
        conn.close()

    if args.out_dir:
        json_p, md_p = save_analytics_outputs(report, Path(args.out_dir), prefix=args.prefix)
        print(f"Saved JSON report: {json_p}")
        print(f"Saved Markdown report: {md_p}")
    else:
        print(render_analytics_markdown(report))
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    conn = connect(args.db, readonly=True)
    try:
        result = benchmark_manuscript(
            conn,
            args.manuscript,
            target_journal=args.journal,
            profile_override=args.profile,
            supplement_path=args.supplement,
            top_k=args.top_k,
        )
    finally:
        conn.close()

    md = render_benchmark_markdown(result)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
        print(f"Saved benchmark report: {out_path}")
    else:
        print(md)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    db_path = Path(args.db)
    conn = connect(db_path, readonly=True)
    try:
        diag = run_doctor(conn, db_path)
    finally:
        conn.close()
    print(json.dumps(diag, ensure_ascii=False, indent=2))
    return 0 if diag["status"] == "healthy" else 2


def cmd_export(args: argparse.Namespace) -> int:
    conn = connect(args.db, readonly=True)
    try:
        count = export_csv_json(
            conn,
            args.out,
            fmt=args.format,
            profile=args.profile,
            journal=args.journal,
            fulltext_only=args.fulltext,
        )
    finally:
        conn.close()
    print(f"Exported {count} records -> {args.out}")
    return 0


def cmd_override(args: argparse.Namespace) -> int:
    conn = connect(args.db, readonly=False)
    try:
        ensure_schema(conn, with_fts=False)
        conn.execute(
            """INSERT OR REPLACE INTO manual_overrides
               (paper_id, field_name, field_value, note, updated_at)
               VALUES (?,?,?,?,?)""",
            (args.paper_id, args.field, args.value, args.note or "", now_iso()),
        )
        conn.commit()
    finally:
        conn.close()
    print(f"Saved manual override: {args.paper_id} -> {args.field} = {args.value}")
    return 0


def cmd_make_sample(args: argparse.Namespace) -> int:
    include_ids: list[str] = []
    if getattr(args, "pin_gold", None):
        for line in Path(args.pin_gold).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                obj = json.loads(line)
                if obj.get("paper_id"):
                    include_ids.append(str(obj["paper_id"]))
    info = build_sanitized_sample_db(
        args.source_db,
        args.target_db,
        per_profile=args.per_profile,
        include_ids=include_ids or None,
    )
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_cite(args: argparse.Namespace) -> int:
    conn = connect(args.db, readonly=True)
    try:
        records = fetch_records_for_export(
            conn,
            query=args.query,
            profile=args.profile,
            journal=args.journal,
            domain=args.domain,
            year_min=args.year_min,
            year_max=args.year_max,
            tier_min=args.tier_min,
            tier_max=args.tier_max,
            fulltext_only=args.fulltext,
            code_only=args.code_only,
            limit=args.limit,
        )
    finally:
        conn.close()
    saved = save_citation_export(records, args.out, args.format)
    print(f"Exported {len(records)} studies ({args.format}) -> {saved}")
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    conn = connect(args.db, readonly=True)
    try:
        out_p = write_dashboard(
            conn,
            args.out,
            title=args.title,
            max_rows=args.max_rows,
            lang=args.lang,
        )
    finally:
        conn.close()
    print(f"Generated standalone offline HTML dashboard ({args.lang}) -> {out_p}")
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    db_path = Path(args.db)
    conn = connect(db_path, readonly=True)
    try:
        ev = evaluate_against_gold(conn, db_path, args.gold)
    finally:
        conn.close()
    if args.json:
        print(json.dumps(ev, ensure_ascii=False, indent=2))
    else:
        md = render_evaluation_markdown(ev)
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(md, encoding="utf-8")
            print(f"Saved evaluation report -> {args.out}")
        else:
            print(md)
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    db_path = Path(args.db)
    fts_tok = getattr(args, "fts_tokenizer", None)
    conn = connect(db_path, readonly=False)
    try:
        if args.openalex:
            res = ingest_openalex(
                conn,
                args.openalex,
                max_records=args.max_records,
                year_min=args.year_min,
                year_max=args.year_max,
                issn=args.issn,
                domain_tag=args.domain or "",
                journal_group=args.journal_group or "",
                oa_only=args.oa_only,
            )
        elif args.crossref:
            res = ingest_crossref(
                conn,
                args.crossref,
                max_records=args.max_records,
                year_min=args.year_min,
                year_max=args.year_max,
                issn=args.issn,
                domain_tag=args.domain or "",
                journal_group=args.journal_group or "",
            )
        elif getattr(args, "pdf_dir", None):
            res = ingest_pdf_dir(
                conn,
                db_path,
                args.pdf_dir,
                recursive=args.recursive,
                crossref_enrich=args.crossref_enrich,
                domain_tag=args.domain or "",
                journal_group=args.journal_group or "",
                fts_tokenizer=fts_tok,
            )
        elif args.file:
            res = ingest_file(
                conn,
                args.file,
                domain_tag=args.domain or "",
                journal_group=args.journal_group or "",
            )
        else:
            raise SystemExit(
                "Provide --openalex <query>, --crossref <query>, --pdf-dir <folder>, or --file <path.bib|.ris|.csv|.json|.jsonl>"
            )

        if args.analyze and (res.get("inserted", 0) > 0 or res.get("merged_existing", 0) > 0):
            res["analysis"] = run_batch_analysis(
                conn,
                db_path,
                rebuild_fts=True,
                fts_tokenizer=fts_tok,
                include_fulltext_in_fts=not getattr(args, "no_fulltext_index", False),
                max_fulltext_chars=int(getattr(args, "max_fulltext_chars", 0) or 0),
            )
        elif fts_tok:
            rebuild_fts_index(
                conn,
                db_path=db_path,
                fts_tokenizer=fts_tok,
                include_fulltext=not getattr(args, "no_fulltext_index", False),
                max_fulltext_chars=int(getattr(args, "max_fulltext_chars", 0) or 0),
            )
            conn.commit()
    finally:
        conn.close()
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    run_studio_server(
        args.db,
        host=args.host,
        port=args.port,
        lang=args.lang,
        profiles_config=getattr(args, "profiles_config", None),
        open_browser=not args.no_open,
    )
    return 0


def cmd_discover(args: argparse.Namespace) -> int:
    if getattr(args, "profiles_config", None):
        register_profile_overrides(args.profiles_config)
    db_path = Path(args.db)
    if args.rebuild_motifs:
        conn_w = connect(db_path, readonly=False)
        try:
            ensure_schema(conn_w, with_fts=False)
            from .motifs import rebuild_discovery_motifs
            mstats = rebuild_discovery_motifs(conn_w)
            conn_w.commit()
            if not args.json:
                print(
                    f"Rebuilt discovery_motifs index: {mstats['motif_postings']:,} postings across {mstats['papers_scanned']:,} papers.",
                    file=sys.stderr,
                )
        finally:
            conn_w.close()

    conn = connect(db_path, readonly=True)
    try:
        if args.backtest:
            res = backtest_discovery(
                conn,
                cutoff_year=int(args.as_of_year or 2020),
                horizon_years=int(args.horizon_years),
                target_profile=args.target_profile,
                top_k=int(args.top_k),
                max_candidates=int(args.max_candidates),
                random_trials=int(args.random_trials),
                seed=int(args.seed),
                lang=args.lang,
            )
            if args.json:
                out_str = json.dumps(res, ensure_ascii=False, indent=2)
            else:
                m = res["metrics"]
                p_pct_s = f"{m['precision_pct']}%" if m["precision_pct"] is not None else "N/A"
                ci_s = (
                    f"[{m['precision_ci95'][0]}–{m['precision_ci95'][1]}%]"
                    if m["precision_ci95"] is not None
                    else "N/A"
                )
                rand_s = (
                    f"{round(m['random_baseline_precision'] * 100, 1)}%"
                    if m["random_baseline_precision"] is not None
                    else "N/A"
                )
                lines = [
                    f"# PaperLens Historical Discovery Backtest (`year <= {res['cutoff_year']}` → `{res['future_window'][0]}–{res['future_window'][1]}`)",
                    "",
                    f"- **Target Profile**: `{res['target_profile']}` | **Historical Eligible**: {res['historical_eligible_rows']:,} | **Future Target Papers**: {res['future_target_rows']:,}",
                    f"- **Opportunity Universe**: {res['opportunity_universe_size']} concepts | **Evaluated Top-K**: {res['evaluated_k']}",
                    f"- **Precision@K**: **{p_pct_s}** (95% Wilson CI: {ci_s}, hits={m['adoption_hits']}/{res['evaluated_k']})",
                    f"- **Random Baseline**: {rand_s} | **Lift**: `{m['lift_over_random']}` | **Randomization p**: `{m['randomization_p_value']}`",
                    f"- **Replicated (≥2 papers)**: {m['replicated_hits']} | **L3/L4 Validated**: {m['validated_hits']} | **Median Lag**: {m['median_years_to_adoption']} yr",
                    f"- **Elapsed**: {res['elapsed_ms']} ms",
                    "",
                    f"> {res['note']}",
                    "",
                    "| # | Source Method | Source Profile | Score | Pure Analogy | Adopted? | Future N | Lag (yr) |",
                    "|---:|---|---|---:|:---:|:---:|---:|---:|",
                ]
                for idx, p in enumerate(res["predictions"], 1):
                    lines.append(
                        f"| {idx} | {p['source_method']} | `{p['source_profile']}` | {p['score']} | "
                        f"{'Yes' if p['pure_structural_analogy'] else 'No'} | "
                        f"{'YES' if p['adoption_hit'] else 'No'} | {p['future_papers_n']} | {p['years_to_adoption'] if p['years_to_adoption'] is not None else '-'} |"
                    )
                out_str = "\n".join(lines) + "\n"
        else:
            excl = [x.strip() for x in (args.exclude_profiles or "").split(",") if x.strip()]
            res = run_discovery(
                conn,
                query=args.query or "",
                manuscript_path=args.manuscript,
                target_profile=args.target_profile,
                exclude_profiles=excl,
                top_k=int(args.top_k),
                max_candidates=int(args.max_candidates),
                as_of_year=args.as_of_year,
                pure_analogies_only=bool(args.pure_analogies_only),
                lang=args.lang,
            )
            out_str = json.dumps(res, ensure_ascii=False, indent=2) if args.json else render_discovery_markdown(res)
    finally:
        conn.close()

    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(out_str, encoding="utf-8")
        print(f"Saved discovery report -> {out_p}")
    else:
        print(out_str)
    return 0


def cmd_profiles(args: argparse.Namespace) -> int:
    if getattr(args, "profiles_config", None):
        register_profile_overrides(args.profiles_config)
    for pid, prof in PROFILES.items():
        print(f"- {pid}: {prof.display_name}")
        print(f"  {prof.description}")
        print(f"  Domain tags: {', '.join(prof.domain_tags)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="paperlens",
        description="PaperLens: Multi-domain local academic paper analyzer, hybrid search & empirical benchmarker.",
    )
    ap.add_argument("--version", action="version", version=f"paperlens {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    # ingest (OpenAlex / Crossref API / Local PDF folder / BibTeX / RIS / CSV / JSON)
    p_in = sub.add_parser("ingest", help="Ingest papers from OpenAlex/Crossref API, local PDF folder, or .bib/.ris/.csv/.json files")
    p_in.add_argument("--db", required=True, help="Target SQLite database (created if missing)")
    p_in.add_argument("--openalex", default=None, help="OpenAlex search query string")
    p_in.add_argument("--crossref", default=None, help="Crossref Works API search query string")
    p_in.add_argument("--pdf-dir", default=None, help="Directory of local *.pdf files (requires optional pypdf: pip install \"paperlens[pdf]\")")
    p_in.add_argument("--recursive", action="store_true", help="Recursively scan subdirectories when using --pdf-dir")
    p_in.add_argument("--crossref-enrich", action="store_true", help="Enrich local PDF metadata via Crossref API when DOI is detected")
    p_in.add_argument("--file", default=None, help="Local .bib, .ris, .csv, .json, or .jsonl file path")
    p_in.add_argument("--max-records", type=int, default=50, help="Max API records to fetch")
    p_in.add_argument("--year-min", type=int, default=None)
    p_in.add_argument("--year-max", type=int, default=None)
    p_in.add_argument("--issn", default=None, help="Filter OpenAlex/Crossref by journal ISSN (e.g. 0925-7535)")
    p_in.add_argument("--domain", default="", help="Assign domain_tag to imported records")
    p_in.add_argument("--journal-group", default="", help="Assign journal_group label")
    p_in.add_argument("--oa-only", action="store_true", help="Only fetch Open Access records from OpenAlex")
    p_in.add_argument("--fts-tokenizer", choices=("porter", "trigram"), default=None, help="FTS5 tokenizer ('porter' for English, 'trigram' for CJK/multilingual)")
    p_in.add_argument("--no-fulltext-index", action="store_true", help="Skip indexing PDF full-text bodies into FTS5 (smaller DB)")
    p_in.add_argument("--max-fulltext-chars", type=int, default=0, help="Optional per-paper character cap for FTS5 full-text indexing (0 = unlimited)")
    p_in.add_argument("--analyze", action="store_true", help="Automatically run PaperLens analysis & FTS5 after ingest")
    p_in.set_defaults(func=cmd_ingest)

    # serve (zero-dependency local web studio)
    p_srv = sub.add_parser("serve", help="Launch zero-dependency local web studio (drag-and-drop PDF/RIS/BibTeX, search & dashboard)")
    p_srv.add_argument("--db", default="paperlens_studio.sqlite", help="Target SQLite database (created if missing)")
    p_srv.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1 localhost only)")
    p_srv.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    p_srv.add_argument("--lang", choices=("zh", "en"), default="zh", help="Default studio UI language (zh or en)")
    p_srv.add_argument("--profiles-config", default=None, help="Optional JSON file extending or adding custom profiles")
    p_srv.add_argument("--no-open", action="store_true", help="Do not automatically open the browser tab")
    p_srv.set_defaults(func=cmd_serve)

    # profiles
    p_prof = sub.add_parser("profiles", help="List built-in (and optional custom JSON) multi-domain analysis profiles")
    p_prof.add_argument("--profiles-config", default=None, help="Optional JSON file extending or adding custom profiles")
    p_prof.set_defaults(func=cmd_profiles)

    # analyze
    p_an = sub.add_parser("analyze", help="Run non-destructive multi-domain analysis, 6D scoring & FTS5 index")
    p_an.add_argument("--db", required=True, help="Path to SQLite database")
    p_an.add_argument("--profile", default=None, help="Force a specific profile ID")
    p_an.add_argument("--profiles-config", default=None, help="Optional JSON file extending routing hints or adding custom profiles")
    p_an.add_argument("--domain", default=None, help="Only analyze a specific domain_tag or journal_group substring")
    p_an.add_argument("--limit", type=int, default=None, help="Analyze only top N papers (for quick testing)")
    p_an.add_argument("--explain", default=None, help="Explain rule provenance for a single paper_id or DOI without writing to DB")
    p_an.add_argument("--json", action="store_true", help="Output --explain provenance as JSON")
    p_an.add_argument("--fts-tokenizer", choices=("porter", "trigram"), default=None, help="FTS5 tokenizer ('porter' for English, 'trigram' for CJK/multilingual)")
    p_an.add_argument("--no-fulltext-index", action="store_true", help="Exclude cached PDF full-text bodies from FTS5 index (smaller DB)")
    p_an.add_argument("--max-fulltext-chars", type=int, default=0, help="Optional per-paper character cap for FTS5 full-text indexing (0 = unlimited)")
    p_an.add_argument("--no-fts", action="store_true", help="Skip rebuilding FTS5 search index")
    p_an.set_defaults(func=cmd_analyze)

    # rebuild-fts (switch or refresh FTS5 index tokenizer without re-running analysis)
    p_fts = sub.add_parser("rebuild-fts", help="Rebuild SQLite FTS5 search index with 'porter' (English) or 'trigram' (CJK/multilingual)")
    p_fts.add_argument("--db", required=True, help="Path to SQLite database")
    p_fts.add_argument("--fts-tokenizer", choices=("porter", "trigram"), default="porter", help="Target FTS5 tokenizer")
    p_fts.add_argument("--no-fulltext-index", action="store_true", help="Exclude cached PDF full-text bodies from FTS5 index")
    p_fts.add_argument("--max-fulltext-chars", type=int, default=0, help="Optional per-paper character cap for FTS5 full-text indexing (0 = unlimited)")
    p_fts.set_defaults(func=cmd_rebuild_fts)

    # explain (dedicated alias for analyze --explain)
    p_exp = sub.add_parser("explain", help="Trace exact matched regex rules, section scopes & confidence for a single paper")
    p_exp.add_argument("--db", required=True, help="Path to SQLite database")
    p_exp.add_argument("paper_id", help="Exact paper_id, DOI, or substring")
    p_exp.add_argument("--profile", default=None, help="Force a specific profile ID")
    p_exp.add_argument("--profiles-config", default=None, help="Optional custom profiles JSON")
    p_exp.add_argument("--json", action="store_true", help="Emit structured JSON trace instead of Markdown")
    p_exp.set_defaults(func=cmd_explain)

    # score-dimension (manual/custom rubric scores stored in paper_dimensions)
    p_dim = sub.add_parser("score-dimension", help="Save a custom multi-dimension score into paper_dimensions (manual > auto)")
    p_dim.add_argument("--db", required=True)
    p_dim.add_argument("--paper-id", required=True)
    p_dim.add_argument("--framework", default="custom_rubric", help="Rubric/framework identifier (e.g. paperlens_6d or custom_12d)")
    p_dim.add_argument("--dim-key", required=True, help="Dimension key (e.g. empirical_validation)")
    p_dim.add_argument("--dim-label", default="", help="Human-readable label for radar chart")
    p_dim.add_argument("--score", type=float, required=True)
    p_dim.add_argument("--max-score", type=float, default=5.0)
    p_dim.add_argument("--rationale", default="")
    p_dim.set_defaults(func=cmd_score_dimension)

    # export-dimensions-template (Excel/Notion/Feishu team review CSV export)
    p_edt = sub.add_parser("export-dimensions-template", help="Export UTF-8 BOM CSV spreadsheet for team multi-dimension scoring")
    p_edt.add_argument("--db", required=True)
    p_edt.add_argument("--framework", default="paperlens_6d", help="Framework ID to export")
    p_edt.add_argument("--profile", default=None, help="Optional domain profile filter")
    p_edt.add_argument("--limit", type=int, default=None, help="Optional max papers to include")
    p_edt.add_argument("--blank", action="store_true", help="Leave score/rationale cells blank for blind human scoring")
    p_edt.add_argument("--out", "-o", required=True, help="Output CSV path")
    p_edt.set_defaults(func=cmd_export_dimensions_template)

    # import-dimensions (batch import human-reviewed CSV scores with source_layer='manual')
    p_idt = sub.add_parser("import-dimensions", help="Batch-import human-reviewed CSV scores into paper_dimensions (manual > auto)")
    p_idt.add_argument("--db", required=True)
    p_idt.add_argument("--file", required=True, help="Input CSV file (paper_id,dim_key,dim_label,score,max_score,rationale,reviewer)")
    p_idt.add_argument("--framework", default="paperlens_6d", help="Target framework ID")
    p_idt.set_defaults(func=cmd_import_dimensions)

    # search
    p_s = sub.add_parser("search", help="Hybrid FTS5 BM25 + faceted search")
    p_s.add_argument("--db", required=True, help="Path to SQLite database")
    p_s.add_argument("query", nargs="?", default="", help="Search query (FTS5 / natural text)")
    p_s.add_argument("--profile", choices=sorted(PROFILES), default=None)
    p_s.add_argument("--journal", "-j", default=None)
    p_s.add_argument("--domain", "-d", default=None)
    p_s.add_argument("--method", "-m", default=None)
    p_s.add_argument("--year-min", type=int, default=None)
    p_s.add_argument("--year-max", type=int, default=None)
    p_s.add_argument("--tier-min", type=int, default=None)
    p_s.add_argument("--tier-max", type=int, default=None)
    p_s.add_argument("--fulltext", action="store_true")
    p_s.add_argument("--code-only", action="store_true")
    p_s.add_argument("--limit", "-n", type=int, default=15)
    p_s.add_argument("--json", action="store_true")
    p_s.set_defaults(func=cmd_search)

    # discover (L3 structural method-transfer, 5-level research gaps, frontier spillovers, evidence-chain & backtesting)
    p_dis = sub.add_parser(
        "discover",
        help="L3 cross-disciplinary structural method-transfer, 5-level research gaps, evidence-chain radar & historical backtest",
    )
    p_dis.add_argument("--db", required=True, help="Path to SQLite database")
    p_dis.add_argument("query", nargs="?", default="", help="Optional research question or problem description (EN or ZH)")
    p_dis.add_argument("--manuscript", default=None, help="Optional local manuscript (.md/.txt) to extract structural problem motifs from")
    p_dis.add_argument("--target-profile", default=None, help="Target domain profile ID (auto-routed if omitted)")
    p_dis.add_argument("--profiles-config", default=None, help="Optional JSON file extending routing hints or custom profiles")
    p_dis.add_argument("--exclude-profiles", default="", help="Comma-separated source profile IDs to exclude")
    p_dis.add_argument("--top-k", type=int, default=8, help="Maximum transfer cards / gap rows per section")
    p_dis.add_argument("--max-candidates", type=int, default=2500, help="Bounded candidate shortlist size (keeps 100k-500k+ corpora fast & low-RAM)")
    p_dis.add_argument("--pure-analogies-only", action="store_true", help="Return only pure structural analogies (high motif overlap, low surface jargon overlap)")
    p_dis.add_argument("--as-of-year", type=int, default=None, help="Publication-cutoff temporal filter (year <= cutoff, disables citations & post-hoc overrides)")
    p_dis.add_argument("--backtest", action="store_true", help="Run reproducible historical backtest predicting post-cutoff cross-disciplinary adoption")
    p_dis.add_argument("--horizon-years", type=int, default=5, help="Future evaluation window length for --backtest (default: 5 years)")
    p_dis.add_argument("--random-trials", type=int, default=300, help="Randomization trials for --backtest baseline")
    p_dis.add_argument("--seed", type=int, default=42, help="Deterministic RNG seed for --backtest")
    p_dis.add_argument("--rebuild-motifs", action="store_true", help="Build/refresh `discovery_motifs` postings index before running")
    p_dis.add_argument("--lang", choices=("en", "zh"), default="zh", help="Output language (zh or en)")
    p_dis.add_argument("--json", action="store_true", help="Emit structured JSON instead of Markdown")
    p_dis.add_argument("--out", "-o", default=None, help="Optional output file path (.md or .json)")
    p_dis.set_defaults(func=cmd_discover)

    # report
    p_r = sub.add_parser("report", help="Generate cross-domain analytics, trends & gap report")
    p_r.add_argument("--db", required=True)
    p_r.add_argument("--profile", choices=sorted(PROFILES), default=None)
    p_r.add_argument("--journal", default=None)
    p_r.add_argument("--out-dir", default=None, help="Write JSON + Markdown report to directory")
    p_r.add_argument("--prefix", default="corpus_analytics")
    p_r.set_defaults(func=cmd_report)

    # benchmark
    p_b = sub.add_parser("benchmark", help="Benchmark a local manuscript against published venue baselines")
    p_b.add_argument("--db", required=True)
    p_b.add_argument("manuscript", help="Path to local Markdown/text manuscript")
    p_b.add_argument("--journal", "-j", default="", help="Target journal name")
    p_b.add_argument("--profile", choices=sorted(PROFILES), default=None)
    p_b.add_argument("--supplement", default=None, help="Optional supplementary file for desk checks")
    p_b.add_argument("--top-k", type=int, default=10)
    p_b.add_argument("--out", "-o", default=None, help="Output Markdown report path")
    p_b.set_defaults(func=cmd_benchmark)

    # doctor
    p_doc = sub.add_parser("doctor", help="Audit SQLite integrity, fulltext paths, duplicates & coverage")
    p_doc.add_argument("--db", required=True)
    p_doc.set_defaults(func=cmd_doctor)

    # export
    p_ex = sub.add_parser("export", help="Export public bibliographic + v2 analysis records to CSV/JSON")
    p_ex.add_argument("--db", required=True)
    p_ex.add_argument("--out", "-o", required=True)
    p_ex.add_argument("--format", choices=("csv", "json"), default="csv")
    p_ex.add_argument("--profile", choices=sorted(PROFILES), default=None)
    p_ex.add_argument("--journal", default=None)
    p_ex.add_argument("--fulltext", action="store_true")
    p_ex.set_defaults(func=cmd_export)

    # override
    p_ov = sub.add_parser("override", help="Save a manual label override (always takes precedence over auto)")
    p_ov.add_argument("--db", required=True)
    p_ov.add_argument("--paper-id", required=True)
    p_ov.add_argument("--field", required=True, choices=("method_primary", "validation_tier", "validation_label", "primary_outcome", "claim_calibration"))
    p_ov.add_argument("--value", required=True)
    p_ov.add_argument("--note", default="")
    p_ov.set_defaults(func=cmd_override)

    # cite (BibTeX / RIS / PRISMA Evidence Matrix)
    p_ci = sub.add_parser("cite", help="Export filtered studies as BibTeX, RIS, CSV, or PRISMA Evidence Matrix")
    p_ci.add_argument("--db", required=True)
    p_ci.add_argument("query", nargs="?", default="", help="Optional FTS5 / keyword filter")
    p_ci.add_argument("--format", choices=("bib", "ris", "matrix", "csv"), default="bib")
    p_ci.add_argument("--out", "-o", required=True)
    p_ci.add_argument("--profile", choices=sorted(PROFILES), default=None)
    p_ci.add_argument("--journal", "-j", default=None)
    p_ci.add_argument("--domain", "-d", default=None)
    p_ci.add_argument("--year-min", type=int, default=None)
    p_ci.add_argument("--year-max", type=int, default=None)
    p_ci.add_argument("--tier-min", type=int, default=None)
    p_ci.add_argument("--tier-max", type=int, default=None)
    p_ci.add_argument("--fulltext", action="store_true")
    p_ci.add_argument("--code-only", action="store_true")
    p_ci.add_argument("--limit", "-n", type=int, default=50)
    p_ci.set_defaults(func=cmd_cite)

    # dashboard (offline zero-CDN interactive HTML observatory)
    p_dash = sub.add_parser("dashboard", help="Build a standalone offline HTML interactive research observatory (en / zh)")
    p_dash.add_argument("--db", required=True)
    p_dash.add_argument("--out", "-o", required=True, help="Output HTML file path")
    p_dash.add_argument("--lang", choices=("en", "zh"), default="en", help="Interface language (en or zh)")
    p_dash.add_argument("--title", default=None, help="Custom dashboard page title")
    p_dash.add_argument("--max-rows", type=int, default=1200)
    p_dash.set_defaults(func=cmd_dashboard)

    # evaluate (gold-standard validation with Cohen's kappa, weighted kappa & macro-F1)
    p_ev = sub.add_parser("evaluate", help="Evaluate automated labels against a human-annotated gold set (JSONL/CSV)")
    p_ev.add_argument("--db", required=True)
    p_ev.add_argument("--gold", required=True, help="Path to gold-standard annotations (.jsonl, .json, or .csv)")
    p_ev.add_argument("--out", "-o", default=None, help="Optional Markdown output path")
    p_ev.add_argument("--json", action="store_true")
    p_ev.set_defaults(func=cmd_evaluate)

    # make-sample
    p_ms = sub.add_parser("make-sample", help="Build a sanitized, copyright-safe demo SQLite DB for GitHub")
    p_ms.add_argument("--source-db", required=True)
    p_ms.add_argument("--target-db", required=True)
    p_ms.add_argument("--per-profile", type=int, default=30)
    p_ms.add_argument("--pin-gold", default=None, help="Optional gold JSONL file whose paper_ids are guaranteed to be included")
    p_ms.set_defaults(func=cmd_make_sample)

    return ap


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
