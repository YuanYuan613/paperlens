"""Cross-Disciplinary Research Gap, L3 Structural Method-Transfer, Frontier Spillover & Evidence-Chain Engine.

Designed for both small personal Zotero libraries (10-500 papers) and massive SQLite
corpora (100,000-500,000+ papers) with strictly zero third-party dependencies:
  - Pillar 1: Structural Research Gaps & 5-level Epistemic Gap Grading (SQL GROUP BY pushdown)
  - Pillar 2: L3 Structural Mechanism Method-Transfer & L4 Feasibility Guardrails (Dual-channel bounded shortlist)
  - Pillar 3: Cross-Disciplinary Emerging Frontier Spillovers (Exact Fisher / Wilson statistical tests)
  - Pillar 4: Evidence-Chain & Reproducibility Self-Check Radar + High-Rigor Benchmark Exemplars
  - Reproducible Publication-Cutoff Historical Backtesting (`as_of_year` + `backtest_discovery`)
"""
from __future__ import annotations

import json
import math
import random
import re
import sqlite3
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Sequence

from .motifs import (
    MOTIF_BY_KEY,
    MOTIF_REGISTRY_VERSION,
    assess_transfer_feasibility,
    canonicalize_method,
    extract_structural_motifs,
    rebuild_discovery_motifs,
)
from .profiles import PROFILES, route_profile
from .retrieval import TfidfMatcher, sanitize_fts_query, tokenize
from .schema import get_fts_tokenizer, has_table, now_iso
from .stats import fisher_exact_2x2, two_proportion_z_test, wilson_ci

UNSPECIFIED_TOKENS = {
    "", "unspecified", "other", "general", "none", "n/a", "unknown",
    "review / perspective / synthesis", "review / perspective", "review / tutorial / monograph",
    "empirical / modeling study", "computational / ai methodology",
    "mathematical / statistical formulation", "clinical / biomedical study",
    "empirical / theoretical economics study",
}

GAP_GRADES: dict[str, tuple[str, str]] = {
    "well_studied": ("Well-Studied", "已有充分研究"),
    "emerging_exploration": ("Early Exploration", "已有少量探索"),
    "adjacent_only": ("Adjacent-Domain Precedent Only", "仅存在相邻领域研究"),
    "unobserved_in_corpus": ("Unobserved in Current Corpus", "当前检索范围内尚未发现直接研究"),
    "insufficient_evidence": ("Insufficient Evidence to Judge", "证据不足，无法判断"),
}

GAP_PRIORITY = {
    "adjacent_only": 0,
    "emerging_exploration": 1,
    "unobserved_in_corpus": 2,
    "insufficient_evidence": 3,
    "well_studied": 4,
}

FEASIBILITY_PRIORITY = {
    "plausible": 0,
    "conditional": 1,
    "needs_domain_review": 2,
    "blocked_as_stated": 3,
}


def _is_unspecified(val: str | None) -> bool:
    s = (val or "").strip().lower()
    return (not s) or s in UNSPECIFIED_TOKENS or s.startswith("unspecified")


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        val = json.loads(raw)
        if isinstance(val, list):
            return [str(x) for x in val if x]
    except Exception:
        pass
    return []


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        val = json.loads(raw)
        if isinstance(val, dict):
            return val
    except Exception:
        pass
    return {}


def _temporal_clause(as_of_year: int | None, alias: str = "p") -> tuple[str, list[Any]]:
    if as_of_year is None:
        return "", []
    return f" AND {alias}.year IS NOT NULL AND {alias}.year BETWEEN 1900 AND ? ", [int(as_of_year)]


def _canonical_concept(row: sqlite3.Row | dict[str, Any]) -> tuple[str, str] | None:
    """Unified canonical method resolver shared across target counts, transfer cards, gaps, and backtests."""
    primary = row["method_primary"]
    if _is_unspecified(primary):
        return None
    tags = _parse_json_list(row["method_tags_json"]) if "method_tags_json" in row.keys() else []
    title = (row["title"] or "") if "title" in row.keys() else ""
    return canonicalize_method(primary, tags, title)


def _prepare_query_text(query: str = "", manuscript_path: str | Path | None = None) -> tuple[str, bool]:
    query_text = (query or "").strip()
    has_user_input = bool(query_text)
    if manuscript_path:
        mp = Path(manuscript_path)
        if mp.is_file():
            snippet = mp.read_text(encoding="utf-8", errors="replace")[:15_000].strip()
            if snippet:
                query_text = (query_text + "\n" + snippet).strip()
                has_user_input = True
    return query_text, has_user_input


def _resolve_target_profile(
    conn: sqlite3.Connection,
    *,
    target_profile: str | None = None,
    query_text: str = "",
    as_of_year: int | None = None,
) -> str:
    """Deterministically resolve the target domain profile from explicit arg, query text, or eligible corpus."""
    tp = (target_profile or "").strip()
    if tp and tp.lower() != "auto":
        return tp
    if query_text.strip():
        routed_prof = route_profile(
            domain_tag=None,
            journal_group=None,
            journal=None,
            title=query_text[:300],
            abstract=query_text[:2500],
        )
        return routed_prof.profile_id
    cte, base_params = _base_joined_cte(conn, as_of_year)
    top_p = conn.execute(
        f"{cte} SELECT profile_id, COUNT(*) AS n FROM eff GROUP BY profile_id ORDER BY n DESC, profile_id ASC LIMIT 1",
        base_params,
    ).fetchone()
    return top_p["profile_id"] if top_p else "interdisciplinary_science"


def _base_joined_cte(conn: sqlite3.Connection, as_of_year: int | None = None) -> tuple[str, list[Any]]:
    """Build a SQLite CTE exposing one deterministic canonical analysis per paper with temporal cutoff.

    When `as_of_year` is set (historical publication-cutoff mode):
      - Excludes modern `manual_overrides` rows.
      - Restores pre-override automatic fields from `paper_analysis_auto_values` whenever overrides were
        materialized into `paper_analyses` by `run_batch_analysis()`, guaranteeing invariance across re-analysis.
      - Deduplicates multi-profile `paper_analyses` deterministically to one canonical row per paper.
    """
    use_v2 = has_table(conn, "paper_analyses")
    has_auto_sidecar = has_table(conn, "paper_analysis_auto_values")
    # Skip expensive 5x manual_overrides LEFT JOIN when manual_overrides table is empty (typical 100k+ bulk DBs)
    has_ov = False
    if has_table(conn, "manual_overrides") and (as_of_year is None):
        try:
            has_ov = conn.execute("SELECT 1 FROM manual_overrides LIMIT 1").fetchone() is not None
        except sqlite3.OperationalError:
            has_ov = False
    use_ov = has_ov
    t_sql, t_params = _temporal_clause(as_of_year, "p")

    if use_v2:
        # Fast-path check: avoid window-function overhead on 200k+ single-profile DBs unless multi-profile rows exist
        has_multi = False
        try:
            has_multi = (
                conn.execute(
                    "SELECT 1 FROM paper_analyses GROUP BY paper_id HAVING COUNT(*) > 1 LIMIT 1"
                ).fetchone()
                is not None
            )
        except sqlite3.OperationalError:
            has_multi = False

        pa_source = (
            """(
                SELECT * FROM (
                    SELECT pa.*,
                           ROW_NUMBER() OVER (
                               PARTITION BY pa.paper_id
                               ORDER BY CASE WHEN pa.source_layer = 'auto' THEN 0 ELSE 1 END ASC,
                                        pa.analyzed_at DESC,
                                        pa.profile_id ASC
                           ) AS _rn
                    FROM paper_analyses pa
                ) WHERE _rn = 1
            )"""
            if has_multi
            else "paper_analyses"
        )

        if use_ov:
            cte = f"""
            WITH eff AS (
                SELECT
                    p.paper_id, p.doi, p.title, p.authors, p.year, p.journal,
                    p.journal_group, p.domain_tag, p.subtopic_tag,
                    COALESCE(p.cited_by_count, 0) AS cited_by_count,
                    p.abstract, p.fulltext_source, p.fulltext_chars,
                    pa.profile_id,
                    pa.evidence_scope,
                    COALESCE(ov_m.field_value, pa.method_primary, 'Unspecified') AS method_primary,
                    pa.method_tags_json,
                    COALESCE(CAST(ov_t.field_value AS INTEGER), pa.validation_tier, 0) AS validation_tier,
                    COALESCE(ov_l.field_value, pa.validation_label, '') AS validation_label,
                    COALESCE(ov_o.field_value, pa.primary_outcome, 'Unspecified') AS primary_outcome,
                    pa.sensitivity_rigor,
                    pa.open_science_tier,
                    COALESCE(pa.code_repo_detected, 0) AS code_repo_detected,
                    pa.limitations_json,
                    COALESCE(ov_c.field_value, pa.claim_calibration, 'Balanced') AS claim_calibration,
                    pa.evidence_snippets_json,
                    COALESCE(pa.confidence, 0.0) AS confidence
                FROM papers p
                JOIN {pa_source} pa ON p.paper_id = pa.paper_id
                LEFT JOIN manual_overrides ov_m ON ov_m.paper_id = p.paper_id AND ov_m.field_name = 'method_primary'
                LEFT JOIN manual_overrides ov_t ON ov_t.paper_id = p.paper_id AND ov_t.field_name = 'validation_tier'
                LEFT JOIN manual_overrides ov_l ON ov_l.paper_id = p.paper_id AND ov_l.field_name = 'validation_label'
                LEFT JOIN manual_overrides ov_o ON ov_o.paper_id = p.paper_id AND ov_o.field_name = 'primary_outcome'
                LEFT JOIN manual_overrides ov_c ON ov_c.paper_id = p.paper_id AND ov_c.field_name = 'claim_calibration'
                WHERE 1=1 {t_sql}
            )
            """
        elif as_of_year is not None and has_auto_sidecar:
            # Publication-cutoff mode: restore pre-override automatic values even if overrides were materialized!
            cte = f"""
            WITH eff AS (
                SELECT
                    p.paper_id, p.doi, p.title, p.authors, p.year, p.journal,
                    p.journal_group, p.domain_tag, p.subtopic_tag,
                    COALESCE(p.cited_by_count, 0) AS cited_by_count,
                    p.abstract, p.fulltext_source, p.fulltext_chars,
                    pa.profile_id,
                    pa.evidence_scope,
                    COALESCE(
                        CASE WHEN pa.source_layer = 'manual_override' AND av.paper_id IS NOT NULL
                             THEN av.method_primary ELSE pa.method_primary END,
                        'Unspecified'
                    ) AS method_primary,
                    pa.method_tags_json,
                    COALESCE(
                        CASE WHEN pa.source_layer = 'manual_override' AND av.paper_id IS NOT NULL
                             THEN av.validation_tier ELSE pa.validation_tier END,
                        0
                    ) AS validation_tier,
                    COALESCE(
                        CASE WHEN pa.source_layer = 'manual_override' AND av.paper_id IS NOT NULL
                             THEN av.validation_label ELSE pa.validation_label END,
                        ''
                    ) AS validation_label,
                    COALESCE(
                        CASE WHEN pa.source_layer = 'manual_override' AND av.paper_id IS NOT NULL
                             THEN av.primary_outcome ELSE pa.primary_outcome END,
                        'Unspecified'
                    ) AS primary_outcome,
                    pa.sensitivity_rigor,
                    pa.open_science_tier,
                    COALESCE(pa.code_repo_detected, 0) AS code_repo_detected,
                    pa.limitations_json,
                    COALESCE(
                        CASE WHEN pa.source_layer = 'manual_override' AND av.paper_id IS NOT NULL
                             THEN av.claim_calibration ELSE pa.claim_calibration END,
                        'Balanced'
                    ) AS claim_calibration,
                    pa.evidence_snippets_json,
                    COALESCE(pa.confidence, 0.0) AS confidence
                FROM papers p
                JOIN {pa_source} pa ON p.paper_id = pa.paper_id
                LEFT JOIN paper_analysis_auto_values av
                  ON av.paper_id = pa.paper_id AND av.profile_id = pa.profile_id
                WHERE 1=1 {t_sql}
            )
            """
        else:
            cte = f"""
            WITH eff AS (
                SELECT
                    p.paper_id, p.doi, p.title, p.authors, p.year, p.journal,
                    p.journal_group, p.domain_tag, p.subtopic_tag,
                    COALESCE(p.cited_by_count, 0) AS cited_by_count,
                    p.abstract, p.fulltext_source, p.fulltext_chars,
                    pa.profile_id,
                    pa.evidence_scope,
                    COALESCE(pa.method_primary, 'Unspecified') AS method_primary,
                    pa.method_tags_json,
                    COALESCE(pa.validation_tier, 0) AS validation_tier,
                    COALESCE(pa.validation_label, '') AS validation_label,
                    COALESCE(pa.primary_outcome, 'Unspecified') AS primary_outcome,
                    pa.sensitivity_rigor,
                    pa.open_science_tier,
                    COALESCE(pa.code_repo_detected, 0) AS code_repo_detected,
                    pa.limitations_json,
                    COALESCE(pa.claim_calibration, 'Balanced') AS claim_calibration,
                    pa.evidence_snippets_json,
                    COALESCE(pa.confidence, 0.0) AS confidence
                FROM papers p
                JOIN {pa_source} pa ON p.paper_id = pa.paper_id
                WHERE 1=1 {t_sql}
            )
            """
    else:
        cte = f"""
        WITH eff AS (
            SELECT
                p.paper_id, p.doi, p.title, p.authors, p.year, p.journal,
                p.journal_group, p.domain_tag, p.subtopic_tag,
                COALESCE(p.cited_by_count, 0) AS cited_by_count,
                p.abstract, p.fulltext_source, p.fulltext_chars,
                COALESCE(NULLIF(p.domain_tag, ''), 'interdisciplinary_science') AS profile_id,
                CASE WHEN p.fulltext_source IS NOT NULL AND p.fulltext_source != 'none' THEN 'fulltext'
                     WHEN p.abstract IS NOT NULL AND length(trim(p.abstract)) > 0 THEN 'abstract'
                     ELSE 'metadata' END AS evidence_scope,
                COALESCE(d.method_family, 'Unspecified') AS method_primary,
                '[]' AS method_tags_json,
                COALESCE(d.vv_level, 0) AS validation_tier,
                '' AS validation_label,
                COALESCE(d.safety_endpoint, 'Unspecified') AS primary_outcome,
                COALESCE(d.sensitivity_analysis, 'None') AS sensitivity_rigor,
                COALESCE(d.open_science_status, 'None') AS open_science_tier,
                COALESCE(d.code_repo_mentioned, 0) AS code_repo_detected,
                '[]' AS limitations_json,
                COALESCE(d.claim_tone, 'Balanced') AS claim_calibration,
                '{{}}' AS evidence_snippets_json,
                0.5 AS confidence
            FROM papers p
            LEFT JOIN distillations d ON p.paper_id = d.paper_id
            WHERE 1=1 {t_sql}
        )
        """
    return cte, t_params


