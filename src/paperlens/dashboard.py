"""Zero-CDN, standalone bilingual (English / Chinese) interactive HTML research observatory.

Exports a self-contained single HTML file with:
  - Full English (`lang="en"`) and Chinese (`lang="zh"`) interface localization
  - KPI cards (papers, full-text coverage, h-index/g-index, open-code rate w/ 95% Wilson CI, Pielou's J' & Shannon H')
  - 4 inline SVG scientific charts:
      1. Domain Profile Distribution
      2. Publication & Open-Code Trajectory
      3. Validation Tier (L0-L4) Stacked Distribution across Domains
      4. Top Research Method Families
  - Empirical Venue Baselines table with Wilson 95% confidence intervals
  - Live client-side faceted literature explorer (keyword, profile, tier, fulltext, open-code, sort)
  - One-click BibTeX copy and one-click CSV download right inside the browser
"""
from __future__ import annotations

import html
import json
import math
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

from .analytics import compute_corpus_analytics
from .profiles import PROFILES
from .schema import has_table

DIM_ZH: dict[str, str] = {
    "empirical_validation": "实证验证强度",
    "open_reproducibility": "开源与可复现性",
    "methodological_rigor": "敏感性与稳健性",
    "theoretical_anchoring": "理论框架锚定",
    "causal_study_design": "因果/研究设计",
    "transparency_calibration": "透明度与局限披露",
}

PROFILE_ZH: dict[str, str] = {
    "safety_evacuation": "安全科学、人群疏散与医院运营",
    "ai_cs_systems": "人工智能、大模型与计算机系统",
    "math_stat_numerical": "统计建模、数值分析、运筹与控制",
    "philosophy_ethics": "风险伦理、哲学与科技治理",
    "interdisciplinary_science": "地球、城市、能源与复杂系统",
    "biomedicine_clinical": "生物医学与临床试验",
    "economics_causal": "经济学与因果推断",
    "materials_chemistry": "材料科学与化学储能",
    "psychology_education": "心理学、认知科学与教育学",
    "management_business": "管理学、商科与信息系统",
    "engineering_energy_robotics": "机械、机器人与能源工程",
    "environmental_climate": "环境科学、气候与遥感",
    "law_public_policy": "法学、政治学与公共政策",
}

PROFILE_EN_EXTRA: dict[str, str] = {
    "biomedicine_clinical": "Biomedicine & Clinical Trials",
    "economics_causal": "Economics, Econometrics & Causal Inference",
    "materials_chemistry": "Materials Science & Chemistry",
    "psychology_education": "Psychology, Cognitive Science & Education",
    "management_business": "Management, Marketing & Information Systems",
    "engineering_energy_robotics": "Mechanical, Robotics, Electrical & Energy Engineering",
    "environmental_climate": "Environmental Science, Climate & Sustainability",
    "law_public_policy": "Law, Political Science & Public Policy",
}

