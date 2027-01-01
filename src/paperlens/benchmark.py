"""Domain-agnostic manuscript benchmarking against empirical venue baselines.

Evaluates any local Markdown/text manuscript against real published papers in a target
journal or domain profile using:
  1. Section-aware analysis with the matching domain profile
  2. TF-IDF cosine comparator retrieval (top similar published papers in target venue & cross-venue)
  3. Objective empirical tolerance checks (e.g., validation tier distribution, open-code rate,
     admitted limitations in published fulltexts of the target venue)
  4. Automated pre-submission desk checks (non-ASCII/private path leaks, code availability phrasing)
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from .analyzer import analyze_paper
from .analytics import summarize_subset
from .profiles import PROFILES, route_profile
from .retrieval import TfidfMatcher
from .schema import has_table, now_iso

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
ABS_PATH_RE = re.compile(r"(?:[A-Za-z]:\\Users\\|/Users/|/home/|C:\\Users\\)", re.I)


def _extract_title_abstract(md_text: str, fallback_title: str) -> tuple[str, str]:
    title = fallback_title
    for line in md_text.splitlines():
        s = line.strip()
        if s.startswith("# "):
            title = s[2:].strip()
            break
    m = re.search(
        r"(?is)##\s*abstract\s*\n+(.+?)(?=\n##\s+|\n---|\Z)",
        md_text,
    )
    abstract = re.sub(r"\s+", " ", m.group(1)).strip()[:3000] if m else md_text[:1500]
    return title, abstract


def _run_desk_checks(main_text: str, supp_text: str | None = None) -> dict[str, Any]:
    cjk_main = len(CJK_RE.findall(main_text))
    cjk_supp = len(CJK_RE.findall(supp_text or ""))
    path_leaks = ABS_PATH_RE.findall(main_text + "\n" + (supp_text or ""))
    return {
        "has_upon_reasonable_request": bool(re.search(r"upon\s+(?:reasonable\s+)?request", main_text, re.I)),
        "has_public_repo_url": bool(re.search(r"https?://(?:github\.com|gitlab\.com|zenodo\.org|osf\.io)/", main_text, re.I)),
        "has_ai_declaration": bool(re.search(r"generative\s+ai|ai[- ]assisted\s+technolog|large language model", main_text, re.I)),
        "cjk_chars_in_main": cjk_main,
        "cjk_chars_in_supp": cjk_supp,
        "local_path_leak_count": len(path_leaks),
    }


def benchmark_manuscript(
    conn: sqlite3.Connection,
    manuscript_path: str | Path,
    *,
    target_journal: str = "",
    profile_override: str | None = None,
    supplement_path: str | Path | None = None,
    top_k: int = 10,
) -> dict[str, Any]:
    ms_path = Path(manuscript_path).resolve()
    main_text = ms_path.read_text(encoding="utf-8", errors="replace")
    supp_text = (
        Path(supplement_path).resolve().read_text(encoding="utf-8", errors="replace")
        if supplement_path and Path(supplement_path).exists()
        else None
    )

    title, abstract = _extract_title_abstract(main_text, ms_path.stem)
    fake_row = {
        "paper_id": f"manuscript:{ms_path.stem}",
        "title": title,
        "abstract": abstract,
        "journal": target_journal,
        "journal_group": target_journal,
        "domain_tag": "",
        "fulltext_source": "local_markdown",
        "fulltext_path": str(ms_path),
        "fulltext_chars": len(main_text),
        "cited_by_count": 0,
        "year": None,
    }

    prof = (
        PROFILES[profile_override]
        if profile_override and profile_override in PROFILES
        else route_profile("", target_journal, target_journal, title, abstract)
    )
    analysis = analyze_paper(fake_row, ms_path.parent, profile_override=prof.profile_id)
    desk = _run_desk_checks(main_text, supp_text)

    # Load candidate published papers from DB
    use_v2 = has_table(conn, "paper_analyses") and conn.execute("SELECT COUNT(*) FROM paper_analyses").fetchone()[0] > 0
    if use_v2:
        rows = conn.execute(
            """SELECT p.paper_id, p.doi, p.title, p.year, p.journal, p.journal_group,
                      p.abstract, p.cited_by_count, p.fulltext_source, p.fulltext_chars,
                      pa.profile_id, pa.evidence_scope, pa.method_primary, pa.validation_tier,
                      pa.validation_label, pa.primary_outcome, pa.open_science_tier,
                      pa.code_repo_detected, pa.limitations_json, pa.claim_calibration, pa.confidence
               FROM papers p JOIN paper_analyses pa ON p.paper_id = pa.paper_id"""
        ).fetchall()
    else:
        rows = conn.execute(
            """SELECT p.paper_id, p.doi, p.title, p.year, p.journal, p.journal_group,
                      p.abstract, p.cited_by_count, p.fulltext_source, p.fulltext_chars,
                      'legacy_12d' AS profile_id, d.distill_source AS evidence_scope,
                      d.method_family AS method_primary, d.vv_level AS validation_tier,
                      CAST(d.vv_level AS TEXT) AS validation_label, d.safety_endpoint AS primary_outcome,
                      d.open_science_status AS open_science_tier, d.code_repo_mentioned AS code_repo_detected,
                      '[]' AS limitations_json, d.claim_tone AS claim_calibration, 0.5 AS confidence
               FROM papers p JOIN distillations d ON p.paper_id = d.paper_id"""
        ).fetchall()

    all_dicts = [dict(r) for r in rows]
    by_id = {d["paper_id"]: d for d in all_dicts}

    # Build TF-IDF index across all papers (title + abstract + method + outcome)
    docs = [
        (
            d["paper_id"],
            f"{d['title'] or ''} {d['abstract'] or ''} {d['method_primary'] or ''} {d['primary_outcome'] or ''}",
        )
        for d in all_dicts
    ]
    matcher = TfidfMatcher(docs)
    ms_query_text = f"{title} {abstract} {analysis.method_primary} {analysis.primary_outcome} {main_text[:6000]}"
    overall_hits = matcher.query(ms_query_text, top_k=top_k)

    target_matches: list[dict[str, Any]] = []
    target_subset: list[dict[str, Any]] = []
    if target_journal.strip():
        tj = target_journal.strip().lower()
        target_subset = [
            d for d in all_dicts
            if tj in (d["journal"] or "").lower() or tj in (d["journal_group"] or "").lower()
        ]
        target_ids = {d["paper_id"] for d in target_subset}
        # Score target venue specifically
        target_docs = [(pid, txt) for pid, txt in docs if pid in target_ids]
        if target_docs:
            t_matcher = TfidfMatcher(target_docs)
            for pid, sim in t_matcher.query(ms_query_text, top_k=top_k):
                rec = dict(by_id[pid])
                rec["similarity"] = sim
                target_matches.append(rec)

    profile_subset = [d for d in all_dicts if d["profile_id"] == prof.profile_id]
    overall_comparators = []
    for pid, sim in overall_hits:
        rec = dict(by_id[pid])
        rec["similarity"] = sim
        overall_comparators.append(rec)

    return {
        "generated_at": now_iso(),
        "manuscript": {
            "path": str(ms_path),
            "title": title,
            "profile_id": prof.profile_id,
            "profile_name": prof.display_name,
            "method_primary": analysis.method_primary,
            "method_tags": analysis.method_tags,
            "validation_tier": analysis.validation_tier,
            "validation_label": analysis.validation_label,
            "primary_outcome": analysis.primary_outcome,
            "theoretical_lens": analysis.theoretical_lens,
            "causal_or_design": analysis.causal_or_design,
            "sensitivity_rigor": analysis.sensitivity_rigor,
            "open_science_tier": analysis.open_science_tier,
            "limitations": analysis.limitations,
            "claim_calibration": analysis.claim_calibration,
            "confidence": analysis.confidence,
            "desk_checks": desk,
        },
        "target_journal": target_journal or None,
        "target_venue_baseline": summarize_subset(target_subset) if target_subset else None,
        "profile_baseline": summarize_subset(profile_subset) if profile_subset else None,
        "target_venue_comparators": target_matches,
        "cross_corpus_comparators": overall_comparators,
    }


def render_benchmark_markdown(result: dict[str, Any]) -> str:
    ms = result["manuscript"]
    dc = ms["desk_checks"]
    lines = [
        f"# PaperLens Manuscript Benchmark Report — {ms['title']}",
        "",
        f"- **Generated at**: `{result['generated_at']}`",
        f"- **Domain profile**: {ms['profile_name']} (`{ms['profile_id']}`)",
        f"- **Target venue**: `{result['target_journal'] or 'Cross-corpus'}`",
        "",
        "## 1. Manuscript Methodological Fingerprint",
        "",
        f"- **Primary Method**: {ms['method_primary']} (tags: `{', '.join(ms['method_tags'])}`)",
        f"- **Validation Tier**: `{ms['validation_label']}`",
        f"- **Primary Outcome**: {ms['primary_outcome']}",
        f"- **Theoretical Lens**: {ms['theoretical_lens']}",
        f"- **Design / Causal Structure**: {ms['causal_or_design']}",
        f"- **Sensitivity / Rigor**: {ms['sensitivity_rigor']}",
        f"- **Open Science Status**: {ms['open_science_tier']}",
        f"- **Claim Calibration**: {ms['claim_calibration']}",
        f"- **Admitted Limitations**: `{', '.join(ms['limitations']) or 'none detected'}`",
        "",
        "## 2. Pre-Submission Desk Checks",
        "",
        f"- Public repository URL present: `{dc['has_public_repo_url']}`",
        f"- Contains `upon reasonable request`: `{dc['has_upon_reasonable_request']}`",
        f"- AI usage declaration detected: `{dc['has_ai_declaration']}`",
        f"- Non-ASCII CJK chars in main / supplement: `{dc['cjk_chars_in_main']}` / `{dc['cjk_chars_in_supp']}`",
        f"- Local absolute file-path leaks: `{dc['local_path_leak_count']}`",
    ]

    if result["target_venue_baseline"]:
        tb = result["target_venue_baseline"]
        lines += [
            "",
            f"## 3. Target Venue Empirical Baseline (`{result['target_journal']}`)",
            "",
            f"- Sample size: **{tb['n_total']}** papers (**{tb['n_fulltext']}** full-text)",
            f"- Validation tier distribution: `{tb['validation_tier_dist']}` (Tier <= L2: **{tb['validation_le2_pct']}%**, Tier >= L3: **{tb['validation_ge3_pct']}%**)",
            f"- Full-text public code/data repo rate: **{tb['fulltext_code_repo_pct']}%**",
            f"- Top admitted limitations in published fulltexts: `{tb['fulltext_top_limitations']}`",
        ]

    def _append_table(heading: str, items: list[dict[str, Any]]) -> None:
        if not items:
            return
        lines.extend([
            "",
            f"## {heading}",
            "",
            "| Cosine | Year | Venue | Tier | Method | FT | Title & DOI |",
            "|---:|---:|---|---:|---|---|---|",
        ])
        for r in items:
            doi = f"https://doi.org/{r['doi']}" if r.get("doi") else "—"
            ft = "Yes" if r.get("evidence_scope") == "fulltext" else "No"
            t = (r.get("title") or "").replace("|", "/")[:80]
            lines.append(
                f"| {r['similarity']:.3f} | {r.get('year') or ''} | {(r.get('journal') or '')[:32]} | "
                f"L{r.get('validation_tier') or 0} | {(r.get('method_primary') or '')[:34]} | {ft} | {t} (`{doi}`) |"
            )

    _append_table("4. Closest Published Comparators in Target Venue", result["target_venue_comparators"])
    _append_table("5. Closest Published Comparators Across Full Corpus", result["cross_corpus_comparators"])

    return "\n".join(lines) + "\n"