def grade_gap(
    *,
    direct_n: int,
    adjacent_n: int | None = None,
    adjacent_total_n: int | None = None,
    adjacent_l34_n: int | None = None,
    target_n: int,
    fulltext_n: int,
    represented_years: int,
    text_coverage: float,
    detector_supported: bool = True,
    lang: str = "en",
    within_domain: bool = False,
) -> tuple[str, str]:
    """Deterministic L4 5-level epistemic gap grade and honest evidence-tiered explanation."""
    is_zh = lang == "zh"
    adj_tot = adjacent_total_n if adjacent_total_n is not None else int(adjacent_n or 0)
    adj_l34 = adjacent_l34_n if adjacent_l34_n is not None else adj_tot
    if adj_tot < 0 or adj_l34 < 0 or adj_l34 > adj_tot:
        raise ValueError(f"Invalid adjacent evidence counts: total={adj_tot}, l34={adj_l34}")

    if not detector_supported:
        return (
            "insufficient_evidence",
            "当前学科规则尚不支持可靠检测该方法概念。" if is_zh else "Method concept is not reliably detectable under current profile rules.",
        )
    if direct_n >= 10 and represented_years >= 3:
        return (
            "well_studied",
            f"目标学科跨 {represented_years} 个发表年份已有 {direct_n} 篇直接研究。"
            if is_zh
            else f"{direct_n} direct papers across {represented_years} publication years in target domain.",
        )
    if direct_n > 0:
        return (
            "emerging_exploration",
            f"目标学科已观察到 {direct_n} 篇直接研究（早期探索阶段）。"
            if is_zh
            else f"{direct_n} direct paper(s) observed in target domain (early exploration).",
        )
    if target_n < 15 or (fulltext_n < 3 and text_coverage < 0.60) or represented_years < 2:
        return (
            "insufficient_evidence",
            f"目标语料覆盖偏稀，不足以断言研究空白（target_n={target_n}, fulltext_n={fulltext_n}, years={represented_years}, text_cov={round(text_coverage*100,1)}%）。"
            if is_zh
            else f"Target coverage too sparse to assert absence (target_n={target_n}, fulltext_n={fulltext_n}, years={represented_years}, text_cov={round(text_coverage*100,1)}%).",
        )
    if within_domain:
        return (
            "unobserved_in_corpus",
            f"在目标学科 {target_n} 篇文献中尚未观察到该方法与该结局指标的直接组合。"
            if is_zh
            else f"0 direct papers combining this method and outcome across {target_n} target records.",
        )
    if adj_tot >= 2:
        if adj_l34 > 0:
            reason = (
                f"目标学科 {target_n} 篇文献中未发现直接研究；识别到 {adj_tot} 篇相邻领域文献，其中 {adj_l34} 篇达到 L3/L4 验证等级。"
                if is_zh
                else f"0 direct papers in {target_n} target records; {adj_tot} adjacent-domain papers identified ({adj_l34} at L3/L4 validation tiers)."
            )
        else:
            reason = (
                f"目标学科 {target_n} 篇文献中未发现直接研究；识别到 {adj_tot} 篇相邻领域文献，其中 0 篇达到 L3/L4 验证等级（仅概念/L0–L2 级线索，仍需实证核验）。"
                if is_zh
                else f"0 direct papers in {target_n} target records; {adj_tot} adjacent-domain papers identified, 0 at L3/L4 validation tiers (L0–L2 leads only; requires empirical verification)."
            )
        return "adjacent_only", reason
    return (
        "unobserved_in_corpus",
        f"目标学科 {target_n} 篇文献中未发现直接研究，且索引语料中相邻领域文献少于 2 篇。"
        if is_zh
        else f"0 direct papers in {target_n} target records and <2 adjacent papers in the indexed corpus.",
    )


def _format_grade(grade: str, lang: str) -> str:
    en, zh = GAP_GRADES.get(grade, (grade, grade))
    return zh if lang == "zh" else en


# ---------------------------------------------------------------------------
# Pillar 1: Structural Research Gaps & Validation-Deficit Matrix (SQL Pushdown)
# ---------------------------------------------------------------------------