I18N: dict[str, dict[str, str]] = {
    "en": {
        "html_lang": "en",
        "default_title": "PaperLens Research Observatory",
        "subtitle": "Generated {ts} · Offline Zero-CDN Scientific Dashboard · Powered by PaperLens",
        "kpi_papers": "Total Papers",
        "kpi_years": "Years {ymin}–{ymax}",
        "kpi_ft": "Full-Text Analyzed",
        "kpi_ft_sub": "{pct}% coverage · mean conf {conf}",
        "kpi_impact": "Corpus Impact",
        "kpi_impact_sub": "Median cites {med} (IQR {iqr})",
        "kpi_code": "Open-Code Rate (FT)",
        "kpi_code_na": "N/A",
        "kpi_code_na_sub": "Metadata-only corpus",
        "kpi_ci": "95% CI [{lo}–{hi}%]",
        "kpi_div": "Method Evenness (J')",
        "kpi_div_sub": "Pielou's J' [0–1] · Shannon H' = {h}",
        "chart_domains": "Domain Profile Distribution",
        "chart_years": "Publication & Open-Code Trajectory",
        "legend_all": "All papers",
        "legend_code": "Full-text with public code repo",
        "chart_tiers": "Validation Tier (L0–L4) Structure by Domain",
        "chart_methods": "Top Research Method Families",
        "chart_radar": "Multi-Dimension Rigor Profile (paper_dimensions · 0–5)",
        "radar_overall": "Corpus Mean",
        "radar_sub": "Framework: {fw} · Standardized mean scores across {n} dimensions",
        "sec_venues": "Empirical Venue Baselines (Wilson 95% CI)",
        "th_venue": "Venue",
        "th_papers": "Papers",
        "th_ft": "Full-Text",
        "th_h": "h-index",
        "th_le2": "Tier ≤ L2 (95% CI)",
        "th_ge3": "Tier ≥ L3 (95% CI)",
        "th_code": "FT Open-Code (95% CI)",
        "sec_explorer": "Interactive Literature Explorer",
        "search_ph": "Filter by title, journal, method, outcome, or author...",
        "all_profiles": "All Profiles",
        "any_tier": "Any Tier",
        "sort_cites": "Sort: Citations ↓",
        "sort_year": "Sort: Year ↓",
        "sort_tier": "Sort: Tier ↓",
        "chk_ft": "Full-text only",
        "chk_code": "Open code only",
        "btn_bib": "Copy Filtered BibTeX",
        "btn_csv": "Download Filtered CSV",
        "th_year": "Year",
        "th_title": "Title & First Author",
        "th_prof_meth": "Profile / Method",
        "th_tier": "Tier",
        "th_cites": "Cites",
        "shown_fmt": "({n} matched, displaying top {shown})",
        "copied_fmt": "Copied {n} BibTeX entries to clipboard.",
        "footer": "PaperLens Offline Observatory · Loaded top {n} records · Zero external CDNs or trackers",
        "no_data": "No data available",
    },
    "zh": {
        "html_lang": "zh-CN",
        "default_title": "PaperLens 科研文献可视化分析看板",
        "subtitle": "生成时间：{ts} · 纯离线零外链交互式科研可视化工具 · Powered by PaperLens",
        "kpi_papers": "文献总数",
        "kpi_years": "年份跨度 {ymin}–{ymax}",
        "kpi_ft": "本地全文解析数",
        "kpi_ft_sub": "全文覆盖率 {pct}% · 平均置信度 {conf}",
        "kpi_impact": "文献库影响力",
        "kpi_impact_sub": "被引中位数 {med}（四分位距 IQR {iqr}）",
        "kpi_code": "全文开源代码率",
        "kpi_code_na": "暂无全文",
        "kpi_code_na_sub": "当前为纯公开题录库",
        "kpi_ci": "Wilson 95% 置信区间 [{lo}–{hi}%]",
        "kpi_div": "方法均匀度 (Pielou J')",
        "kpi_div_sub": "归一化多样性 J' [0–1] · 香农熵 H' = {h}",
        "chart_domains": "各研究领域文献分布",
        "chart_years": "历年发文量与开源代码演进趋势",
        "legend_all": "全部文献",
        "legend_code": "含公开代码仓库（全文检出）",
        "chart_tiers": "各学科验证等级（L0–L4）结构占比",
        "chart_methods": "高频核心研究方法家族 Top 8",
        "chart_radar": "多维科研质量与稳健性雷达图（paper_dimensions · 0–5 分）",
        "radar_overall": "全库均值",
        "radar_sub": "评估框架：{fw} · 覆盖 {n} 个标准化维度均值",
        "sec_venues": "重点顶刊实证方法学基线（附 Wilson 95% 置信区间）",
        "th_venue": "期刊 / 会议",
        "th_papers": "篇数",
        "th_ft": "全文数",
        "th_h": "h 指数",
        "th_le2": "L0–L2 占比 (95% CI)",
        "th_ge3": "L3–L4 占比 (95% CI)",
        "th_code": "全文开源率 (95% CI)",
        "sec_explorer": "交互式文献检索与多维筛选台",
        "search_ph": "输入关键词实时筛选标题、期刊、方法、指标或作者（支持空格多词）...",
        "all_profiles": "全部研究领域",
        "any_tier": "全部验证等级",
        "sort_cites": "排序：被引数 ↓",
        "sort_year": "排序：年份 ↓",
        "sort_tier": "排序：验证等级 ↓",
        "chk_ft": "仅看有本地全文",
        "chk_code": "仅看含公开代码",
        "btn_bib": "一键复制 BibTeX",
        "btn_csv": "导出当前筛选 CSV",
        "th_year": "年份",
        "th_title": "标题与第一作者",
        "th_prof_meth": "领域画像 / 核心方法",
        "th_tier": "验证级",
        "th_cites": "被引",
        "shown_fmt": "（命中 {n} 篇，当前展示前 {shown} 篇）",
        "copied_fmt": "已复制 {n} 条 BibTeX 引文到剪贴板。",
        "footer": "PaperLens 纯离线科研可视化看板 · 已载入前 {n} 篇核心文献 · 无外部 CDN 或数据上传",
        "no_data": "暂无数据",
    },
}


def _profile_label(pid: str, lang: str) -> str:
    if lang == "zh":
        return PROFILE_ZH.get(pid, pid)
    if pid in PROFILES:
        return PROFILES[pid].display_name
    return PROFILE_EN_EXTRA.get(pid, pid)


def _load_browser_records(conn: sqlite3.Connection, max_rows: int = 1200) -> list[dict[str, Any]]:
    use_v2 = has_table(conn, "paper_analyses") and conn.execute("SELECT COUNT(*) FROM paper_analyses").fetchone()[0] > 0
    if use_v2:
        rows = conn.execute(
            """SELECT p.paper_id, p.doi, p.year, p.journal, p.title, p.authors,
                      p.cited_by_count, p.fulltext_source,
                      pa.profile_id, pa.evidence_scope, pa.method_primary,
                      pa.validation_tier, pa.primary_outcome, pa.open_science_tier,
                      pa.code_repo_detected, pa.claim_calibration, pa.confidence
               FROM papers p
               JOIN paper_analyses pa ON p.paper_id = pa.paper_id
               ORDER BY p.cited_by_count DESC, p.year DESC
               LIMIT ?""",
            (int(max_rows),),
        ).fetchall()
    else:
        rows = conn.execute(
            """SELECT p.paper_id, p.doi, p.year, p.journal, p.title, p.authors,
                      p.cited_by_count, p.fulltext_source,
                      'unclassified' AS profile_id, p.fulltext_source AS evidence_scope,
                      '' AS method_primary, 0 AS validation_tier, '' AS primary_outcome,
                      '' AS open_science_tier, 0 AS code_repo_detected, '' AS claim_calibration,
                      0.0 AS confidence
               FROM papers p
               ORDER BY p.cited_by_count DESC, p.year DESC
               LIMIT ?""",
            (int(max_rows),),
        ).fetchall()

    out = []
    for r in rows:
        au = (r["authors"] or "").split(";")[0].strip()
        out.append(
            {
                "id": r["paper_id"],
                "doi": r["doi"] or "",
                "y": r["year"] or 0,
                "j": (r["journal"] or "")[:48],
                "t": (r["title"] or "")[:160],
                "a": au[:48],
                "c": int(r["cited_by_count"] or 0),
                "ft": 1 if r["evidence_scope"] == "fulltext" else 0,
                "p": r["profile_id"] or "",
                "m": (r["method_primary"] or "")[:48],
                "l": int(r["validation_tier"] or 0),
                "o": (r["primary_outcome"] or "")[:60],
                "code": int(r["code_repo_detected"] or 0),
                "conf": round(float(r["confidence"] or 0.0), 2),
            }
        )
    return out


