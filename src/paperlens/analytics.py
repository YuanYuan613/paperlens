"""Cross-domain bibliometrics, temporal trends, research-gap & journal baseline analytics.

Produces structured JSON + clean Markdown reports directly from `papers` + `paper_analyses`
(gracefully falling back to legacy `distillations` if `paper_analyses` hasn't been populated yet).
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .profiles import PROFILES
from .schema import has_table, now_iso
from .stats import g_index, h_index, pielou_evenness, quantiles, shannon_entropy, two_proportion_z_test, wilson_ci


def _load_joined_rows(conn: sqlite3.Connection) -> tuple[list[dict[str, Any]], str]:
    if has_table(conn, "paper_analyses") and conn.execute("SELECT COUNT(*) FROM paper_analyses").fetchone()[0] > 0:
        rows = conn.execute(
            """SELECT p.paper_id, p.doi, p.title, p.authors, p.year, p.journal,
                      p.journal_group, p.domain_tag, p.subtopic_tag, p.cited_by_count,
                      p.is_oa, p.fulltext_source, p.fulltext_chars,
                      pa.profile_id, pa.evidence_scope, pa.method_primary, pa.method_tags_json,
                      pa.validation_tier, pa.validation_label, pa.primary_outcome,
                      pa.theoretical_lens, pa.causal_or_design, pa.sensitivity_rigor,
                      pa.open_science_tier, pa.code_repo_detected, pa.ethics_irb_detected,
                      pa.limitations_json, pa.claim_calibration, pa.confidence
               FROM papers p
               JOIN paper_analyses pa ON p.paper_id = pa.paper_id"""
        ).fetchall()
        return [dict(r) for r in rows], "paper_analyses"

    rows = conn.execute(
        """SELECT p.paper_id, p.doi, p.title, p.authors, p.year, p.journal,
                  p.journal_group, p.domain_tag, p.subtopic_tag, p.cited_by_count,
                  p.is_oa, p.fulltext_source, p.fulltext_chars,
                  'legacy_12d' AS profile_id,
                  d.distill_source AS evidence_scope,
                  d.method_family AS method_primary,
                  '[]' AS method_tags_json,
                  d.vv_level AS validation_tier,
                  CAST(d.vv_level AS TEXT) AS validation_label,
                  d.safety_endpoint AS primary_outcome,
                  d.theoretical_anchor AS theoretical_lens,
                  d.causal_design AS causal_or_design,
                  d.sensitivity_analysis AS sensitivity_rigor,
                  d.open_science_status AS open_science_tier,
                  d.code_repo_mentioned AS code_repo_detected,
                  d.ethics_irb_mentioned AS ethics_irb_detected,
                  '[]' AS limitations_json,
                  d.claim_tone AS claim_calibration,
                  0.5 AS confidence
           FROM papers p
           JOIN distillations d ON p.paper_id = d.paper_id"""
    ).fetchall()
    return [dict(r) for r in rows], "distillations"


def _parse_json_list(val: Any) -> list[str]:
    if not val:
        return []
    if isinstance(val, list):
        return [str(x) for x in val]
    try:
        parsed = json.loads(val)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except (TypeError, ValueError):
        return []


def summarize_subset(items: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(items)
    if n == 0:
        return {"n_total": 0, "n_fulltext": 0}
    ft = [x for x in items if x.get("evidence_scope") == "fulltext" or x.get("fulltext_source") not in (None, "", "none")]
    n_ft = len(ft)

    tiers = Counter(int(x.get("validation_tier") or 0) for x in items)
    methods = Counter(x.get("method_primary") or "Unknown" for x in items)
    outcomes = Counter(x.get("primary_outcome") or "Unspecified" for x in items)
    tones = Counter(x.get("claim_calibration") or "Moderate" for x in items)
    os_ft = Counter(x.get("open_science_tier") or "Not Reported" for x in ft)
    lim_ft: Counter[str] = Counter()
    for x in ft:
        for lim in _parse_json_list(x.get("limitations_json")):
            lim_ft[lim] += 1

    years = [int(x["year"]) for x in items if x.get("year")]
    cites = [int(x.get("cited_by_count") or 0) for x in items]
    avg_conf = round(sum(float(x.get("confidence") or 0.0) for x in items) / n, 3)

    le2_n = sum(v for k, v in tiers.items() if k <= 2)
    ge3_n = sum(v for k, v in tiers.items() if k >= 3)
    le2_pct, le2_lo, le2_hi = wilson_ci(le2_n, n)
    ge3_pct, ge3_lo, ge3_hi = wilson_ci(ge3_n, n)

    code_ft_n = sum(int(x.get("code_repo_detected") or 0) for x in ft)
    if n_ft:
        code_pct, code_lo, code_hi = wilson_ci(code_ft_n, n_ft)
        code_ci = {"pct": code_pct, "lo": code_lo, "hi": code_hi, "k": code_ft_n, "n": n_ft}
    else:
        code_pct, code_ci = None, None

    return {
        "n_total": n,
        "n_fulltext": n_ft,
        "fulltext_pct": round(100.0 * n_ft / n, 1),
        "year_min": min(years) if years else None,
        "year_max": max(years) if years else None,
        "avg_citations": round(sum(cites) / n, 1),
        "citation_quantiles": quantiles(cites),
        "h_index": h_index(cites),
        "g_index": g_index(cites),
        "method_entropy_shannon_h": shannon_entropy(methods.values()),
        "method_evenness_pielou_j": pielou_evenness(methods.values()),
        "method_diversity_shannon": pielou_evenness(methods.values()),
        "avg_confidence": avg_conf,
        "validation_tier_dist": dict(sorted(tiers.items())),
        "validation_le2_pct": le2_pct,
        "validation_le2_ci": {"pct": le2_pct, "lo": le2_lo, "hi": le2_hi, "k": le2_n, "n": n},
        "validation_ge3_pct": ge3_pct,
        "validation_ge3_ci": {"pct": ge3_pct, "lo": ge3_lo, "hi": ge3_hi, "k": ge3_n, "n": n},
        "top_methods": dict(methods.most_common(6)),
        "top_outcomes": dict(outcomes.most_common(5)),
        "claim_calibration": dict(tones),
        "fulltext_open_science": dict(os_ft.most_common(5)),
        "fulltext_code_repo_pct": code_pct,
        "fulltext_code_repo_ci": code_ci,
        "fulltext_top_limitations": dict(lim_ft.most_common(8)),
    }


def compute_corpus_analytics(
    conn: sqlite3.Connection,
    *,
    profile_filter: str | None = None,
    journal_filter: str | None = None,
) -> dict[str, Any]:
    rows, source_table = _load_joined_rows(conn)
    if profile_filter:
        rows = [r for r in rows if r["profile_id"] == profile_filter]
    if journal_filter:
        jf = journal_filter.lower()
        rows = [
            r for r in rows
            if jf in (r.get("journal") or "").lower() or jf in (r.get("journal_group") or "").lower()
        ]

    by_profile: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_journal: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_year: dict[int, list[dict[str, Any]]] = defaultdict(list)
    method_by_period: dict[str, Counter[str]] = {"2019_2022": Counter(), "2023_2026": Counter()}
    co_occurrence: Counter[tuple[str, str]] = Counter()

    # Normalize venue name case-insensitively (e.g. "Safety Science" vs "Safety science")
    venue_display: dict[str, str] = {}
    for r in rows:
        by_profile[r["profile_id"]].append(r)
        jn = (r.get("journal") or "").strip()
        if jn:
            key = jn.lower()
            # Prefer Title Case / mixed case over all-lowercase variants
            if key not in venue_display or (jn != jn.lower() and venue_display[key] == venue_display[key].lower()):
                venue_display[key] = jn
            by_journal[key].append(r)
        yr = r.get("year")
        if yr and 1900 <= int(yr) <= 2030:
            y = int(yr)
            by_year[y].append(r)
            if 2019 <= y <= 2022:
                method_by_period["2019_2022"][r["method_primary"]] += 1
            elif 2023 <= y <= 2026:
                method_by_period["2023_2026"][r["method_primary"]] += 1

        tags = _parse_json_list(r.get("method_tags_json"))
        for i in range(len(tags)):
            for j in range(i + 1, len(tags)):
                pair = tuple(sorted((tags[i], tags[j])))
                co_occurrence[pair] += 1

    # Compute emerging vs stable methods (2023-2026 share minus 2019-2022 share)
    n_old = sum(method_by_period["2019_2022"].values()) or 1
    n_new = sum(method_by_period["2023_2026"].values()) or 1
    method_shifts = []
    all_methods = set(method_by_period["2019_2022"]) | set(method_by_period["2023_2026"])
    for m in all_methods:
        old_n = method_by_period["2019_2022"][m]
        new_n = method_by_period["2023_2026"][m]
        if old_n + new_n < 10:
            continue
        zres = two_proportion_z_test(new_n, n_new, old_n, n_old)
        method_shifts.append(
            {
                "method": m,
                "count_2019_2022": old_n,
                "count_2023_2026": new_n,
                "share_delta_pp": zres["diff_pp"] or 0.0,
                "z_stat": zres["z"],
                "p_value": zres["p_value"],
                "fisher_p_value": zres.get("fisher_p_value"),
                "recommended_test": zres.get("recommended_test"),
                "small_sample_warning": bool(zres.get("small_sample_warning")),
            }
        )
    method_shifts.sort(key=lambda x: -x["share_delta_pp"])

    # Research gap matrix: high-volume profiles/methods with low open-code or low high-tier validation
    gaps = []
    for prof_id, items in sorted(by_profile.items(), key=lambda kv: -len(kv[1])):
        summary = summarize_subset(items)
        gaps.append(
            {
                "profile_id": prof_id,
                "display_name": PROFILES[prof_id].display_name if prof_id in PROFILES else prof_id,
                "n_total": summary["n_total"],
                "n_fulltext": summary["n_fulltext"],
                "fulltext_code_repo_pct": summary["fulltext_code_repo_pct"],
                "validation_ge3_pct": summary["validation_ge3_pct"],
                "top_limitation": next(iter(summary["fulltext_top_limitations"]), "none"),
            }
        )

    # Top venues (>= 15 papers, or top 12 if smaller dataset)
    min_venue = 15 if len(rows) >= 300 else 2
    top_venues = {
        venue_display[key]: summarize_subset(items)
        for key, items in sorted(by_journal.items(), key=lambda kv: -len(kv[1]))
        if len(items) >= min_venue
    }
    top_venues = dict(list(top_venues.items())[:15])

    # Year trend for last 10 years
    recent_years = sorted(y for y in by_year if y >= 2016)
    yearly_trend = [
        {
            "year": y,
            "papers": len(by_year[y]),
            "fulltext": sum(1 for x in by_year[y] if x.get("evidence_scope") == "fulltext"),
            "code_repo_fulltext": sum(
                1
                for x in by_year[y]
                if x.get("evidence_scope") == "fulltext" and int(x.get("code_repo_detected") or 0) == 1
            ),
        }
        for y in recent_years
    ]

    # Aggregate multi-dimension quality scores from paper_dimensions (if populated)
    dimensions_summary: dict[str, Any] = {}
    if has_table(conn, "paper_dimensions") and rows:
        paper_id_set = {r["paper_id"] for r in rows}
        profile_by_pid = {r["paper_id"]: r["profile_id"] for r in rows}
        dim_rows = conn.execute(
            "SELECT paper_id, framework_id, dim_key, dim_label, score, max_score FROM paper_dimensions"
        ).fetchall()
        by_fw_all: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
        by_fw_prof: dict[str, dict[str, dict[str, list[float]]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
        dim_labels: dict[tuple[str, str], str] = {}
        dim_max: dict[tuple[str, str], float] = {}
        for dr in dim_rows:
            pid = dr["paper_id"]
            if pid not in paper_id_set:
                continue
            fw = dr["framework_id"]
            dk = dr["dim_key"]
            sc = float(dr["score"])
            mx = float(dr["max_score"] or 5.0)
            by_fw_all[fw][dk].append(sc)
            by_fw_prof[fw][profile_by_pid[pid]][dk].append(sc)
            dim_labels[(fw, dk)] = dr["dim_label"] or dk
            dim_max[(fw, dk)] = mx

        for fw, dmap in by_fw_all.items():
            axes = []
            for dk, vals in dmap.items():
                mx = dim_max[(fw, dk)] or 5.0
                mean_v = round(sum(vals) / len(vals), 2)
                axes.append(
                    {
                        "key": dk,
                        "label": dim_labels[(fw, dk)],
                        "mean": mean_v,
                        "max_score": mx,
                        "pct": round(100.0 * mean_v / mx, 1),
                        "n": len(vals),
                    }
                )
            by_prof_means: dict[str, dict[str, float]] = {}
            for prof_id, pdmap in by_fw_prof[fw].items():
                by_prof_means[prof_id] = {
                    dk: round(sum(vals) / len(vals), 2) for dk, vals in pdmap.items()
                }
            dimensions_summary[fw] = {"axes": axes, "by_profile": by_prof_means}

    return {
        "generated_at": now_iso(),
        "source_table": source_table,
        "filters": {"profile": profile_filter, "journal": journal_filter},
        "overall": summarize_subset(rows),
        "by_profile": {
            k: summarize_subset(v)
            for k, v in sorted(by_profile.items(), key=lambda kv: -len(kv[1]))
        },
        "top_venues": top_venues,
        "yearly_trend": yearly_trend,
        "method_shifts": method_shifts[:12],
        "method_co_occurrence": [
            {"pair": list(pair), "count": cnt} for pair, cnt in co_occurrence.most_common(12)
        ],
        "research_gaps": gaps,
        "dimensions": dimensions_summary,
    }


def render_analytics_markdown(report: dict[str, Any]) -> str:
    ov = report["overall"]
    lines = [
        "# PaperLens Multi-Domain Corpus Analytics Report",
        "",
        f"- **Generated at**: `{report['generated_at']}`",
        f"- **Source layer**: `{report['source_table']}`",
        f"- **Total papers**: **{ov['n_total']:,}** | **Full-text analyzed**: **{ov['n_fulltext']:,}** ({ov.get('fulltext_pct', 0)}%)",
        f"- **Year span**: {ov.get('year_min') or '-'}–{ov.get('year_max') or '-'} | **h-index / g-index**: **{ov.get('h_index', 0)} / {ov.get('g_index', 0)}** | **Median citations (IQR)**: {ov.get('citation_quantiles', {}).get('median', 0)} ({ov.get('citation_quantiles', {}).get('iqr', 0)}) | **Method Entropy H' / Evenness J'**: {ov.get('method_entropy_shannon_h', 0)} / {ov.get('method_evenness_pielou_j', ov.get('method_diversity_shannon', 0))}",
        "",
        "---",
        "",
        "## 1. Domain Profile Breakdown (with Wilson 95% CI)",
        "",
        "| Profile | Papers | Full-Text | h-index | Tier >= L3 [95% CI] | FT Open-Code [95% CI] | Dominant Method |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for pid, st in report["by_profile"].items():
        name = PROFILES[pid].display_name if pid in PROFILES else pid
        top_m = next(iter(st.get("top_methods", {})), "-")
        g_ci = st.get("validation_ge3_ci", {"pct": st["validation_ge3_pct"], "lo": 0, "hi": 0})
        c_ci = st.get("fulltext_code_repo_ci")
        code_s = f"{c_ci['pct']}% [{c_ci['lo']}–{c_ci['hi']}%]" if c_ci else "—"
        lines.append(
            f"| {name} (`{pid}`) | {st['n_total']:,} | {st['n_fulltext']:,} | {st.get('h_index', 0)} | "
            f"{g_ci['pct']}% [{g_ci['lo']}–{g_ci['hi']}%] | {code_s} | {top_m} |"
        )

    if report["top_venues"]:
        lines += [
            "",
            "## 2. Empirical Venue Baselines (Top Journals / Venues)",
            "",
            "| Venue | Papers | Full-Text | h-index | Tier <= L2 [95% CI] | FT Open-Code [95% CI] | Top Admitted Limitation |",
            "|---|---:|---:|---:|---:|---:|---|",
        ]
        for venue, st in report["top_venues"].items():
            l_ci = st.get("validation_le2_ci", {"pct": st["validation_le2_pct"], "lo": 0, "hi": 0})
            c_ci = st.get("fulltext_code_repo_ci")
            code_s = f"{c_ci['pct']}% [{c_ci['lo']}–{c_ci['hi']}%]" if c_ci else "—"
            top_lim = next(iter(st.get("fulltext_top_limitations", {})), "—")
            lines.append(
                f"| {venue[:55]} | {st['n_total']} | {st['n_fulltext']} | {st.get('h_index', 0)} | "
                f"{l_ci['pct']}% [{l_ci['lo']}–{l_ci['hi']}%] | {code_s} | `{top_lim}` |"
            )

    if report["method_shifts"]:
        lines += [
            "",
            "## 3. Emerging Methodological Trends (2023–2026 vs. 2019–2022, z-Test & Fisher Exact)",
            "",
            "| Method Family | 2019–2022 | 2023–2026 | Share Shift (pp) | z | p (z-test) | p (Fisher exact) |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for row in report["method_shifts"][:10]:
            sign = "+" if row["share_delta_pp"] >= 0 else ""
            pv = row.get("p_value")
            p_str = "<0.0001" if (pv is not None and pv < 0.0001) else (f"{pv:.4f}" if pv is not None else "—")
            fpv = row.get("fisher_p_value")
            fp_str = "<0.0001" if (fpv is not None and fpv < 0.0001) else (f"{fpv:.4f}" if fpv is not None else "—")
            warn = " *" if row.get("small_sample_warning") else ""
            lines.append(
                f"| {row['method']} | {row['count_2019_2022']} | {row['count_2023_2026']} | "
                f"{sign}{row['share_delta_pp']} | {row.get('z_stat', '—')} | {p_str}{warn} | {fp_str} |"
            )
        if any(r.get("small_sample_warning") for r in report["method_shifts"][:10]):
            lines.append("")
            lines.append("*\\* Small-sample warning ($n < 30$ or expected cell $< 5$): rely on exact two-sided Fisher's test $p$-value.*")

    if report["method_co_occurrence"]:
        lines += [
            "",
            "## 4. Cross-Method Combinations (Most Frequent Method Pairs)",
            "",
            "| Method Pair | Co-occurring Papers |",
            "|---|---:|",
        ]
        for item in report["method_co_occurrence"][:10]:
            lines.append(f"| {item['pair'][0]} + {item['pair'][1]} | {item['count']} |")

    if report["yearly_trend"]:
        lines += [
            "",
            "## 5. Publication & Open-Code Trajectory (2016+)",
            "",
            "| Year | Papers | Full-Text | Full-Text w/ Public Code Repo |",
            "|---:|---:|---:|---:|",
        ]
        for y in report["yearly_trend"]:
            lines.append(
                f"| {y['year']} | {y['papers']} | {y['fulltext']} | {y['code_repo_fulltext']} |"
            )

    lines += [
        "",
        "## 6. Research & Reproducibility Gap Matrix",
        "",
        "| Domain Profile | Papers | Full-Text | FT Code Repo (%) | High-Tier Validation >= L3 (%) | Most Common Limitation |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for g in report["research_gaps"]:
        code_s = f"{g['fulltext_code_repo_pct']}%" if g["fulltext_code_repo_pct"] is not None else "—"
        lines.append(
            f"| {g['display_name']} | {g['n_total']:,} | {g['n_fulltext']:,} | {code_s} | "
            f"{g['validation_ge3_pct']}% | `{g['top_limitation']}` |"
        )

    return "\n".join(lines) + "\n"


def save_analytics_outputs(
    report: dict[str, Any], out_dir: Path, *, prefix: str = "corpus_analytics"
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{prefix}.json"
    md_path = out_dir / f"{prefix}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_analytics_markdown(report), encoding="utf-8")
    return json_path, md_path