def discover_research_gaps(
    conn: sqlite3.Connection,
    *,
    target_profile: str | None = None,
    as_of_year: int | None = None,
    top_k: int = 10,
    lang: str = "en",
) -> dict[str, Any]:
    """Identify under-explored (method × outcome) cells, cross-profile method gaps, and validation deficits using SQL GROUP BY."""
    cte, params = _base_joined_cte(conn, as_of_year)

    # 1. Profile coverage & distinct publication years (actual COUNT(DISTINCT year), not span!)
    yr_rows = conn.execute(
        f"""{cte}
        SELECT profile_id,
               COUNT(*) AS n,
               SUM(CASE WHEN evidence_scope = 'fulltext' THEN 1 ELSE 0 END) AS ft_n,
               SUM(CASE WHEN evidence_scope IN ('fulltext', 'abstract') THEN 1 ELSE 0 END) AS txt_n,
               SUM(CASE WHEN validation_tier >= 3 THEN 1 ELSE 0 END) AS l34_n,
               COUNT(DISTINCT CASE WHEN year BETWEEN 1900 AND 2030 THEN year END) AS years_n
        FROM eff
        GROUP BY profile_id
        """,
        params,
    ).fetchall()

    profile_stats: dict[str, dict[str, Any]] = {}
    for r in sorted(yr_rows, key=lambda x: (-int(x["n"] or 0), x["profile_id"])):
        pid = r["profile_id"]
        n = int(r["n"] or 0)
        profile_stats[pid] = {
            "n": n,
            "ft_n": int(r["ft_n"] or 0),
            "txt_cov": (int(r["txt_n"] or 0) / n) if n else 0.0,
            "l34_n": int(r["l34_n"] or 0),
            "l34_rate": (int(r["l34_n"] or 0) / n) if n else 0.0,
            "years_n": int(r["years_n"] or 0),
        }

    # 2. Cross-discipline method concept matrix using unified canonicalization (streamed for bounded RAM)
    concept_by_profile: dict[str, dict[str, dict[str, Any]]] = defaultdict(
        lambda: defaultdict(lambda: {"n": 0, "l34_n": 0, "code_n": 0, "years": set()})
    )
    concept_labels: dict[str, str] = {}
    cur_m = conn.execute(
        f"{cte} SELECT profile_id, method_primary, method_tags_json, title, validation_tier, code_repo_detected, year FROM eff",
        params,
    )
    while True:
        chunk = cur_m.fetchmany(2000)
        if not chunk:
            break
        for r in chunk:
            cc = _canonical_concept(r)
            if not cc:
                continue
            cid, clabel = cc
            concept_labels[cid] = clabel
            cell = concept_by_profile[cid][r["profile_id"]]
            cell["n"] += 1
            if int(r["validation_tier"] or 0) >= 3:
                cell["l34_n"] += 1
            if int(r["code_repo_detected"] or 0) == 1:
                cell["code_n"] += 1
            yr = r["year"]
            if yr and 1900 <= int(yr) <= 2030:
                cell["years"].add(int(yr))

    # Preserve explicitly requested target_profile even if its eligible coverage is 0 (never silently substitute another domain!)
    tp_clean = (target_profile or "").strip()
    if tp_clean and tp_clean.lower() != "auto":
        focus_profile = tp_clean
    else:
        focus_profile = next(iter(profile_stats), None)

    coverage_warning: str | None = None
    if focus_profile and focus_profile not in profile_stats:
        coverage_warning = (
            f"目标学科 `{focus_profile}` 在当前时间窗口/语料中暂无已分析文献，研究空白矩阵为空。"
            if lang == "zh"
            else f"Target profile `{focus_profile}` has 0 analyzed papers in the eligible corpus/window; target gap matrices are empty."
        )

    cross_profile_gaps: list[dict[str, Any]] = []
    if focus_profile and focus_profile in profile_stats:
        ps = profile_stats[focus_profile]
        for cid, by_prof in concept_by_profile.items():
            tgt_cell = by_prof.get(focus_profile, {"n": 0, "l34_n": 0, "code_n": 0, "years": set()})
            direct_n = tgt_cell["n"]
            direct_years = len(tgt_cell["years"]) if direct_n > 0 else ps["years_n"]
            adj_profs = [
                (pid, c["n"], c["l34_n"])
                for pid, c in by_prof.items()
                if pid != focus_profile and c["n"] >= 2
            ]
            adj_profs.sort(key=lambda x: (-x[2], -x[1], x[0]))
            adj_total = sum(x[1] for x in adj_profs)
            adj_l34 = sum(x[2] for x in adj_profs)
            if adj_total < 3:
                continue

            grade, reason = grade_gap(
                direct_n=direct_n,
                adjacent_total_n=adj_total,
                adjacent_l34_n=adj_l34,
                target_n=ps["n"],
                fulltext_n=ps["ft_n"],
                represented_years=direct_years if direct_n > 0 else ps["years_n"],
                text_coverage=ps["txt_cov"],
                lang=lang,
            )
            if grade == "well_studied":
                continue

            # Empirical Bayes opportunity score: rewards high adjacent maturity + L3/L4 validation + low target penetration
            tgt_share = direct_n / max(ps["n"], 1)
            l34_pct, l34_lo, l34_hi = wilson_ci(adj_l34, adj_total)
            opp_score = round(
                (1.0 - min(1.0, tgt_share * 10.0))
                * (1.0 + math.log1p(adj_total))
                * (0.6 + 0.4 * (l34_lo / 100.0))
                * 10.0,
                2,
            )
            cross_profile_gaps.append({
                "target_profile": focus_profile,
                "method_concept_id": cid,
                "method_label": concept_labels[cid],
                "grade": grade,
                "grade_label": _format_grade(grade, lang),
                "grade_reason": reason,
                "direct_target_n": direct_n,
                "adjacent_total_n": adj_total,
                "adjacent_l34_n": adj_l34,
                "adjacent_l34_pct": l34_pct,
                "adjacent_l34_ci95": [l34_lo, l34_hi],
                "top_source_profiles": [{"profile_id": p, "n": n, "l34_n": l34} for p, n, l34 in adj_profs[:3]],
                "opportunity_score": opp_score,
            })
        cross_profile_gaps.sort(key=lambda x: (GAP_PRIORITY.get(x["grade"], 9), -x["opportunity_score"], x["method_concept_id"]))

    # 3. Within-profile (Method × Primary Outcome) under-explored cells via SQL GROUP BY
    where_prof = "WHERE profile_id = ?" if focus_profile else ""
    mo_params = list(params) + ([focus_profile] if focus_profile else [])
    mo_rows = conn.execute(
        f"""{cte}
        SELECT method_primary, primary_outcome,
               COUNT(*) AS n,
               SUM(CASE WHEN validation_tier >= 3 THEN 1 ELSE 0 END) AS l34_n
        FROM eff
        {where_prof}
        GROUP BY method_primary, primary_outcome
        """,
        mo_params,
    ).fetchall()

    meth_totals: Counter[str] = Counter()
    out_totals: Counter[str] = Counter()
    cell_counts: dict[tuple[str, str], tuple[int, int]] = {}
    total_focus = 0
    for r in mo_rows:
        m_name = r["method_primary"]
        o_name = r["primary_outcome"]
        n = int(r["n"])
        l34 = int(r["l34_n"] or 0)
        if _is_unspecified(m_name) or _is_unspecified(o_name):
            continue
        meth_totals[m_name] += n
        out_totals[o_name] += n
        cell_counts[(m_name, o_name)] = (n, l34)
        total_focus += n

    method_outcome_gaps: list[dict[str, Any]] = []
    if total_focus >= 10 and focus_profile:
        ps = profile_stats.get(focus_profile, {"n": total_focus, "ft_n": 0, "txt_cov": 0.5, "years_n": 2})
        top_methods = [m for m, c in meth_totals.most_common(10) if c >= 3]
        top_outcomes = [o for o, c in out_totals.most_common(10) if c >= 3]
        for m in top_methods:
            for o in top_outcomes:
                obs, l34 = cell_counts.get((m, o), (0, 0))
                expected = (meth_totals[m] * out_totals[o]) / max(total_focus, 1)
                if expected < 1.5 or obs > max(2, expected * 0.45):
                    continue
                # Standardized under-exploration residual (positive = strongly under-explored)
                deficit_z = (expected - obs) / max(math.sqrt(expected), 1.0)
                grade, reason = grade_gap(
                    direct_n=obs,
                    adjacent_total_n=0,
                    adjacent_l34_n=0,
                    target_n=ps["n"],
                    fulltext_n=ps["ft_n"],
                    represented_years=ps["years_n"],
                    text_coverage=ps["txt_cov"],
                    lang=lang,
                    within_domain=True,
                )
                method_outcome_gaps.append({
                    "profile_id": focus_profile,
                    "method": m,
                    "outcome": o,
                    "observed_n": obs,
                    "expected_n": round(expected, 2),
                    "observed_l34_n": l34,
                    "under_exploration_z": round(deficit_z, 2),
                    "grade": grade,
                    "grade_label": _format_grade(grade, lang),
                    "grade_reason": reason,
                })
        method_outcome_gaps.sort(key=lambda x: (-x["under_exploration_z"], x["observed_n"], x["method"], x["outcome"]))

    # 4. Validation-Deficit Gaps: topics/methods with high volume but statistically low L3/L4 validation rate
    val_deficits: list[dict[str, Any]] = []
    if total_focus >= 10 and focus_profile and focus_profile in profile_stats:
        base_n = profile_stats[focus_profile]["n"]
        base_l34 = profile_stats[focus_profile]["l34_n"]
        base_pct, _, _ = wilson_ci(base_l34, base_n)

        out_l34_rows = conn.execute(
            f"""{cte}
            SELECT primary_outcome,
                   COUNT(*) AS n,
                   SUM(CASE WHEN validation_tier >= 3 THEN 1 ELSE 0 END) AS l34_n,
                   SUM(CASE WHEN evidence_scope = 'fulltext' THEN 1 ELSE 0 END) AS ft_n
            FROM eff
            WHERE profile_id = ?
            GROUP BY primary_outcome
            HAVING COUNT(*) >= 4
            ORDER BY n DESC
            """,
            list(params) + [focus_profile],
        ).fetchall()

        for r in out_l34_rows:
            o_name = r["primary_outcome"]
            if _is_unspecified(o_name):
                continue
            n = int(r["n"])
            l34 = int(r["l34_n"] or 0)
            pct, lo, hi = wilson_ci(l34, n)
            rest_n = max(base_n - n, 0)
            rest_l34 = max(base_l34 - l34, 0)
            if pct < base_pct and pct <= 30.0:
                fe = fisher_exact_2x2(l34, n - l34, rest_l34, max(0, rest_n - rest_l34)) if rest_n > 0 else {"p_value": 1.0}
                val_deficits.append({
                    "profile_id": focus_profile,
                    "primary_outcome": o_name,
                    "papers_n": n,
                    "fulltext_n": int(r["ft_n"] or 0),
                    "l34_n": l34,
                    "l34_pct": pct,
                    "l34_ci95": [lo, hi],
                    "profile_baseline_l34_pct": base_pct,
                    "fisher_p_value": fe["p_value"],
                    "deficit_pp": round(base_pct - pct, 1),
                })
        val_deficits.sort(key=lambda x: (-x["papers_n"] * max(0.1, (100.0 - x["l34_pct"]) / 100.0), x["l34_pct"], x["primary_outcome"]))

    return {
        "focus_profile": focus_profile,
        "coverage_warning": coverage_warning,
        "profile_coverage": profile_stats,
        "cross_profile_method_gaps": cross_profile_gaps[:top_k],
        "method_outcome_gaps": method_outcome_gaps[:top_k],
        "validation_deficit_gaps": val_deficits[:top_k],
        "epistemic_disclaimer": (
            "注：空白等级仅反映当前已入库语料与规则覆盖范围，不代表“全球首次”，确立创新性前需进行独立全面文献检索。"
            if lang == "zh"
            else "Coverage grades describe the indexed corpus and detection rules only. Global novelty requires independent, comprehensive literature verification."
        ),
    }


# ---------------------------------------------------------------------------
# Pillar 2: L3 Cross-Disciplinary Method-Transfer Engine (Dual-Channel Bounded Shortlist)
# ---------------------------------------------------------------------------

def _ensure_motifs_index_available(conn: sqlite3.Connection, as_of_year: int | None = None) -> bool:
    """Check whether precomputed `discovery_motifs` table has temporally eligible postings."""
    if not has_table(conn, "discovery_motifs"):
        return False
    try:
        if as_of_year is not None:
            row = conn.execute(
                "SELECT 1 FROM discovery_motifs WHERE year IS NOT NULL AND year BETWEEN 1900 AND ? LIMIT 1",
                (int(as_of_year),),
            ).fetchone()
        else:
            row = conn.execute("SELECT 1 FROM discovery_motifs LIMIT 1").fetchone()
        return row is not None
    except sqlite3.OperationalError:
        return False