def _svg_horizontal_bars(items: list[tuple[str, int, str]], width: int = 560, label_x: int = 215) -> str:
    if not items:
        return "<p class='muted'>—</p>"
    max_val = max(v for _, v, _ in items) or 1
    row_h = 34
    height = len(items) * row_h + 16
    bar_w = width - label_x - 64
    parts = [f"<svg viewBox='0 0 {width} {height}' width='100%' role='img'>"]
    for idx, (label, val, color) in enumerate(items):
        y = 10 + idx * row_h
        w = max(4, int(bar_w * (val / max_val)))
        short_lbl = (label[:27] + "…") if len(label) > 28 else label
        lbl = html.escape(short_lbl)
        parts.append(
            f"<text x='{label_x - 10}' y='{y + 16}' text-anchor='end' font-size='11.5' fill='#334155'>{lbl}</text>"
            f"<rect x='{label_x}' y='{y + 4}' width='{w}' height='18' rx='4' fill='{color}' />"
            f"<text x='{label_x + w + 8}' y='{y + 17}' font-size='12' font-weight='600' fill='#0f172a'>{val:,}</text>"
        )
    parts.append("</svg>")
    return "".join(parts)


def _svg_stacked_tiers(by_profile: dict[str, dict[str, Any]], lang: str, width: int = 560) -> str:
    if not by_profile:
        return "<p class='muted'>—</p>"
    colors = {0: "#cbd5e1", 1: "#93c5fd", 2: "#38bdf8", 3: "#0284c7", 4: "#0f766e"}
    row_h = 34
    label_x = 205
    bar_w = width - label_x - 20
    height = len(by_profile) * row_h + 36

    parts = [f"<svg viewBox='0 0 {width} {height}' width='100%' role='img'>"]
    # Legend row
    lx = label_x
    for t in range(5):
        parts.append(
            f"<rect x='{lx}' y='4' width='10' height='10' rx='2' fill='{colors[t]}'/>"
            f"<text x='{lx + 14}' y='13' font-size='11' fill='#475569'>L{t}</text>"
        )
        lx += 48

    for idx, (pid, st) in enumerate(by_profile.items()):
        y = 26 + idx * row_h
        raw_lbl = _profile_label(pid, lang)
        short_lbl = (raw_lbl[:23] + "…") if len(raw_lbl) > 24 else raw_lbl
        lbl = html.escape(short_lbl)
        parts.append(f"<text x='{label_x - 10}' y='{y + 15}' text-anchor='end' font-size='11.5' fill='#334155'>{lbl}</text>")
        dist = st.get("validation_tier_dist") or {}
        tot = sum(dist.values()) or 1
        cur_x = float(label_x)
        for t in range(5):
            cnt = dist.get(t, dist.get(str(t), 0))
            if cnt <= 0:
                continue
            seg_w = bar_w * (cnt / tot)
            pct = round(100.0 * cnt / tot, 1)
            parts.append(
                f"<rect x='{cur_x:.1f}' y='{y + 3}' width='{max(seg_w, 1.0):.1f}' height='18' fill='{colors[t]}'>"
                f"<title>L{t}: {cnt} ({pct}%)</title></rect>"
            )
            if seg_w >= 30:
                txt_col = "#0f172a" if t <= 1 else "#ffffff"
                parts.append(
                    f"<text x='{cur_x + seg_w / 2:.1f}' y='{y + 15}' text-anchor='middle' font-size='10' font-weight='600' fill='{txt_col}'>{int(round(pct))}%</text>"
                )
            cur_x += seg_w
    parts.append("</svg>")
    return "".join(parts)


def _svg_yearly_bars(yearly: list[dict[str, Any]], width: int = 560, height: int = 200) -> str:
    if not yearly:
        return "<p class='muted'>—</p>"
    data = yearly[-11:]
    max_p = max(d["papers"] for d in data) or 1
    pad_l, pad_r, pad_t, pad_b = 36, 16, 18, 30
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    step = plot_w / max(len(data), 1)
    bw = max(10, min(32, step * 0.62))

    parts = [f"<svg viewBox='0 0 {width} {height}' width='100%' role='img'>"]
    parts.append(
        f"<line x1='{pad_l}' y1='{pad_t + plot_h}' x2='{width - pad_r}' y2='{pad_t + plot_h}' stroke='#cbd5e1' stroke-width='1'/>"
    )
    for idx, d in enumerate(data):
        cx = pad_l + idx * step + step / 2
        h_tot = max(2, int(plot_h * (d["papers"] / max_p)))
        h_code = int(plot_h * (d["code_repo_fulltext"] / max_p))
        x = cx - bw / 2
        y_tot = pad_t + plot_h - h_tot
        y_code = pad_t + plot_h - h_code
        parts.append(
            f"<rect x='{x:.1f}' y='{y_tot:.1f}' width='{bw:.1f}' height='{h_tot:.1f}' rx='3' fill='#94a3b8' opacity='0.55'/>"
        )
        if h_code > 0:
            parts.append(
                f"<rect x='{x:.1f}' y='{y_code:.1f}' width='{bw:.1f}' height='{h_code:.1f}' rx='3' fill='#0ea5e9'/>"
            )
        parts.append(
            f"<text x='{cx:.1f}' y='{y_tot - 4:.1f}' text-anchor='middle' font-size='10' fill='#334155'>{d['papers']}</text>"
            f"<text x='{cx:.1f}' y='{height - 10}' text-anchor='middle' font-size='11' fill='#475569'>{d['year']}</text>"
        )
    parts.append("</svg>")
    return "".join(parts)


def _svg_radar_chart(
    dim_data: dict[str, Any],
    lang: str,
    palette: dict[str, str],
    width: int = 920,
    height: int = 310,
) -> tuple[str, str]:
    """Render an inline SVG multi-dimension radar chart comparing corpus mean + top 3 domains."""
    if not dim_data:
        return "<p class='muted'>—</p>", ""
    fw_id = "paperlens_6d" if "paperlens_6d" in dim_data else next(iter(dim_data))
    fw = dim_data[fw_id]
    axes = fw.get("axes") or []
    if len(axes) < 3:
        return "<p class='muted'>—</p>", ""

    cx, cy = 275.0, 158.0
    radius = 104.0
    n_axes = len(axes)
    angles = [-math.pi / 2 + 2.0 * math.pi * i / n_axes for i in range(n_axes)]

    parts = [f"<svg viewBox='0 0 {width} {height}' width='100%' role='img'>"]

    # Concentric grid polygons (20%, 40%, 60%, 80%, 100%) + radial ticks
    for idx_lvl, level in enumerate((0.2, 0.4, 0.6, 0.8, 1.0), 1):
        pts = " ".join(
            f"{cx + radius * level * math.cos(a):.1f},{cy + radius * level * math.sin(a):.1f}"
            for a in angles
        )
        parts.append(f"<polygon points='{pts}' fill='none' stroke='#e2e8f0' stroke-width='1.1'/>")
        parts.append(
            f"<text x='{cx + 5:.1f}' y='{cy - radius * level + 3:.1f}' font-size='9.5' fill='#94a3b8'>{idx_lvl}</text>"
        )

    # Axis spokes + clean non-overlapping labels
    for ax, a in zip(axes, angles):
        x2 = cx + radius * math.cos(a)
        y2 = cy + radius * math.sin(a)
        parts.append(f"<line x1='{cx:.1f}' y1='{cy:.1f}' x2='{x2:.1f}' y2='{y2:.1f}' stroke='#cbd5e1' stroke-width='1.1'/>")
        lx = cx + (radius + 20) * math.cos(a)
        ly = cy + (radius + 20) * math.sin(a)
        anchor = "middle" if abs(math.cos(a)) < 0.25 else ("start" if math.cos(a) > 0 else "end")
        lbl_raw = DIM_ZH.get(ax["key"], ax["label"]) if lang == "zh" else ax["label"]
        lbl_short = (lbl_raw[:25] + "…") if len(lbl_raw) > 26 else lbl_raw
        parts.append(
            f"<text x='{lx:.1f}' y='{ly + 4:.1f}' text-anchor='{anchor}' font-size='12' font-weight='600' fill='#334155'>{html.escape(lbl_short)}</text>"
        )

    # Top 3 profiles overlay (light dashed/tinted polygons)
    by_prof = fw.get("by_profile") or {}
    top_profs = list(by_prof.items())[:3]
    legend_items: list[tuple[str, str]] = []
    for pid, pmap in top_profs:
        col = palette.get(pid, "#64748b")
        pts_list = []
        for ax, a in zip(axes, angles):
            mx = float(ax.get("max_score") or 5.0)
            frac = max(0.04, min(1.0, float(pmap.get(ax["key"], 0.0)) / mx))
            pts_list.append(f"{cx + radius * frac * math.cos(a):.1f},{cy + radius * frac * math.sin(a):.1f}")
        parts.append(
            f"<polygon points='{' '.join(pts_list)}' fill='{col}' fill-opacity='0.07' stroke='{col}' stroke-width='1.6' stroke-dasharray='5 3'/>"
        )
        legend_items.append((_profile_label(pid, lang), col))

    # Corpus mean polygon (bold foreground)
    mean_pts = []
    for ax, a in zip(axes, angles):
        mx = float(ax.get("max_score") or 5.0)
        frac = max(0.04, min(1.0, float(ax["mean"]) / mx))
        px = cx + radius * frac * math.cos(a)
        py = cy + radius * frac * math.sin(a)
        mean_pts.append(f"{px:.1f},{py:.1f}")
    parts.append(
        f"<polygon points='{' '.join(mean_pts)}' fill='#0284c7' fill-opacity='0.22' stroke='#0284c7' stroke-width='2.6'/>"
    )
    for ax, a in zip(axes, angles):
        mx = float(ax.get("max_score") or 5.0)
        frac = max(0.04, min(1.0, float(ax["mean"]) / mx))
        px = cx + radius * frac * math.cos(a)
        py = cy + radius * frac * math.sin(a)
        parts.append(
            f"<circle cx='{px:.1f}' cy='{py:.1f}' r='4.2' fill='#0284c7' stroke='#ffffff' stroke-width='1.2'>"
            f"<title>{html.escape(ax['label'])}: {ax['mean']}/{mx}</title></circle>"
        )

    # Subtle vertical divider + right-side numeric summary panel
    parts.append(f"<line x1='530' y1='20' x2='530' y2='{height - 20}' stroke='#e2e8f0' stroke-width='1'/>")
    rx = 556
    ry = 36
    overall_lbl = I18N[lang]["radar_overall"]
    parts.append(f"<rect x='{rx}' y='{ry - 10}' width='13' height='13' rx='3' fill='#0284c7'/>")
    parts.append(f"<text x='{rx + 20}' y='{ry + 1}' font-size='13' font-weight='700' fill='#0f172a'>{html.escape(overall_lbl)}</text>")
    ry += 25
    for lbl, col in legend_items:
        short = (lbl[:32] + "…") if len(lbl) > 33 else lbl
        parts.append(f"<line x1='{rx}' y1='{ry - 3}' x2='{rx + 14}' y2='{ry - 3}' stroke='{col}' stroke-width='2.2' stroke-dasharray='4 2'/>")
        parts.append(f"<text x='{rx + 20}' y='{ry + 1}' font-size='12' fill='#475569'>{html.escape(short)}</text>")
        ry += 21

    ry += 10
    parts.append(f"<line x1='{rx}' y1='{ry - 12}' x2='{width - 20}' y2='{ry - 12}' stroke='#f1f5f9' stroke-width='1'/>")
    for ax in axes:
        lbl_raw = DIM_ZH.get(ax["key"], ax["label"]) if lang == "zh" else ax["label"]
        short = (lbl_raw[:25] + "…") if len(lbl_raw) > 26 else lbl_raw
        pct_bar = max(2.0, min(90.0, 90.0 * (float(ax["mean"]) / float(ax.get("max_score") or 5.0))))
        parts.append(
            f"<text x='{rx}' y='{ry + 2}' font-size='12' fill='#334155'>{html.escape(short)}</text>"
            f"<rect x='{width - 175}' y='{ry - 8}' width='90' height='10' rx='5' fill='#e2e8f0'/>"
            f"<rect x='{width - 175}' y='{ry - 8}' width='{pct_bar:.1f}' height='10' rx='5' fill='#0284c7'/>"
            f"<text x='{width - 18}' y='{ry + 2}' text-anchor='end' font-size='12' font-weight='700' fill='#0f172a'>{ax['mean']:.2f} / {ax['max_score']:.0f}</text>"
        )
        ry += 25

    parts.append("</svg>")
    return "".join(parts), fw_id