def _shortlist_candidates(
    conn: sqlite3.Connection,
    *,
    query_text: str,
    query_motifs: dict[str, float],
    target_profile: str,
    exclude_profiles: set[str],
    as_of_year: int | None,
    max_candidates: int,
) -> tuple[list[sqlite3.Row], str, dict[str, int]]:
    """Bounded-memory 3-channel candidate retrieval (Motif postings + Lexical FTS5 + Diverse L3/L4 Anchors).

    Guarantees O(max_candidates) memory and sub-second latency even on 100k-500k+ paper databases.
    Also guarantees zero FTS5 future-DF leakage when `as_of_year` is set.
    """
    cte, base_params = _base_joined_cte(conn, as_of_year)
    excl = sorted(exclude_profiles | {target_profile})
    excl_placeholders = ",".join("?" for _ in excl)

    total_other = int(
        conn.execute(
            f"{cte} SELECT COUNT(*) FROM eff WHERE profile_id NOT IN ({excl_placeholders})",
            base_params + excl,
        ).fetchone()[0]
    )

    if total_other == 0:
        return [], "empty_cross_domain", {"motif": 0, "lexical": 0, "diverse": 0}

    # Small/medium corpora (<= max_candidates): exact scan with deterministic paper_id ordering
    if total_other <= max_candidates:
        rows = conn.execute(
            f"""{cte}
            SELECT paper_id, doi, title, authors, year, journal, profile_id,
                   evidence_scope, method_primary, method_tags_json,
                   validation_tier, validation_label, primary_outcome,
                   sensitivity_rigor, open_science_tier, code_repo_detected,
                   limitations_json, claim_calibration, cited_by_count, abstract, confidence
            FROM eff
            WHERE profile_id NOT IN ({excl_placeholders})
            ORDER BY validation_tier DESC, year DESC, paper_id ASC
            """,
            base_params + excl,
        ).fetchall()
        return rows, "exact_full_scan", {"motif": 0, "lexical": 0, "diverse": len(rows)}

    # Large corpora (> max_candidates): Dual/Tri-channel bounded shortlist
    q_motif = int(max_candidates * 0.55)
    q_lex = int(max_candidates * 0.35)
    q_div = max(100, max_candidates - q_motif - q_lex)

    selected_ids: list[str] = []
    seen: set[str] = set()
    channel_counts = {"motif": 0, "lexical": 0, "diverse": 0}

    # Channel 1: Precomputed structural motif postings — temporally bounded & stratified across eligible profiles
    if query_motifs and _ensure_motifs_index_available(conn, as_of_year):
        top_mkeys = [k for k, _ in sorted(query_motifs.items(), key=lambda x: (-x[1], x[0]))[:5]]
        per_motif_lim = max(120, (q_motif // max(len(top_mkeys), 1)) + 80)
        t_cond = " AND year IS NOT NULL AND year BETWEEN 1900 AND ? " if as_of_year is not None else ""
        motif_scores: dict[str, tuple[int, int]] = {}
        # Stratified across non-target profiles eligible at <= as_of_year so future profiles NEVER alter historical quotas!
        avail_params: list[Any] = list(excl) + ([int(as_of_year)] if as_of_year is not None else [])
        avail_profs = [
            r["profile_id"]
            for r in conn.execute(
                f"""SELECT DISTINCT profile_id
                    FROM discovery_motifs
                    WHERE profile_id NOT IN ({excl_placeholders})
                      {t_cond}
                    ORDER BY profile_id ASC""",
                avail_params,
            ).fetchall()
        ]
        if avail_profs:
            per_pm_lim = max(30, per_motif_lim // max(len(avail_profs), 1) + 10)
            for mk in top_mkeys:
                for sp in avail_profs:
                    m_params: list[Any] = [mk, sp] + ([int(as_of_year)] if as_of_year is not None else []) + [per_pm_lim]
                    m_rows = conn.execute(
                        f"""SELECT paper_id, strength, validation_tier
                            FROM discovery_motifs
                            WHERE motif_key = ?
                              AND profile_id = ?
                              {t_cond}
                            ORDER BY validation_tier DESC, strength DESC, paper_id ASC
                            LIMIT ?""",
                        m_params,
                    ).fetchall()
                    for r in m_rows:
                        pid = r["paper_id"]
                        prev_vt, prev_s = motif_scores.get(pid, (0, 0))
                        motif_scores[pid] = (max(prev_vt, int(r["validation_tier"] or 0)), prev_s + int(r["strength"] or 0))
        ranked_m = sorted(motif_scores.items(), key=lambda x: (-x[1][0], -x[1][1], x[0]))[:q_motif]
        for pid, _ in ranked_m:
            if pid not in seen:
                seen.add(pid)
                selected_ids.append(pid)
                channel_counts["motif"] += 1

    # Channel 2: Lexical FTS5 OR-query (disabled in strict as_of_year mode to prevent FTS5 collection-wide DF leakage)
    if query_text.strip() and as_of_year is None and has_table(conn, "papers_fts"):
        q_tokens = [t for t in tokenize(query_text) if len(t) >= 3]
        top_terms = [t for t, _ in Counter(q_tokens).most_common(10)]
        if top_terms:
            tok_name = get_fts_tokenizer(conn)
            fts_expr = " OR ".join(f'"{t}"' for t in top_terms)
            try:
                f_rows = conn.execute(
                    f"""SELECT pf.paper_id
                        FROM papers_fts pf
                        JOIN paper_analyses pa ON pa.paper_id = pf.paper_id
                        WHERE papers_fts MATCH ?
                          AND pa.profile_id NOT IN ({excl_placeholders})
                        ORDER BY bm25(papers_fts) ASC
                        LIMIT ?""",
                    [fts_expr] + excl + [q_lex],
                ).fetchall()
                for r in f_rows:
                    pid = r["paper_id"]
                    if pid not in seen:
                        seen.add(pid)
                        selected_ids.append(pid)
                        channel_counts["lexical"] += 1
            except sqlite3.OperationalError:
                pass

    # Channel 3: Diverse high-validation L3/L4 anchors using index-aligned ORDER BY (avoids sorting 200k rows!)
    remaining = max(q_div, max_candidates - len(selected_ids))
    d_rows = conn.execute(
        f"""{cte}
        SELECT paper_id
        FROM eff
        WHERE profile_id NOT IN ({excl_placeholders})
        ORDER BY validation_tier DESC, code_repo_detected DESC, paper_id ASC
        LIMIT ?
        """,
        base_params + excl + [remaining + len(selected_ids)],
    ).fetchall()
    for r in d_rows:
        if len(selected_ids) >= max_candidates:
            break
        pid = r["paper_id"]
        if pid not in seen:
            seen.add(pid)
            selected_ids.append(pid)
            channel_counts["diverse"] += 1

    # Fetch full details for shortlisted IDs only (chunked to stay well under SQLite parameter limit)
    # Re-apply profile exclusion & deduplicate by paper_id so multi-profile papers never leak target profiles
    fetched: list[sqlite3.Row] = []
    fetched_ids: set[str] = set()
    for i in range(0, len(selected_ids), 400):
        chunk = selected_ids[i : i + 400]
        ph = ",".join("?" for _ in chunk)
        rows_chunk = conn.execute(
            f"""{cte}
            SELECT paper_id, doi, title, authors, year, journal, profile_id,
                   evidence_scope, method_primary, method_tags_json,
                   validation_tier, validation_label, primary_outcome,
                   sensitivity_rigor, open_science_tier, code_repo_detected,
                   limitations_json, claim_calibration, cited_by_count, abstract, confidence
            FROM eff
            WHERE paper_id IN ({ph})
              AND profile_id NOT IN ({excl_placeholders})
            ORDER BY paper_id ASC
            """,
            base_params + chunk + excl,
        ).fetchall()
        for row in rows_chunk:
            if row["paper_id"] not in fetched_ids:
                fetched_ids.add(row["paper_id"])
                fetched.append(row)
    # Deterministic order
    order_map = {pid: idx for idx, pid in enumerate(selected_ids)}
    fetched.sort(key=lambda r: (order_map.get(r["paper_id"], 10**9), r["paper_id"]))
    mode = "two_stage_motif_historical" if as_of_year is not None else "two_stage_dual_channel_shortlist"
    return fetched, mode, channel_counts


def discover_method_transfers(
    conn: sqlite3.Connection,
    *,
    query: str = "",
    manuscript_path: str | Path | None = None,
    target_profile: str | None = None,
    exclude_profiles: Sequence[str] = (),
    top_k: int = 10,
    max_candidates: int = 2500,
    as_of_year: int | None = None,
    pure_analogies_only: bool = False,
    lang: str = "en",
) -> dict[str, Any]:
    """L3+L4 Cross-Disciplinary Method-Transfer Engine with structural motif matching and transfer feasibility guardrails."""
    cte, base_params = _base_joined_cte(conn, as_of_year)

    query_text, has_user_input = _prepare_query_text(query, manuscript_path)

    # Determine target_profile automatically if omitted
    resolved_target = _resolve_target_profile(
        conn,
        target_profile=target_profile,
        query_text=query_text,
        as_of_year=as_of_year,
    )

    # Build target representation: if user gave no query/manuscript, synthesize from target_profile's representative titles+abstracts
    if not query_text:
        t_rows = conn.execute(
            f"""{cte}
            SELECT title, abstract
            FROM eff
            WHERE profile_id = ?
            ORDER BY validation_tier DESC, year DESC, paper_id ASC
            LIMIT 40
            """,
            base_params + [resolved_target],
        ).fetchall()
        query_text = "\n".join(f"{r['title'] or ''} {r['abstract'] or ''}" for r in t_rows)

    q_fp = extract_structural_motifs(
        query_text[:1200],
        query_text[1200:8000],
        collect_evidence=True,
        is_query=has_user_input,
    )

    # Target profile coverage & existing canonical methods (streamed over full temporal SQL population!)
    tgt_cov_row = conn.execute(
        f"""{cte}
        SELECT COUNT(*) AS n,
               SUM(CASE WHEN evidence_scope = 'fulltext' THEN 1 ELSE 0 END) AS ft_n,
               SUM(CASE WHEN evidence_scope IN ('fulltext', 'abstract') THEN 1 ELSE 0 END) AS txt_n,
               COUNT(DISTINCT CASE WHEN year BETWEEN 1900 AND 2030 THEN year END) AS years_n
        FROM eff
        WHERE profile_id = ?
        """,
        base_params + [resolved_target],
    ).fetchone()
    tgt_n = int(tgt_cov_row["n"] or 0)
    tgt_ft_n = int(tgt_cov_row["ft_n"] or 0)
    tgt_txt_cov = (int(tgt_cov_row["txt_n"] or 0) / tgt_n) if tgt_n else 0.0
    tgt_years_n = int(tgt_cov_row["years_n"] or 0)

    tgt_concept_counts: Counter[str] = Counter()
    cur_tgt = conn.execute(
        f"{cte} SELECT method_primary, method_tags_json, title FROM eff WHERE profile_id = ?",
        base_params + [resolved_target],
    )
    while True:
        chunk = cur_tgt.fetchmany(2000)
        if not chunk:
            break
        for r in chunk:
            cc = _canonical_concept(r)
            if cc:
                tgt_concept_counts[cc[0]] += 1

    # Candidate shortlisting (bounded memory even at 500k papers)
    candidates, retrieval_mode, channel_counts = _shortlist_candidates(
        conn,
        query_text=query_text,
        query_motifs=q_fp.weights,
        target_profile=resolved_target,
        exclude_profiles=set(exclude_profiles),
        as_of_year=as_of_year,
        max_candidates=max_candidates,
    )

    if not candidates:
        return {
            "target_profile": resolved_target,
            "query_motifs": [
                {
                    "key": k,
                    "label": MOTIF_BY_KEY[k].label_zh if lang == "zh" else MOTIF_BY_KEY[k].label_en,
                    "weight": w,
                    "matched_terms": list(q_fp.matched_terms.get(k, ())),
                }
                for k, w in sorted(q_fp.weights.items(), key=lambda x: -x[1])
            ],
            "transfer_cards": [],
            "pure_structural_analogies": [],
            "retrieval_mode": retrieval_mode,
            "candidate_pool_size": 0,
            "candidate_channels": channel_counts,
        }

    # Build bounded TF-IDF matcher over shortlisted candidates ONLY
    docs = [(r["paper_id"], f"{r['title'] or ''} {r['abstract'] or ''}") for r in candidates]
    matcher = TfidfMatcher(docs)
    lex_scores = dict(matcher.query(query_text, top_k=len(candidates)))

    # Compute motif IDF within candidate pool (fast path via precomputed `discovery_motifs`, per-paper fallback on full abstract!)
    from .motifs import MotifFingerprint
    cand_fps: dict[str, MotifFingerprint] = {}
    motif_df: Counter[str] = Counter()
    has_precomputed = _ensure_motifs_index_available(conn, as_of_year)
    if has_precomputed:
        cand_ids = [r["paper_id"] for r in candidates]
        pre_w: dict[str, dict[str, float]] = defaultdict(dict)
        pre_m: dict[str, dict[str, int]] = defaultdict(dict)
        for i in range(0, len(cand_ids), 400):
            chunk = cand_ids[i : i + 400]
            ph = ",".join("?" for _ in chunk)
            for mr in conn.execute(
                f"SELECT paper_id, motif_key, strength, role_mask FROM discovery_motifs WHERE paper_id IN ({ph})",
                chunk,
            ):
                pid_m = mr["paper_id"]
                mk = mr["motif_key"]
                pre_w[pid_m][mk] = round(int(mr["strength"]) / 255.0, 4)
                pre_m[pid_m][mk] = int(mr["role_mask"] or 0)
        for r in candidates:
            pid = r["paper_id"]
            if pid in pre_w:
                w_dict = pre_w[pid]
                fp = MotifFingerprint(w_dict, pre_m.get(pid, {}), {}, {}, {})
            else:
                fp = extract_structural_motifs(r["title"] or "", r["abstract"] or "", collect_evidence=False)
            cand_fps[pid] = fp
            for mk in fp.weights:
                motif_df[mk] += 1
    else:
        for r in candidates:
            fp = extract_structural_motifs(r["title"] or "", r["abstract"] or "", collect_evidence=False)
            cand_fps[r["paper_id"]] = fp
            for mk in fp.weights:
                motif_df[mk] += 1

    n_cand = max(len(candidates), 1)
    motif_idf = {mk: 1.0 + math.log((n_cand + 1.0) / (motif_df[mk] + 1.0)) for mk in MOTIF_BY_KEY}

    # Weighted query motif vector
    q_mvec = {mk: w * motif_idf.get(mk, 1.0) for mk, w in q_fp.weights.items()}
    q_mnorm = math.sqrt(sum(v * v for v in q_mvec.values())) or 1.0

    # Group scored candidates by (source_profile, method_concept_id) into actionable Transfer Cards
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    concept_display: dict[str, str] = {}
    citation_enabled = as_of_year is None

    for r in candidates:
        pid = r["paper_id"]
        m_prim = r["method_primary"]
        if _is_unspecified(m_prim):
            continue
        m_tags = _parse_json_list(r["method_tags_json"])
        cid, clabel = canonicalize_method(m_prim, m_tags, r["title"] or "")
        concept_display[cid] = clabel

        fp = cand_fps[pid]
        d_mvec = {mk: w * motif_idf.get(mk, 1.0) for mk, w in fp.weights.items()}
        d_mnorm = math.sqrt(sum(v * v for v in d_mvec.values())) or 1.0

        shared_keys = sorted(set(q_mvec) & set(d_mvec), key=lambda k: (-(q_mvec[k] * d_mvec[k]), k))
        motif_cos = (sum(q_mvec[k] * d_mvec[k] for k in shared_keys) / (q_mnorm * d_mnorm)) if (shared_keys and q_fp.weights) else 0.0

        # Role Jaccard similarity on shared motifs
        q_role_bits = sum(bin(q_fp.role_masks.get(k, 0)).count("1") for k in shared_keys)
        d_role_bits = sum(bin(fp.role_masks.get(k, 0)).count("1") for k in shared_keys)
        inter_bits = sum(bin(q_fp.role_masks.get(k, 0) & fp.role_masks.get(k, 0)).count("1") for k in shared_keys)
        union_bits = q_role_bits + d_role_bits - inter_bits
        role_sim = (inter_bits / union_bits) if union_bits > 0 else (0.35 * motif_cos if shared_keys else 0.0)

        lex_cos = float(lex_scores.get(pid, 0.0))
        s_struct = (0.75 * motif_cos + 0.25 * role_sim) if q_fp.weights else 0.0
        composite_sim = (0.75 * s_struct + 0.25 * lex_cos) if q_fp.weights else lex_cos

        if composite_sim <= 0.01:
            continue

        # Cross-domain novelty: penalize concepts already saturated in target_profile
        tgt_direct = tgt_concept_counts.get(cid, 0)
        tgt_share = tgt_direct / max(tgt_n, 1)
        novelty = math.exp(-6.0 * tgt_share) * (1.0 if tgt_direct == 0 else 0.85)

        # Empirical rigor (strictly disable citation influence in historical backtest mode!)
        tier_norm = min(1.0, max(0.0, int(r["validation_tier"] or 0) / 4.0))
        code_bonus = 1.0 if int(r["code_repo_detected"] or 0) == 1 else 0.0
        sens_str = (r["sensitivity_rigor"] or "").lower()
        sens_bonus = 1.0 if (sens_str and "none" not in sens_str and "not " not in sens_str) else 0.0
        if citation_enabled:
            cite_norm = min(1.0, math.log1p(max(0, int(r["cited_by_count"] or 0))) / 5.0)
            rigor = 0.50 * tier_norm + 0.20 * code_bonus + 0.15 * sens_bonus + 0.15 * cite_norm
        else:
            rigor = 0.60 * tier_norm + 0.22 * code_bonus + 0.18 * sens_bonus

        paper_score = round(100.0 * composite_sim * (0.55 + 0.25 * novelty + 0.20 * rigor), 2)
        strong_shared = sum(1 for k in shared_keys if q_fp.weights.get(k, 0) >= 0.55 and fp.weights.get(k, 0) >= 0.55)
        # Pure structural analogy: strong shared mathematical mechanism despite near-zero surface jargon overlap
        pure_analogy = bool(
            (motif_cos >= 0.45 or (len(shared_keys) >= 1 and strong_shared >= 1 and fp.weights.get(shared_keys[0], 0) >= 0.75))
            and lex_cos <= 0.12
            and (strong_shared >= 1 or inter_bits >= 1 or len(shared_keys) >= 2)
        )

        grouped[(r["profile_id"], cid)].append({
            "row": r,
            "score": paper_score,
            "lexical_cosine": round(lex_cos, 4),
            "motif_cosine": round(motif_cos, 4),
            "role_similarity": round(role_sim, 4),
            "novelty": round(novelty, 4),
            "rigor": round(rigor, 4),
            "shared_motifs": shared_keys,
            "pure_structural_analogy": pure_analogy,
            "fp": fp,
        })

    # Assemble ranked Transfer Cards
    cards: list[dict[str, Any]] = []
    for (src_prof, cid), items in grouped.items():
        items.sort(key=lambda x: (-x["score"], -int(x["row"]["validation_tier"] or 0), x["row"]["paper_id"]))
        top_items = items[:4]
        lead = top_items[0]

        # Re-extract rich evidence snippets ONLY for the top 3 displayed anchor papers
        anchors: list[dict[str, Any]] = []
        src_text_concat: list[str] = []
        src_anchor_units: list[tuple[str, str]] = []
        shared_counter: Counter[str] = Counter()
        for it in top_items[:3]:
            row = it["row"]
            unit_txt = f"{row['title'] or ''} {row['abstract'] or ''}"
            src_text_concat.append(unit_txt)
            src_anchor_units.append((row["paper_id"], unit_txt))
            rich_fp = extract_structural_motifs(row["title"] or "", row["abstract"] or "", collect_evidence=True)
            for mk in it["shared_motifs"]:
                shared_counter[mk] += 1
            first_ev = next((rich_fp.evidence[k] for k in it["shared_motifs"] if k in rich_fp.evidence), None)
            anchors.append({
                "paper_id": row["paper_id"],
                "title": row["title"],
                "year": row["year"],
                "journal": row["journal"],
                "doi": row["doi"],
                "validation_tier": int(row["validation_tier"] or 0),
                "code_repo_detected": bool(row["code_repo_detected"]),
                "cited_by_count": int(row["cited_by_count"] or 0) if citation_enabled else None,
                "method_primary": row["method_primary"],
                "score": it["score"],
                "evidence_snippet": first_ev or ((row["abstract"] or "")[:180] + ("..." if len(row["abstract"] or "") > 180 else "")),
            })

        shared_motifs_top = [k for k, _ in sorted(shared_counter.items(), key=lambda x: (-x[1], x[0]))[:4]]
        any_pure = any(it["pure_structural_analogy"] for it in top_items[:2])
        if pure_analogies_only and not any_pure:
            continue

        adj_l34_count = sum(1 for it in items if int(it["row"]["validation_tier"] or 0) >= 3)
        direct_n = tgt_concept_counts.get(cid, 0)
        gap_g, gap_reason = grade_gap(
            direct_n=direct_n,
            adjacent_total_n=len(items),
            adjacent_l34_n=adj_l34_count,
            target_n=tgt_n,
            fulltext_n=tgt_ft_n,
            represented_years=tgt_years_n,
            text_coverage=tgt_txt_cov,
            lang=lang,
        )

        feasibility = assess_transfer_feasibility(
            source_text="\n".join(src_text_concat),
            target_text=query_text[:6000],
            source_profile=src_prof,
            target_profile=resolved_target,
            shared_motifs=shared_motifs_top,
            lang=lang,
            source_anchors=src_anchor_units,
        )

        # Card score combines lead paper + small cluster support bonus
        card_score = round(lead["score"] * (1.0 + min(0.18, 0.05 * math.log1p(len(items)))), 2)
        src_disp = PROFILES[src_prof].display_name if src_prof in PROFILES else src_prof

        cards.append({
            "target_profile": resolved_target,
            "source_profile": src_prof,
            "source_profile_name": src_disp,
            "method_concept_id": cid,
            "source_method": concept_display.get(cid, lead["row"]["method_primary"]),
            "discovery_layer": "structural_analogy" if any_pure else ("structural_hybrid" if shared_motifs_top else "lexical_related"),
            "score": card_score,
            "components": {
                "lexical_cosine": lead["lexical_cosine"],
                "motif_cosine": lead["motif_cosine"],
                "role_similarity": lead["role_similarity"],
                "novelty": lead["novelty"],
                "rigor": lead["rigor"],
            },
            "pure_structural_analogy": any_pure,
            "shared_motifs": [
                {
                    "key": mk,
                    "label": MOTIF_BY_KEY[mk].label_zh if lang == "zh" else MOTIF_BY_KEY[mk].label_en,
                    "mapping_hint": MOTIF_BY_KEY[mk].target_mapping_hint,
                    "query_terms": list(q_fp.matched_terms.get(mk, ())),
                }
                for mk in shared_motifs_top
                if mk in MOTIF_BY_KEY
            ],
            "gap_grade": gap_g,
            "gap_grade_label": _format_grade(gap_g, lang),
            "gap_evidence": {
                "direct_target_n": direct_n,
                "adjacent_total_n": len(items),
                "adjacent_cluster_n": len(items),
                "adjacent_l34_n": adj_l34_count,
                "reason": gap_reason,
            },
            "anchors": anchors,
            "feasibility": feasibility,
        })

    # Rank plausible/conditional cards before blocked_as_stated; deterministic tie-break
    cards.sort(
        key=lambda c: (
            FEASIBILITY_PRIORITY.get(c["feasibility"]["status"], 2),
            -c["score"],
            c["source_profile"],
            c["method_concept_id"],
        )
    )
    pure_cards = [c for c in cards if c["pure_structural_analogy"]]

    return {
        "target_profile": resolved_target,
        "query_motifs": [
            {
                "key": k,
                "label": MOTIF_BY_KEY[k].label_zh if lang == "zh" else MOTIF_BY_KEY[k].label_en,
                "weight": w,
                "matched_terms": list(q_fp.matched_terms.get(k, ())),
            }
            for k, w in sorted(q_fp.weights.items(), key=lambda x: (-x[1], x[0]))
        ],
        "transfer_cards": cards[:top_k],
        "pure_structural_analogies": pure_cards[: min(top_k, 6)],
        "retrieval_mode": retrieval_mode,
        "candidate_pool_size": len(candidates),
        "candidate_channels": channel_counts,
    }


# ---------------------------------------------------------------------------
# Pillar 3: Cross-Disciplinary Emerging Frontier Spillovers (SQL Pushdown)
# ---------------------------------------------------------------------------

def discover_frontier_spillovers(
    conn: sqlite3.Connection,
    *,
    target_profile: str | None = None,
    as_of_year: int | None = None,
    top_k: int = 8,
    lang: str = "en",
) -> dict[str, Any]:
    """Detect methods surging in recent years across adjacent disciplines with <5% penetration in target_profile."""
    cte, params = _base_joined_cte(conn, as_of_year)

    yr_row = conn.execute(
        f"""{cte}
        SELECT MIN(year) AS ymin, MAX(year) AS ymax, COUNT(DISTINCT year) AS distinct_years
        FROM eff
        WHERE year BETWEEN 1900 AND 2030""",
        params,
    ).fetchone()
    if not yr_row or not yr_row["ymax"] or int(yr_row["distinct_years"] or 0) < 2:
        y0 = int(yr_row["ymin"]) if (yr_row and yr_row["ymin"]) else None
        return {
            "target_profile": target_profile,
            "periods": {"prev": [y0, y0] if y0 else None, "recent": [y0, y0] if y0 else None},
            "spillovers": [],
        }

    ymax = int(yr_row["ymax"])
    ymin = int(yr_row["ymin"])
    span = ymax - ymin + 1
    recent_len = min(4, max(1, span // 2))
    recent_end = ymax
    recent_start = ymax - recent_len + 1
    prev_end = recent_start - 1
    prev_start = max(ymin, prev_end - recent_len + 1)

    if prev_end < prev_start or recent_start > recent_end:
        return {
            "target_profile": target_profile,
            "periods": {"prev": [prev_start, prev_end], "recent": [recent_start, recent_end]},
            "spillovers": [],
        }

    # Preserve explicitly specified target_profile even if 0 rows in window
    tp_clean = (target_profile or "").strip()
    if tp_clean and tp_clean.lower() != "auto":
        focus = tp_clean
    else:
        top_p = conn.execute(
            f"{cte} SELECT profile_id, COUNT(*) AS n FROM eff GROUP BY profile_id ORDER BY n DESC, profile_id ASC LIMIT 1",
            params,
        ).fetchone()
        focus = top_p["profile_id"] if top_p else None

    adj_prev: Counter[str] = Counter()
    adj_rec: Counter[str] = Counter()
    adj_rec_l34: Counter[str] = Counter()
    adj_profs: dict[str, Counter[str]] = defaultdict(Counter)
    tgt_rec: Counter[str] = Counter()
    concept_labels: dict[str, str] = {}
    tot_adj_prev = 0
    tot_adj_rec = 0
    tot_tgt_rec = 0

    # Stream canonical method concepts for consistent concept IDs across pillars
    cur_f = conn.execute(
        f"""{cte}
        SELECT profile_id, method_primary, method_tags_json, title, year, validation_tier
        FROM eff
        WHERE year BETWEEN ? AND ?
        """,
        params + [prev_start, recent_end],
    )
    while True:
        chunk = cur_f.fetchmany(2000)
        if not chunk:
            break
        for r in chunk:
            cc = _canonical_concept(r)
            if not cc:
                continue
            cid, clabel = cc
            concept_labels[cid] = clabel
            yr = int(r["year"])
            is_prev = prev_start <= yr <= prev_end
            is_rec = recent_start <= yr <= recent_end
            if r["profile_id"] == focus:
                if is_rec:
                    tgt_rec[cid] += 1
                    tot_tgt_rec += 1
            else:
                if is_prev:
                    adj_prev[cid] += 1
                    tot_adj_prev += 1
                if is_rec:
                    adj_rec[cid] += 1
                    tot_adj_rec += 1
                    if int(r["validation_tier"] or 0) >= 3:
                        adj_rec_l34[cid] += 1
                    adj_profs[cid][r["profile_id"]] += 1

    spillovers: list[dict[str, Any]] = []
    if tot_adj_prev > 0 and tot_adj_rec > 0:
        for cid, rec_n in adj_rec.items():
            if rec_n < 3:
                continue
            prev_n = adj_prev.get(cid, 0)
            tgt_n = tgt_rec.get(cid, 0)
            tgt_share_pct = round(100.0 * tgt_n / max(tot_tgt_rec, 1), 1)
            if focus and tgt_share_pct >= 8.0:
                continue
            zres = two_proportion_z_test(rec_n, tot_adj_rec, prev_n, tot_adj_prev)
            diff_pp = float(zres["diff_pp"] or 0.0)
            if diff_pp <= 0.0:
                continue
            spillovers.append({
                "method_concept_id": cid,
                "method_label": concept_labels[cid],
                "target_profile": focus,
                "prev_period_n": prev_n,
                "recent_period_n": rec_n,
                "recent_l34_n": adj_rec_l34.get(cid, 0),
                "growth_pp": diff_pp,
                "fisher_p_value": zres["fisher_p_value"],
                "target_recent_n": tgt_n,
                "target_penetration_pct": tgt_share_pct,
                "leading_source_profiles": [p for p, _ in sorted(adj_profs[cid].items(), key=lambda x: (-x[1], x[0]))[:3]],
            })
        spillovers.sort(key=lambda x: (-x["growth_pp"], x["fisher_p_value"] or 1.0, -x["recent_period_n"], x["method_concept_id"]))

    return {
        "target_profile": focus,
        "periods": {"prev": [prev_start, prev_end], "recent": [recent_start, recent_end]},
        "spillovers": spillovers[:top_k],
    }


# ---------------------------------------------------------------------------
# Pillar 4: Evidence-Chain & Reproducibility Self-Check Radar (SQL Pushdown)
# ---------------------------------------------------------------------------

def discover_evidence_tensions(
    conn: sqlite3.Connection,
    *,
    target_profile: str | None = None,
    as_of_year: int | None = None,
    top_k: int = 10,
    lang: str = "en",
) -> dict[str, Any]:
    """Positive, non-accusatory evidence-chain screening radar + high-rigor benchmark exemplars.

    Strictly stratifies `fulltext` vs `abstract` scope so abstract-only records are NEVER
    penalized for unobservable full-text disclosures (open code, limitations, sensitivity checks).
    """
    is_zh = lang == "zh"
    cte, params = _base_joined_cte(conn, as_of_year)
    prof_filter = " AND profile_id = ? " if target_profile else ""
    q_params = list(params) + ([target_profile] if target_profile else [])

    # Exact SQL summary KPIs over entire eligible corpus (O(1) memory even at 500k papers)
    kpi_row = conn.execute(
        f"""{cte}
        SELECT
            COUNT(*) AS total_n,
            SUM(CASE WHEN evidence_scope = 'fulltext' THEN 1 ELSE 0 END) AS ft_n,
            SUM(CASE WHEN evidence_scope = 'fulltext' AND lower(claim_calibration) LIKE '%strong%' AND validation_tier <= 1 THEN 1 ELSE 0 END) AS strong_low_val_ft,
            SUM(CASE WHEN evidence_scope = 'fulltext' AND validation_tier >= 3 AND code_repo_detected = 1
                     AND lower(COALESCE(sensitivity_rigor,'')) NOT LIKE '%none%' AND limitations_json IS NOT NULL AND limitations_json != '[]' THEN 1 ELSE 0 END) AS gold_rigor_ft,
            SUM(CASE WHEN lower(claim_calibration) LIKE '%strong%' AND validation_tier <= 1 AND evidence_scope != 'fulltext' THEN 1 ELSE 0 END) AS strong_low_val_ab
        FROM eff
        WHERE 1=1 {prof_filter}
        """,
        q_params,
    ).fetchone()

    # Fetch bounded high-tension candidate rows (prioritizing full-text verified tensions first!)
    tension_rows = conn.execute(
        f"""{cte}
        SELECT paper_id, doi, title, year, journal, profile_id, evidence_scope,
               method_primary, validation_tier, validation_label, sensitivity_rigor,
               open_science_tier, code_repo_detected, limitations_json,
               claim_calibration, evidence_snippets_json, cited_by_count, confidence
        FROM eff
        WHERE 1=1 {prof_filter}
          AND (
              (lower(claim_calibration) LIKE '%strong%' AND validation_tier <= 2)
              OR (evidence_scope = 'fulltext' AND validation_tier <= 1 AND code_repo_detected = 0
                  AND (limitations_json IS NULL OR limitations_json = '[]'))
          )
        ORDER BY
            CASE WHEN evidence_scope = 'fulltext' THEN 0 ELSE 1 END ASC,
            CASE WHEN lower(claim_calibration) LIKE '%strong%' AND validation_tier <= 1 THEN 0 ELSE 1 END ASC,
            validation_tier ASC,
            year DESC,
            paper_id ASC
        LIMIT ?
        """,
        q_params + [max(top_k * 3, 40)],
    ).fetchall()

    screening_clues: list[dict[str, Any]] = []
    for r in tension_rows:
        scope = r["evidence_scope"] or "abstract"
        tier = int(r["validation_tier"] or 0)
        claim = r["claim_calibration"] or "Balanced"
        sens = (r["sensitivity_rigor"] or "").strip()
        lims = _parse_json_list(r["limitations_json"])
        snips = _parse_json_dict(r["evidence_snippets_json"])
        code = int(r["code_repo_detected"] or 0)

        signals: list[str] = []
        severity_pts = 0

        if "strong" in claim.lower() and tier <= 1:
            signals.append(
                "强断言表述但当前仅检测到 L0/L1 级验证证据（待人工核查正文验证章节）"
                if is_zh
                else "Strong claim phrasing paired with L0/L1 detected validation evidence (human check recommended)"
            )
            severity_pts += 3 if scope == "fulltext" else 2
        elif "strong" in claim.lower() and tier == 2:
            signals.append(
                "强断言表述配合 L2 级内部/仿真验证（建议核对外部效度边界）"
                if is_zh
                else "Strong claim phrasing paired with L2 internal/simulation validation (check external validity scope)"
            )
            severity_pts += 2 if scope == "fulltext" else 1

        # Full-text ONLY disclosure signals (never penalize abstract-only rows!)
        if scope == "fulltext":
            if code == 0 and any(k in (r["method_primary"] or "").lower() for k in ("simulat", "learning", "optim", "neural", "model", "comput")):
                signals.append(
                    "计算/建模类全文未检测到公开代码仓库链接"
                    if is_zh
                    else "Computational/modeling full-text without a detected public code repository link"
                )
                severity_pts += 1
            if not lims:
                signals.append(
                    "全文未检测到显式局限性（Limitations）披露段落"
                    if is_zh
                    else "No explicit Limitations disclosure section detected in full-text"
                )
                severity_pts += 1
            if not sens or "none" in sens.lower():
                signals.append(
                    "全文未检测到显式敏感性/消融/稳健性检验"
                    if is_zh
                    else "No explicit sensitivity/ablation/robustness test detected in full-text"
                )
                severity_pts += 1

        if not signals:
            continue

        severity = "high" if severity_pts >= 4 else ("medium" if severity_pts >= 2 else "low")
        screening_clues.append({
            "paper_id": r["paper_id"],
            "title": r["title"],
            "year": r["year"],
            "journal": r["journal"],
            "doi": r["doi"],
            "profile_id": r["profile_id"],
            "evidence_scope": scope,
            "validation_tier": tier,
            "claim_calibration": claim,
            "code_repo_detected": bool(code),
            "limitations_count": len(lims),
            "severity": severity,
            "tension_signals": signals,
            "evidence_snippet": snips.get("validation") or snips.get("method") or "",
        })
        if len(screening_clues) >= top_k:
            break

    # High-Rigor Benchmark Exemplars (show researchers what strong evidence chains look like!)
    bench_rows = conn.execute(
        f"""{cte}
        SELECT paper_id, doi, title, year, journal, profile_id, evidence_scope,
               method_primary, validation_tier, validation_label, sensitivity_rigor,
               open_science_tier, code_repo_detected, limitations_json,
               claim_calibration, evidence_snippets_json, confidence
        FROM eff
        WHERE 1=1 {prof_filter}
          AND validation_tier >= 3
        ORDER BY
            CASE WHEN evidence_scope = 'fulltext' THEN 0 ELSE 1 END ASC,
            code_repo_detected DESC,
            validation_tier DESC,
            CASE WHEN limitations_json IS NOT NULL AND limitations_json != '[]' THEN 0 ELSE 1 END ASC,
            year DESC,
            paper_id ASC
        LIMIT ?
        """,
        q_params + [min(top_k, 8)],
    ).fetchall()

    exemplars = [
        {
            "paper_id": r["paper_id"],
            "title": r["title"],
            "year": r["year"],
            "journal": r["journal"],
            "doi": r["doi"],
            "profile_id": r["profile_id"],
            "evidence_scope": r["evidence_scope"],
            "method_primary": r["method_primary"],
            "validation_tier": int(r["validation_tier"] or 0),
            "code_repo_detected": bool(r["code_repo_detected"]),
            "sensitivity_rigor": r["sensitivity_rigor"],
            "limitations_count": len(_parse_json_list(r["limitations_json"])),
            "claim_calibration": r["claim_calibration"],
        }
        for r in bench_rows
    ]

    return {
        "summary": {
            "total_eligible": int(kpi_row["total_n"] or 0),
            "fulltext_eligible": int(kpi_row["ft_n"] or 0),
            "strong_claim_low_val_fulltext": int(kpi_row["strong_low_val_ft"] or 0),
            "strong_claim_low_val_abstract_only": int(kpi_row["strong_low_val_ab"] or 0),
            "high_rigor_fulltext_exemplars": int(kpi_row["gold_rigor_ft"] or 0),
        },
        "screening_clues": screening_clues,
        "high_rigor_exemplars": exemplars,
        "integrity_disclaimer": (
            "注：证据链自检雷达仅输出可追溯的人工复核线索，绝不构成学术不端判定或同行评审结论；仅摘要文献不会因缺失全文披露项被扣分。"
            if is_zh
            else "Evidence-chain clues are transparent screening indicators for human review only — never peer-review verdicts or misconduct accusations. Abstract-only papers are never penalized for unobservable full-text disclosures."
        ),
    }


# ---------------------------------------------------------------------------
# Unified Entry Point: run_discovery()
# ---------------------------------------------------------------------------

def run_discovery(
    conn: sqlite3.Connection,
    *,
    query: str = "",
    manuscript_path: str | Path | None = None,
    target_profile: str | None = None,
    exclude_profiles: Sequence[str] = (),
    top_k: int = 10,
    max_candidates: int = 2500,
    as_of_year: int | None = None,
    historical_mode: str = "publication_cutoff",
    pure_analogies_only: bool = False,
    lang: str = "en",
    sections: Sequence[str] = ("gaps", "transfers", "frontiers", "evidence"),
) -> dict[str, Any]:
    """Run the complete 4-pillar PaperLens Discovery Engine with bounded RAM and full provenance."""
    t0 = time.perf_counter()
    sec_set = set(sections)

    cte, base_params = _base_joined_cte(conn, as_of_year)
    temporal_rows = int(conn.execute(f"{cte} SELECT COUNT(*) FROM eff", base_params).fetchone()[0])
    # In publication-cutoff historical mode, total_corpus_rows MUST also respect <= as_of_year
    # so inserting future papers never alters historical scale metadata!
    if as_of_year is not None:
        total_corpus_rows = int(
            conn.execute(
                "SELECT COUNT(*) FROM papers WHERE year IS NOT NULL AND year BETWEEN 1900 AND ?",
                (int(as_of_year),),
            ).fetchone()[0]
        )
    else:
        total_corpus_rows = int(conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0])

    # Resolve target profile upfront so ALL pillars share identical routing even when "transfers" is omitted
    q_text_upfront, _ = _prepare_query_text(query, manuscript_path)
    resolved_focus = _resolve_target_profile(
        conn,
        target_profile=target_profile,
        query_text=q_text_upfront,
        as_of_year=as_of_year,
    )

    transfers = (
        discover_method_transfers(
            conn,
            query=query,
            manuscript_path=manuscript_path,
            target_profile=resolved_focus,
            exclude_profiles=exclude_profiles,
            top_k=top_k,
            max_candidates=max_candidates,
            as_of_year=as_of_year,
            pure_analogies_only=pure_analogies_only,
            lang=lang,
        )
        if "transfers" in sec_set
        else None
    )

    gaps = (
        discover_research_gaps(
            conn,
            target_profile=resolved_focus,
            as_of_year=as_of_year,
            top_k=top_k,
            lang=lang,
        )
        if "gaps" in sec_set
        else None
    )

    frontiers = (
        discover_frontier_spillovers(
            conn,
            target_profile=resolved_focus,
            as_of_year=as_of_year,
            top_k=min(top_k, 8),
            lang=lang,
        )
        if "frontiers" in sec_set
        else None
    )

    evidence = (
        discover_evidence_tensions(
            conn,
            target_profile=resolved_focus,
            as_of_year=as_of_year,
            top_k=top_k,
            lang=lang,
        )
        if "evidence" in sec_set
        else None
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return {
        "generated_at": now_iso(),
        "lang": "zh" if lang == "zh" else "en",
        "query": query,
        "target_profile": resolved_focus,
        "scale_metadata": {
            "total_corpus_rows": total_corpus_rows,
            "temporal_eligible_rows": temporal_rows,
            "candidate_pool_size": transfers["candidate_pool_size"] if transfers else 0,
            "retrieval_mode": transfers["retrieval_mode"] if transfers else "sql_aggregate_only",
            "candidate_channels": transfers["candidate_channels"] if transfers else {},
            "as_of_year": as_of_year,
            "historical_mode": historical_mode if as_of_year is not None else "live_corpus",
            "citation_component_enabled": as_of_year is None,
            "motif_registry_version": MOTIF_REGISTRY_VERSION,
            "elapsed_ms": elapsed_ms,
        },
        "gaps": gaps,
        "transfers": transfers,
        "frontiers": frontiers,
        "evidence": evidence,
    }


# ---------------------------------------------------------------------------
# Reproducible Publication-Cutoff Historical Backtesting
# ---------------------------------------------------------------------------

def backtest_discovery(
    conn: sqlite3.Connection,
    *,
    cutoff_year: int = 2020,
    horizon_years: int = 5,
    target_profile: str | None = None,
    top_k: int = 10,
    max_candidates: int = 2500,
    random_trials: int = 300,
    seed: int = 42,
    lang: str = "en",
) -> dict[str, Any]:
    """Publication-cutoff temporal backtest: predict unobserved cross-disciplinary method transfers
    using ONLY year <= cutoff_year (automated snapshots, citations disabled), then evaluate observed
    adoption in (cutoff_year, cutoff_year + horizon_years].
    """
    t0 = time.perf_counter()

    # Stage A: Predict strictly on year <= cutoff_year (citations disabled, overrides restored to auto snapshots)
    hist_res = run_discovery(
        conn,
        target_profile=target_profile,
        top_k=max(top_k * 2, 20),
        max_candidates=max_candidates,
        as_of_year=cutoff_year,
        lang=lang,
        sections=("gaps", "transfers"),
    )
    resolved_target = hist_res["target_profile"]

    # Historical direct target concepts (year <= cutoff_year) — unified canonicalization (method + tags + title)
    cte_hist, p_hist = _base_joined_cte(conn, as_of_year=cutoff_year)
    hist_direct: Counter[str] = Counter()
    cur_ht = conn.execute(
        f"{cte_hist} SELECT method_primary, method_tags_json, title FROM eff WHERE profile_id = ?",
        p_hist + [resolved_target],
    )
    while True:
        chunk = cur_ht.fetchmany(2000)
        if not chunk:
            break
        for r in chunk:
            cc = _canonical_concept(r)
            if cc:
                hist_direct[cc[0]] += 1

    # Candidate universe: all canonical methods present in adjacent profiles at <= cutoff_year with 0 direct target papers
    adj_universe: Counter[str] = Counter()
    cur_ha = conn.execute(
        f"{cte_hist} SELECT method_primary, method_tags_json, title FROM eff WHERE profile_id != ?",
        p_hist + [resolved_target],
    )
    while True:
        chunk = cur_ha.fetchmany(2000)
        if not chunk:
            break
        for r in chunk:
            cc = _canonical_concept(r)
            if cc and hist_direct.get(cc[0], 0) == 0:
                adj_universe[cc[0]] += 1

    # Deduplicated ranked predictions from discovery engine (novel concepts with 0 pre-cutoff direct target papers)
    predicted_concepts: list[dict[str, Any]] = []
    seen_cids: set[str] = set()
    for card in (hist_res["transfers"] or {}).get("transfer_cards", []):
        cid = card["method_concept_id"]
        if cid in seen_cids or hist_direct.get(cid, 0) > 0:
            continue
        seen_cids.add(cid)
        predicted_concepts.append(card)
        if len(predicted_concepts) >= top_k:
            break

    # Stage B: Evaluate ONLY after predictions are frozen, using (cutoff_year, cutoff_year + horizon_years]
    # Use as_of_year=fut_end so evaluation also uses canonical auto snapshots (uncontaminated by post-hoc overrides)
    fut_end = cutoff_year + horizon_years
    cte_fut, p_fut = _base_joined_cte(conn, as_of_year=fut_end)
    fut_rows = conn.execute(
        f"""{cte_fut}
        SELECT method_primary, method_tags_json, title, year, validation_tier
        FROM eff
        WHERE profile_id = ?
          AND year > ? AND year <= ?
        """,
        p_fut + [resolved_target, cutoff_year, fut_end],
    ).fetchall()

    fut_adoptions: dict[str, dict[str, Any]] = defaultdict(lambda: {"n": 0, "l34_n": 0, "first_year": 9999})
    for r in fut_rows:
        cc = _canonical_concept(r)
        if not cc:
            continue
        cid = cc[0]
        st = fut_adoptions[cid]
        st["n"] += 1
        if int(r["validation_tier"] or 0) >= 3:
            st["l34_n"] += 1
        if r["year"] and int(r["year"]) < st["first_year"]:
            st["first_year"] = int(r["year"])

    evaluated: list[dict[str, Any]] = []
    adopted_hits = 0
    replicated_hits = 0
    validated_hits = 0
    lags: list[int] = []

    for c in predicted_concepts:
        cid = c["method_concept_id"]
        st = fut_adoptions.get(cid)
        hit = bool(st and st["n"] >= 1)
        rep = bool(st and st["n"] >= 2)
        val = bool(st and st["l34_n"] >= 1)
        lag = (st["first_year"] - cutoff_year) if (hit and st and st["first_year"] < 9999) else None
        if hit:
            adopted_hits += 1
            if lag is not None:
                lags.append(lag)
        if rep:
            replicated_hits += 1
        if val:
            validated_hits += 1
        evaluated.append({
            "method_concept_id": cid,
            "source_method": c["source_method"],
            "source_profile": c["source_profile"],
            "score": c["score"],
            "pure_structural_analogy": c["pure_structural_analogy"],
            "adoption_hit": hit,
            "replicated_hit": rep,
            "validated_hit": val,
            "future_papers_n": st["n"] if st else 0,
            "years_to_adoption": lag,
        })

    k_eval = len(evaluated)
    prec_k: float | None = (adopted_hits / k_eval) if k_eval > 0 else None
    p_pct, ci_lo, ci_hi = wilson_ci(adopted_hits, k_eval) if k_eval > 0 else (None, None, None)

    # Seeded random baseline over the same eligible historical opportunity universe
    universe_ids = sorted(adj_universe.keys())
    rng = random.Random(seed)
    rand_precs: list[float] = []
    ge_count = 0
    if universe_ids and k_eval > 0 and prec_k is not None:
        draw_k = min(k_eval, len(universe_ids))
        for _ in range(max(1, random_trials)):
            sample = rng.sample(universe_ids, draw_k)
            rh = sum(1 for cid in sample if fut_adoptions.get(cid, {}).get("n", 0) >= 1)
            rp = rh / draw_k
            rand_precs.append(rp)
            if rp >= prec_k - 1e-12:
                ge_count += 1
    mean_rand = (sum(rand_precs) / len(rand_precs)) if rand_precs else None
    lift = round(prec_k / mean_rand, 3) if (prec_k is not None and mean_rand is not None and mean_rand > 0) else None
    rand_p = round((1 + ge_count) / (1 + len(rand_precs)), 4) if rand_precs else None
    med_lag = round(float(statistics.median(lags)), 2) if lags else None

    return {
        "generated_at": now_iso(),
        "mode": "publication_cutoff_backtest",
        "target_profile": resolved_target,
        "cutoff_year": cutoff_year,
        "future_window": [cutoff_year + 1, fut_end],
        "historical_eligible_rows": hist_res["scale_metadata"]["temporal_eligible_rows"],
        "future_target_rows": len(fut_rows),
        "opportunity_universe_size": len(universe_ids),
        "evaluated_k": k_eval,
        "metrics": {
            "adoption_hits": adopted_hits,
            "replicated_hits": replicated_hits,
            "validated_hits": validated_hits,
            "precision_at_k": round(prec_k, 4) if prec_k is not None else None,
            "precision_pct": p_pct,
            "precision_ci95": [ci_lo, ci_hi] if ci_lo is not None else None,
            "random_baseline_precision": round(mean_rand, 4) if mean_rand is not None else None,
            "lift_over_random": lift,
            "randomization_p_value": rand_p,
            "median_years_to_adoption": med_lag,
        },
        "predictions": evaluated,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "note": (
            "历史回溯检验采用出版年份截断协议（仅使用 cutoff_year 及之前文献，屏蔽引用计数并回退至自动基线快照，排除后期人工覆盖）；后续采用率衡量索引语料内的历史前瞻效用，不构成因果归因，且仍受静态内置词典时代视角约束。"
            if lang == "zh"
            else "Historical backtest follows a publication-cutoff protocol (year <= cutoff_year only, citations disabled, automated pre-override snapshots restored). Subsequent adoption reflects corpus-local predictive utility rather than causal attribution, and remains conditioned on static built-in motif vocabularies."
        ),
    }


# ---------------------------------------------------------------------------
# Bilingual Markdown Renderer
# ---------------------------------------------------------------------------

def render_discovery_markdown(result: dict[str, Any]) -> str:
    """Render `run_discovery()` output into clean bilingual (zh/en) Markdown."""
    lang = result.get("lang", "en")
    is_zh = lang == "zh"
    sm = result.get("scale_metadata", {})

    lines = [
        f"# {'PaperLens 跨学科科研发现与证据链自检报告' if is_zh else 'PaperLens Cross-Disciplinary Discovery & Evidence-Chain Report'}",
        "",
        f"- **{'目标学科画像' if is_zh else 'Target Profile'}**: `{result.get('target_profile') or '-'}`",
        f"- **{'语料规模' if is_zh else 'Corpus Scale'}**: {sm.get('temporal_eligible_rows', 0):,} / {sm.get('total_corpus_rows', 0):,} papers | "
        f"{'候选池' if is_zh else 'Shortlist'}: {sm.get('candidate_pool_size', 0):,} (`{sm.get('retrieval_mode')}`) | "
        f"{'耗时' if is_zh else 'Elapsed'}: {sm.get('elapsed_ms', 0)} ms",
    ]
    if sm.get("as_of_year") is not None:
        lines.append(
            f"- **{'历史回溯截断年份' if is_zh else 'Historical Cutoff'}**: `year <= {sm['as_of_year']}` "
            f"(`{sm.get('historical_mode')}`, citations & post-hoc overrides disabled)"
        )
    if result.get("query"):
        lines.append(f"- **{'研究问题 / 查询' if is_zh else 'Research Query'}**: {result['query'][:240]}")
    lines.append("")

    # Pillar 2: Transfers
    tr = result.get("transfers")
    if tr:
        lines.append(f"## {'1. 跨学科 L3 结构方法迁移灵感（含 L4 可行性冲突护栏）' if is_zh else '1. Cross-Disciplinary L3 Structural Method Transfers (with L4 Guardrails)'}")
        lines.append("")
        qm = tr.get("query_motifs") or []
        if qm:
            m_str = ", ".join(f"**{m['label']}** ({m['weight']})" for m in qm[:6])
            lines.append(f"- **{'识别到的抽象数学/机制结构' if is_zh else 'Detected Structural Motifs'}**: {m_str}")
            lines.append("")
        cards = tr.get("transfer_cards") or []
        if not cards:
            lines.append(f"*{'当前语料跨学科覆盖不足，暂未匹配到可迁移方法卡片。' if is_zh else 'No cross-disciplinary transfer cards matched in current corpus.'}*")
            lines.append("")
        for idx, c in enumerate(cards, 1):
            badge = " [PURE STRUCTURAL ANALOGY]" if c["pure_structural_analogy"] else ""
            feas = c["feasibility"]
            comp = c["components"]
            lines.append(f"### {idx}. {c['source_method']} ← `{c['source_profile']}`{badge}")
            lines.append(
                f"- **Score**: **{c['score']}** (motif={comp['motif_cosine']}, role={comp['role_similarity']}, "
                f"lexical={comp['lexical_cosine']}, novelty={comp['novelty']}, rigor={comp['rigor']}) | "
                f"**{'空白分级' if is_zh else 'Gap Grade'}**: `{c['gap_grade_label']}` | "
                f"**{'可行性状态' if is_zh else 'Feasibility'}**: `{feas['status']}`"
            )
            ge = c.get("gap_evidence") or {}
            if ge.get("reason"):
                lines.append(f"- **{'空白证据依据' if is_zh else 'Gap Evidence'}**: {ge['reason']}")
            if c["shared_motifs"]:
                sm_desc = "; ".join(f"{m['label']} ({m['mapping_hint']})" for m in c["shared_motifs"][:3])
                lines.append(f"- **{'共享数学/机制结构' if is_zh else 'Shared Structural Bridge'}**: {sm_desc}")
            if feas.get("verified_alignments"):
                va_txt = "; ".join(f"[{va['rule_id']}] {va['source_evidence']}" for va in feas["verified_alignments"][:3])
                lines.append(f"- **{'已核验约束一致' if is_zh else 'Verified Constraint Alignments'}**: {va_txt}")
            if feas["assumption_conflicts"]:
                c_txt = "; ".join(f"[{cf['rule_id']}/{cf['severity']}] {cf['source_assumption']} vs. {cf['target_constraint']}" for cf in feas["assumption_conflicts"][:3])
                lines.append(f"- **{'假设冲突提醒' if is_zh else 'Assumption Conflicts'}**: {c_txt}")
            if feas.get("precautions"):
                p_txt = "; ".join(f"[{pr['rule_id']}] {pr['check_prompt']}" for pr in feas["precautions"][:2])
                lines.append(f"- **{'待人工核查假设' if is_zh else 'Assumption Checks Needed'}**: {p_txt}")
            if feas["required_adaptations"]:
                lines.append(f"- **{'必要改造' if is_zh else 'Required Adaptations'}**: {' | '.join(feas['required_adaptations'][:2])}")
            for a in c["anchors"][:2]:
                lines.append(
                    f"  - Anchor [L{a['validation_tier']} | {a['year'] or '----'}] *{a['title']}* ({a['journal'] or '-'}, DOI: `{a['doi'] or '-'}`)"
                )
            lines.append("")

    # Pillar 1: Gaps
    gaps = result.get("gaps")
    if gaps:
        lines.append(f"## {'2. 5 级研究空白与实证验证赤字矩阵' if is_zh else '2. Five-Level Epistemic Research Gaps & Validation Deficits'}")
        lines.append("")
        lines.append(f"> {gaps['epistemic_disclaimer']}")
        if gaps.get("coverage_warning"):
            lines.append(f"> ⚠️ {gaps['coverage_warning']}")
        lines.append("")
        cpg = gaps.get("cross_profile_method_gaps") or []
        if cpg:
            lines.append(f"### {'跨学科方法空白（相邻学科成熟、目标学科稀缺）' if is_zh else 'Cross-Discipline Method Gaps'}")
            lines.append("")
            lines.append("| Method Concept | Grade | Target N | Adjacent N (L3/L4) | Opportunity Score |")
            lines.append("|---|---|---:|---:|---:|")
            for g in cpg[:8]:
                lines.append(
                    f"| {g['method_label']} | {g['grade_label']} | {g['direct_target_n']} | "
                    f"{g['adjacent_total_n']} ({g['adjacent_l34_n']} / {g['adjacent_l34_pct']}%) | {g['opportunity_score']} |"
                )
            lines.append("")

        vd = gaps.get("validation_deficit_gaps") or []
        if vd:
            lines.append(f"### {'实证验证赤字方向（发文多但 L3/L4 实证比例显著偏低）' if is_zh else 'Validation-Deficit Topics'}")
            lines.append("")
            lines.append("| Primary Outcome | Papers | L3/L4 Rate (95% CI) | Profile Baseline | Fisher p |")
            lines.append("|---|---:|---:|---:|---:|")
            for v in vd[:6]:
                lines.append(
                    f"| {v['primary_outcome']} | {v['papers_n']} | {v['l34_pct']}% [{v['l34_ci95'][0]}–{v['l34_ci95'][1]}%] | "
                    f"{v['profile_baseline_l34_pct']}% | {v['fisher_p_value']} |"
                )
            lines.append("")

    # Pillar 3: Frontiers
    fr = result.get("frontiers")
    if fr and fr.get("spillovers"):
        p1, p2 = fr["periods"]["prev"], fr["periods"]["recent"]
        lines.append(f"## {'3. 跨学科前沿加速溢出方向' if is_zh else '3. Cross-Disciplinary Frontier Spillovers'} ({p1[0]}–{p1[1]} → {p2[0]}–{p2[1]})")
        lines.append("")
        lines.append("| Method Concept | Prev N → Recent N | Growth (pp) | Target Penetration | Leading Source Profiles |")
        lines.append("|---|---:|---:|---:|---|")
        for s in fr["spillovers"][:6]:
            lines.append(
                f"| {s['method_label']} | {s['prev_period_n']} → {s['recent_period_n']} | +{s['growth_pp']} pp | "
                f"{s['target_penetration_pct']}% ({s['target_recent_n']}) | {', '.join(s['leading_source_profiles'])} |"
            )
        lines.append("")

    # Pillar 4: Evidence-Chain Radar
    ev = result.get("evidence")
    if ev:
        s = ev["summary"]
        lines.append(f"## {'4. 证据链与可复现性自检雷达（人工复核线索）' if is_zh else '4. Evidence-Chain & Reproducibility Self-Check Radar'}")
        lines.append("")
        lines.append(f"> {ev['integrity_disclaimer']}")
        lines.append("")
        lines.append(
            f"- **Eligible**: {s['total_eligible']:,} (Full-text: {s['fulltext_eligible']:,}) | "
            f"**Strong-Claim + Low-Val (FT)**: {s['strong_claim_low_val_fulltext']:,} | "
            f"**High-Rigor FT Exemplars**: {s['high_rigor_fulltext_exemplars']:,}"
        )
        lines.append("")
        for cl in ev.get("screening_clues", [])[:5]:
            lines.append(
                f"- [{cl['severity'].upper()} | {cl['evidence_scope']} | L{cl['validation_tier']}] "
                f"**{cl['title']}** ({cl['year'] or '----'}) — {'; '.join(cl['tension_signals'])}"
            )
        lines.append("")

    return "\n".join(lines) + "\n"