def build_dashboard_html(
    conn: sqlite3.Connection,
    *,
    title: str | None = None,
    max_rows: int = 1200,
    lang: str = "en",
) -> str:
    loc = I18N["zh"] if lang.lower().startswith("zh") else I18N["en"]
    use_lang = "zh" if lang.lower().startswith("zh") else "en"
    page_title = title or loc["default_title"]

    analytics = compute_corpus_analytics(conn)
    records = _load_browser_records(conn, max_rows=max_rows)
    ov = analytics["overall"]

    palette = {
        "safety_evacuation": "#0284c7",
        "ai_cs_systems": "#7c3aed",
        "math_stat_numerical": "#059669",
        "philosophy_ethics": "#d97706",
        "interdisciplinary_science": "#e11d48",
        "biomedicine_clinical": "#0891b2",
        "economics_causal": "#4f46e5",
        "materials_chemistry": "#ea580c",
        "psychology_education": "#ec4899",
        "management_business": "#0d9488",
        "engineering_energy_robotics": "#2563eb",
        "environmental_climate": "#16a34a",
        "law_public_policy": "#9333ea",
    }
    domain_bars = [
        (_profile_label(pid, use_lang), st["n_total"], palette.get(pid, "#475569"))
        for pid, st in analytics["by_profile"].items()
    ]
    svg_domains = _svg_horizontal_bars(domain_bars, label_x=205)
    svg_years = _svg_yearly_bars(analytics["yearly_trend"])
    svg_tiers = _svg_stacked_tiers(analytics["by_profile"], use_lang)

    # Top method families across corpus
    method_counts: Counter[str] = Counter()
    for st in analytics["by_profile"].values():
        for m, cnt in (st.get("top_methods") or {}).items():
            method_counts[m] += int(cnt)
    top_method_bars = [(m, c, "#0f766e") for m, c in method_counts.most_common(8)]
    svg_methods = _svg_horizontal_bars(top_method_bars, label_x=235)

    dim_summary = analytics.get("dimensions") or {}
    svg_radar, radar_fw = _svg_radar_chart(dim_summary, use_lang, palette)
    radar_section_html = ""
    if radar_fw:
        n_axes = len((dim_summary.get(radar_fw) or {}).get("axes") or [])
        radar_sub = html.escape(loc["radar_sub"].format(fw=radar_fw, n=n_axes))
        radar_section_html = (
            "<section class='card'>"
            f"<h2>{loc['chart_radar']}</h2>"
            f"<div class='legend'>{radar_sub}</div>"
            f"{svg_radar}"
            "</section>"
        )

    # Venue rows HTML
    venue_rows_html = []
    for venue, st in list(analytics["top_venues"].items())[:14]:
        ci_code = st.get("fulltext_code_repo_ci")
        code_txt = (
            f"{ci_code['pct']}% <span class='ci'>[{ci_code['lo']}–{ci_code['hi']}]</span>"
            if ci_code and st["n_fulltext"] > 0
            else "—"
        )
        ci_le2 = st.get("validation_le2_ci", {"pct": st["validation_le2_pct"], "lo": 0, "hi": 0})
        ci_ge3 = st.get("validation_ge3_ci", {"pct": st["validation_ge3_pct"], "lo": 0, "hi": 0})
        venue_rows_html.append(
            "<tr>"
            f"<td>{html.escape(venue[:48])}</td>"
            f"<td class='num'>{st['n_total']}</td>"
            f"<td class='num'>{st['n_fulltext']}</td>"
            f"<td class='num'>{st.get('h_index', 0)}</td>"
            f"<td class='num'>{ci_le2['pct']}% <span class='ci'>[{ci_le2['lo']}–{ci_le2['hi']}]</span></td>"
            f"<td class='num'>{ci_ge3['pct']}% <span class='ci'>[{ci_ge3['lo']}–{ci_ge3['hi']}]</span></td>"
            f"<td class='num'>{code_txt}</td>"
            "</tr>"
        )

    code_ci = ov.get("fulltext_code_repo_ci")
    if code_ci and ov["n_fulltext"] > 0:
        code_kpi = f"{code_ci['pct']}% <span class='sub'>{loc['kpi_ci'].format(lo=code_ci['lo'], hi=code_ci['hi'])}</span>"
    else:
        code_kpi = f"{loc['kpi_code_na']} <span class='sub'>{loc['kpi_code_na_sub']}</span>"

    footer_text = html.escape(loc["footer"].format(n=f"{len(records):,}"))
    venue_tbody = "".join(venue_rows_html) or f"<tr><td colspan='7' class='muted'>{html.escape(loc['no_data'])}</td></tr>"
    records_json = json.dumps(records, ensure_ascii=False).replace("</", "<\\/")
    profile_map_json = json.dumps(
        {pid: _profile_label(pid, use_lang) for pid in analytics["by_profile"]},
        ensure_ascii=False,
    )
    profile_opts = "".join(
        f"<option value='{html.escape(pid)}'>{html.escape(_profile_label(pid, use_lang))}</option>"
        for pid in analytics["by_profile"]
    )

    return f"""<!DOCTYPE html>
<html lang="{loc['html_lang']}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(page_title)}</title>
<style>
  :root {{
    --bg: #f8fafc; --card: #ffffff; --ink: #0f172a; --muted: #475569;
    --border: #e2e8f0; --accent: #0284c7; --accent-soft: #e0f2fe;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: system-ui, -apple-system, 'Microsoft YaHei', 'PingFang SC', 'Segoe UI', Roboto, sans-serif; background: var(--bg); color: var(--ink); line-height: 1.55; }}
  header {{ background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%); color: #fff; padding: 20px 26px; }}
  header h1 {{ margin: 0 0 4px; font-size: 22px; letter-spacing: -0.01em; }}
  header p {{ margin: 0; color: #cbd5e1; font-size: 13px; }}
  main {{ max-width: 1300px; margin: 0 auto; padding: 18px 24px 48px; }}
  .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; margin-bottom: 16px; }}
  .kpi {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 13px 15px; box-shadow: 0 1px 2px rgba(15,23,42,.04); }}
  .kpi .lbl {{ font-size: 11.5px; font-weight: 600; color: var(--muted); }}
  .kpi .val {{ font-size: 21px; font-weight: 700; margin-top: 3px; color: var(--ink); }}
  .kpi .sub {{ display: block; font-size: 11px; font-weight: 500; color: var(--muted); margin-top: 2px; }}
  .grid2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 16px; margin-bottom: 16px; }}
  .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 15px 18px; margin-bottom: 16px; box-shadow: 0 1px 2px rgba(15,23,42,.04); }}
  .card h2 {{ margin: 0 0 10px; font-size: 15px; color: var(--ink); }}
  .legend {{ font-size: 12px; color: var(--muted); margin-bottom: 8px; }}
  .swatch {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 4px; vertical-align: middle; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ padding: 8px 10px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }}
  th {{ background: #f1f5f9; font-weight: 600; color: #334155; position: sticky; top: 0; }}
  td.num, th.num {{ text-align: right; white-space: nowrap; }}
  .ci {{ color: #64748b; font-size: 11.5px; }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; align-items: center; }}
  .controls input, .controls select {{ padding: 8px 10px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 13px; background: #fff; }}
  .controls input[type='search'] {{ flex: 1; min-width: 240px; }}
  .btn {{ background: var(--accent); color: #fff; border: none; border-radius: 8px; padding: 8px 13px; font-size: 13px; font-weight: 600; cursor: pointer; }}
  .btn:hover {{ background: #0369a1; }}
  .btn.secondary {{ background: #0f766e; }}
  .btn.secondary:hover {{ background: #115e59; }}
  .badge {{ display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 11px; font-weight: 600; background: var(--accent-soft); color: #0369a1; }}
  .badge.code {{ background: #dcfce7; color: #166534; }}
  .badge.tier {{ background: #f1f5f9; color: #334155; }}
  .table-wrap {{ max-height: 560px; overflow: auto; border: 1px solid var(--border); border-radius: 8px; }}
  a {{ color: var(--accent); text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  .muted {{ color: var(--muted); font-size: 12.5px; }}
  footer {{ text-align: center; font-size: 12px; color: var(--muted); margin-top: 24px; }}
</style>
</head>
<body>
<header>
  <h1>{html.escape(page_title)}</h1>
  <p>{html.escape(loc['subtitle'].format(ts=analytics['generated_at']))}</p>
</header>
<main>
  <section class="kpis">
    <div class="kpi"><div class="lbl">{loc['kpi_papers']}</div><div class="val">{ov['n_total']:,}<span class="sub">{loc['kpi_years'].format(ymin=ov.get('year_min') or '-', ymax=ov.get('year_max') or '-')}</span></div></div>
    <div class="kpi"><div class="lbl">{loc['kpi_ft']}</div><div class="val">{ov['n_fulltext']:,}<span class="sub">{loc['kpi_ft_sub'].format(pct=ov.get('fulltext_pct', 0), conf=ov.get('avg_confidence', 0))}</span></div></div>
    <div class="kpi"><div class="lbl">{loc['kpi_impact']}</div><div class="val">h={ov.get('h_index', 0)} / g={ov.get('g_index', 0)}<span class="sub">{loc['kpi_impact_sub'].format(med=ov.get('citation_quantiles', {}).get('median', 0), iqr=ov.get('citation_quantiles', {}).get('iqr', 0))}</span></div></div>
    <div class="kpi"><div class="lbl">{loc['kpi_code']}</div><div class="val">{code_kpi}</div></div>
    <div class="kpi"><div class="lbl">{loc['kpi_div']}</div><div class="val">{ov.get('method_evenness_pielou_j', ov.get('method_diversity_shannon', 0))}<span class="sub">{loc['kpi_div_sub'].format(h=ov.get('method_entropy_shannon_h', 0))}</span></div></div>
  </section>

  <section class="grid2">
    <div class="card">
      <h2>{loc['chart_domains']}</h2>
      {svg_domains}
    </div>
    <div class="card">
      <h2>{loc['chart_years']}</h2>
      <div class="legend"><span class="swatch" style="background:#94a3b8"></span>{loc['legend_all']} &nbsp; <span class="swatch" style="background:#0ea5e9"></span>{loc['legend_code']}</div>
      {svg_years}
    </div>
  </section>

  <section class="grid2">
    <div class="card">
      <h2>{loc['chart_tiers']}</h2>
      {svg_tiers}
    </div>
    <div class="card">
      <h2>{loc['chart_methods']}</h2>
      {svg_methods}
    </div>
  </section>

  {radar_section_html}

  <section class="card">
    <h2>{loc['sec_venues']}</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>{loc['th_venue']}</th><th class="num">{loc['th_papers']}</th><th class="num">{loc['th_ft']}</th><th class="num">{loc['th_h']}</th><th class="num">{loc['th_le2']}</th><th class="num">{loc['th_ge3']}</th><th class="num">{loc['th_code']}</th></tr></thead>
        <tbody>{venue_tbody}</tbody>
      </table>
    </div>
  </section>

  <section class="card">
    <h2>{loc['sec_explorer']} <span id="matchCount" class="muted"></span></h2>
    <div class="controls">
      <input id="q" type="search" placeholder="{html.escape(loc['search_ph'])}">
      <select id="prof"><option value="">{loc['all_profiles']}</option>{profile_opts}</select>
      <select id="tier">
        <option value="">{loc['any_tier']}</option>
        <option value="0">L0</option><option value="1">L1</option><option value="2">L2</option><option value="3">L3</option><option value="4">L4</option>
      </select>
      <select id="sortBy">
        <option value="cites">{loc['sort_cites']}</option>
        <option value="year">{loc['sort_year']}</option>
        <option value="tier">{loc['sort_tier']}</option>
      </select>
      <label class="muted"><input id="ftOnly" type="checkbox"> {loc['chk_ft']}</label>
      <label class="muted"><input id="codeOnly" type="checkbox"> {loc['chk_code']}</label>
      <button class="btn" id="copyBib" type="button">{loc['btn_bib']}</button>
      <button class="btn secondary" id="dlCsv" type="button">{loc['btn_csv']}</button>
    </div>
    <div class="table-wrap">
      <table>
        <thead><tr><th class="num">{loc['th_year']}</th><th>{loc['th_title']}</th><th>{loc['th_venue']}</th><th>{loc['th_prof_meth']}</th><th class="num">{loc['th_tier']}</th><th class="num">{loc['th_cites']}</th></tr></thead>
        <tbody id="rows"></tbody>
      </table>
    </div>
  </section>
  <footer>{footer_text}</footer>
</main>
<script>
const DATA = {records_json};
const PMAP = {profile_map_json};
const SHOWN_FMT = {json.dumps(loc['shown_fmt'], ensure_ascii=False)};
const COPIED_FMT = {json.dumps(loc['copied_fmt'], ensure_ascii=False)};

const qEl = document.getElementById('q');
const profEl = document.getElementById('prof');
const tierEl = document.getElementById('tier');
const sortEl = document.getElementById('sortBy');
const ftEl = document.getElementById('ftOnly');
const codeEl = document.getElementById('codeOnly');
const tbody = document.getElementById('rows');
const countEl = document.getElementById('matchCount');
let currentFiltered = DATA;

function esc(s) {{
  return String(s || '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
}}

function render() {{
  const q = qEl.value.trim().toLowerCase();
  const prof = profEl.value;
  const tier = tierEl.value;
  const ft = ftEl.checked;
  const code = codeEl.checked;
  const sortMode = sortEl.value;

  currentFiltered = DATA.filter(r => {{
    if (prof && r.p !== prof) return false;
    if (tier !== '' && String(r.l) !== tier) return false;
    if (ft && !r.ft) return false;
    if (code && !r.code) return false;
    if (q) {{
      const hay = (r.t + ' ' + r.j + ' ' + r.m + ' ' + r.o + ' ' + r.a + ' ' + (PMAP[r.p] || '')).toLowerCase();
      return q.split(/\\s+/).every(tok => hay.includes(tok));
    }}
    return true;
  }});

  if (sortMode === 'year') {{
    currentFiltered.sort((a, b) => (b.y - a.y) || (b.c - a.c));
  }} else if (sortMode === 'tier') {{
    currentFiltered.sort((a, b) => (b.l - a.l) || (b.c - a.c));
  }} else {{
    currentFiltered.sort((a, b) => (b.c - a.c) || (b.y - a.y));
  }}

  const slice = currentFiltered.slice(0, 200);
  countEl.textContent = SHOWN_FMT.replace('{{n}}', currentFiltered.length.toLocaleString()).replace('{{shown}}', slice.length.toLocaleString());
  tbody.innerHTML = slice.map(r => {{
    const link = r.doi ? `<a href="https://doi.org/${{encodeURIComponent(r.doi)}}" target="_blank" rel="noopener">${{esc(r.t)}}</a>` : esc(r.t);
    const plbl = PMAP[r.p] || r.p;
    const badges = `<span class="badge">${{esc(plbl)}}</span> ${{r.code ? '<span class="badge code">code</span>' : ''}}`;
    return `<tr>
      <td class="num">${{r.y || ''}}</td>
      <td><strong>${{link}}</strong><div class="muted">${{esc(r.a)}}</div></td>
      <td>${{esc(r.j)}}</td>
      <td>${{badges}}<div class="muted">${{esc(r.m)}}</div></td>
      <td class="num"><span class="badge tier">L${{r.l}}</span></td>
      <td class="num">${{r.c.toLocaleString()}}</td>
    </tr>`;
  }}).join('');
}}

document.getElementById('copyBib').addEventListener('click', async () => {{
  const n = Math.min(currentFiltered.length, 100);
  const entries = currentFiltered.slice(0, n).map((r, i) => `@article{{ref${{r.y || 'nd'}}_${{i+1}},\\n  title = {{${{r.t}}}},\\n  author = {{${{r.a || 'Unknown'}}}},\\n  year = {{${{r.y || ''}}}},\\n  journal = {{${{r.j}}}},\\n  doi = {{${{r.doi}}}}\\n}}`).join('\\n\\n');
  try {{
    await navigator.clipboard.writeText(entries);
    alert(COPIED_FMT.replace('{{n}}', String(n)));
  }} catch {{
    prompt('BibTeX:', entries.slice(0, 2000));
  }}
}});

document.getElementById('dlCsv').addEventListener('click', () => {{
  const cols = ['y', 't', 'a', 'j', 'p', 'm', 'l', 'c', 'code', 'doi'];
  const header = ['year', 'title', 'first_author', 'journal', 'profile', 'method', 'validation_tier', 'citations', 'has_code', 'doi'];
  const csvCell = v => '"' + String(v ?? '').replace(/"/g, '""') + '"';
  const lines = [header.join(',')].concat(currentFiltered.map(r => cols.map(k => csvCell(r[k])).join(',')));
  const blob = new Blob(['\\uFEFF' + lines.join('\\n')], {{ type: 'text/csv;charset=utf-8;' }});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'paperlens_filtered.csv';
  a.click();
  URL.revokeObjectURL(url);
}});

[qEl, profEl, tierEl, sortEl, ftEl, codeEl].forEach(el => {{
  el.addEventListener('input', render);
  el.addEventListener('change', render);
}});
render();
</script>
</body>
</html>
"""


def write_dashboard(
    conn: sqlite3.Connection,
    out_path: str | Path,
    *,
    title: str | None = None,
    max_rows: int = 1200,
    lang: str = "en",
) -> Path:
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        build_dashboard_html(conn, title=title, max_rows=max_rows, lang=lang),
        encoding="utf-8",
    )
    return target
