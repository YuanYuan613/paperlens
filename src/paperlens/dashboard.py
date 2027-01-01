"""Zero-CDN, standalone interactive HTML research dashboard generator.

Exports a self-contained single HTML file with:
  - KPI cards (papers, full-text coverage, h-index, g-index, open-code rate w/ 95% Wilson CI)
  - Inline SVG charts (domain distribution, yearly publication & open-code trajectory,
    validation tier breakdown across domains)
  - Live client-side faceted search & filtering table (instant keyword, profile, tier,
    open-code, and citation sorting)
  - One-click BibTeX copy for any filtered subset right in the browser
"""
from __future__ import annotations

import html
import json
import sqlite3
from pathlib import Path
from typing import Any

from .analytics import compute_corpus_analytics
from .profiles import PROFILES
from .schema import has_table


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


def _svg_horizontal_bars(items: list[tuple[str, int, str]], width: int = 560) -> str:
    if not items:
        return "<p class='muted'>No data available</p>"
    max_val = max(v for _, v, _ in items) or 1
    row_h = 34
    height = len(items) * row_h + 16
    bar_x = 195
    bar_w = width - bar_x - 68
    parts = [f"<svg viewBox='0 0 {width} {height}' width='100%' role='img' aria-label='Domain breakdown'>"]
    for idx, (label, val, color) in enumerate(items):
        y = 10 + idx * row_h
        w = max(4, int(bar_w * (val / max_val)))
        lbl = html.escape(label[:26])
        parts.append(
            f"<text x='{bar_x - 10}' y='{y + 16}' text-anchor='end' font-size='12' fill='#334155'>{lbl}</text>"
            f"<rect x='{bar_x}' y='{y + 4}' width='{w}' height='18' rx='4' fill='{color}' />"
            f"<text x='{bar_x + w + 8}' y='{y + 17}' font-size='12' font-weight='600' fill='#0f172a'>{val:,}</text>"
        )
    parts.append("</svg>")
    return "".join(parts)


def _svg_yearly_bars(yearly: list[dict[str, Any]], width: int = 560, height: int = 200) -> str:
    if not yearly:
        return "<p class='muted'>No yearly trajectory available</p>"
    data = yearly[-11:]
    max_p = max(d["papers"] for d in data) or 1
    pad_l, pad_r, pad_t, pad_b = 36, 16, 18, 30
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    step = plot_w / max(len(data), 1)
    bw = max(10, min(32, step * 0.62))

    parts = [f"<svg viewBox='0 0 {width} {height}' width='100%' role='img' aria-label='Yearly trend'>"]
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


def build_dashboard_html(
    conn: sqlite3.Connection,
    *,
    title: str = "PaperLens Research Observatory",
    max_rows: int = 1200,
) -> str:
    analytics = compute_corpus_analytics(conn)
    records = _load_browser_records(conn, max_rows=max_rows)
    ov = analytics["overall"]

    palette = {
        "safety_evacuation": "#0284c7",
        "ai_cs_systems": "#7c3aed",
        "math_stat_numerical": "#059669",
        "philosophy_ethics": "#d97706",
        "interdisciplinary_science": "#e11d48",
    }
    domain_bars = [
        (
            PROFILES[pid].display_name.split(",")[0] if pid in PROFILES else pid,
            st["n_total"],
            palette.get(pid, "#475569"),
        )
        for pid, st in analytics["by_profile"].items()
    ]
    svg_domains = _svg_horizontal_bars(domain_bars)
    svg_years = _svg_yearly_bars(analytics["yearly_trend"])

    # Venue rows HTML
    venue_rows_html = []
    for venue, st in list(analytics["top_venues"].items())[:12]:
        ci_code = st.get("fulltext_code_repo_ci")
        code_txt = (
            f"{ci_code['pct']}% [{ci_code['lo']}–{ci_code['hi']}%]"
            if ci_code and st["n_fulltext"] > 0
            else "—"
        )
        ci_ge3 = st.get("validation_ge3_ci", {"pct": st["validation_ge3_pct"], "lo": 0, "hi": 0})
        venue_rows_html.append(
            "<tr>"
            f"<td>{html.escape(venue[:48])}</td>"
            f"<td class='num'>{st['n_total']}</td>"
            f"<td class='num'>{st['n_fulltext']}</td>"
            f"<td class='num'>{st.get('h_index', 0)}</td>"
            f"<td class='num'>{ci_ge3['pct']}% <span class='ci'>[{ci_ge3['lo']}–{ci_ge3['hi']}]</span></td>"
            f"<td class='num'>{code_txt}</td>"
            "</tr>"
        )

    code_ci = ov.get("fulltext_code_repo_ci")
    code_kpi = (
        f"{code_ci['pct']}% <span class='sub'>95% CI [{code_ci['lo']}–{code_ci['hi']}%]</span>"
        if code_ci and ov["n_fulltext"] > 0
        else "N/A <span class='sub'>Metadata-only corpus</span>"
    )

    records_json = json.dumps(records, ensure_ascii=False).replace("</", "<\\/")
    profile_opts = "".join(
        f"<option value='{html.escape(pid)}'>{html.escape(PROFILES[pid].display_name if pid in PROFILES else pid)}</option>"
        for pid in analytics["by_profile"]
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
  :root {{
    --bg: #f8fafc; --card: #ffffff; --ink: #0f172a; --muted: #475569;
    --border: #e2e8f0; --accent: #0284c7; --accent-soft: #e0f2fe;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif; background: var(--bg); color: var(--ink); line-height: 1.5; }}
  header {{ background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%); color: #fff; padding: 26px 28px; }}
  header h1 {{ margin: 0 0 6px; font-size: 24px; letter-spacing: -0.02em; }}
  header p {{ margin: 0; color: #cbd5e1; font-size: 13.5px; }}
  main {{ max-width: 1280px; margin: 0 auto; padding: 22px 24px 56px; }}
  .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 14px; margin-bottom: 20px; }}
  .kpi {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; box-shadow: 0 1px 2px rgba(15,23,42,.04); }}
  .kpi .lbl {{ font-size: 12px; text-transform: uppercase; letter-spacing: .04em; color: var(--muted); }}
  .kpi .val {{ font-size: 24px; font-weight: 700; margin-top: 4px; color: var(--ink); }}
  .kpi .sub {{ display: block; font-size: 11.5px; font-weight: 500; color: var(--muted); margin-top: 2px; }}
  .grid2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 18px; margin-bottom: 20px; }}
  .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px; margin-bottom: 20px; box-shadow: 0 1px 2px rgba(15,23,42,.04); }}
  .card h2 {{ margin: 0 0 12px; font-size: 16px; color: var(--ink); }}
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
  .btn {{ background: var(--accent); color: #fff; border: none; border-radius: 8px; padding: 8px 14px; font-size: 13px; font-weight: 600; cursor: pointer; }}
  .btn:hover {{ background: #0369a1; }}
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
  <h1>{html.escape(title)}</h1>
  <p>Generated {html.escape(analytics['generated_at'])} · Offline Zero-CDN Research Dashboard · Powered by PaperLens</p>
</header>
<main>
  <section class="kpis">
    <div class="kpi"><div class="lbl">Total Papers</div><div class="val">{ov['n_total']:,}<span class="sub">Years {ov.get('year_min') or '-'}–{ov.get('year_max') or '-'}</span></div></div>
    <div class="kpi"><div class="lbl">Full-Text Analyzed</div><div class="val">{ov['n_fulltext']:,}<span class="sub">{ov.get('fulltext_pct', 0)}% coverage · conf {ov.get('avg_confidence', 0)}</span></div></div>
    <div class="kpi"><div class="lbl">Corpus Impact</div><div class="val">h={ov.get('h_index', 0)} / g={ov.get('g_index', 0)}<span class="sub">Median cites {ov.get('citation_quantiles', {}).get('median', 0)} (IQR {ov.get('citation_quantiles', {}).get('iqr', 0)})</span></div></div>
    <div class="kpi"><div class="lbl">Open-Code Rate (FT)</div><div class="val">{code_kpi}</div></div>
    <div class="kpi"><div class="lbl">Method Diversity (H')</div><div class="val">{ov.get('method_diversity_shannon', 0)}<span class="sub">Normalized Shannon index [0–1]</span></div></div>
  </section>

  <section class="grid2">
    <div class="card">
      <h2>Domain Profile Distribution</h2>
      {svg_domains}
    </div>
    <div class="card">
      <h2>Publication &amp; Open-Code Trajectory</h2>
      <div class="legend"><span class="swatch" style="background:#94a3b8"></span>All papers &nbsp; <span class="swatch" style="background:#0ea5e9"></span>Full-text with public code repo</div>
      {svg_years}
    </div>
  </section>

  <section class="card">
    <h2>Empirical Venue Baselines (Wilson 95% CI)</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>Venue</th><th class="num">Papers</th><th class="num">Full-Text</th><th class="num">h-index</th><th class="num">Tier &ge; L3 (95% CI)</th><th class="num">FT Open-Code (95% CI)</th></tr></thead>
        <tbody>{''.join(venue_rows_html) or '<tr><td colspan="6" class="muted">No venues above minimum threshold.</td></tr>'}</tbody>
      </table>
    </div>
  </section>

  <section class="card">
    <h2>Interactive Literature Explorer <span id="matchCount" class="muted"></span></h2>
    <div class="controls">
      <input id="q" type="search" placeholder="Filter by title, journal, method, outcome, or author...">
      <select id="prof"><option value="">All Profiles</option>{profile_opts}</select>
      <select id="tier">
        <option value="">Any Tier</option>
        <option value="0">L0</option><option value="1">L1</option><option value="2">L2</option><option value="3">L3</option><option value="4">L4</option>
      </select>
      <label class="muted"><input id="ftOnly" type="checkbox"> Full-text</label>
      <label class="muted"><input id="codeOnly" type="checkbox"> Open code</label>
      <button class="btn" id="copyBib" type="button">Copy Filtered BibTeX</button>
    </div>
    <div class="table-wrap">
      <table>
        <thead><tr><th class="num">Year</th><th>Title &amp; Author</th><th>Venue</th><th>Profile / Method</th><th class="num">Tier</th><th class="num">Cites</th></tr></thead>
        <tbody id="rows"></tbody>
      </table>
    </div>
  </section>
  <footer>PaperLens Offline Observatory · Showing top {len(records):,} records by citation/recency · Zero external trackers or CDNs</footer>
</main>
<script>
const DATA = {records_json};
const qEl = document.getElementById('q');
const profEl = document.getElementById('prof');
const tierEl = document.getElementById('tier');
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

  currentFiltered = DATA.filter(r => {{
    if (prof && r.p !== prof) return false;
    if (tier !== '' && String(r.l) !== tier) return false;
    if (ft && !r.ft) return false;
    if (code && !r.code) return false;
    if (q) {{
      const hay = (r.t + ' ' + r.j + ' ' + r.m + ' ' + r.o + ' ' + r.a).toLowerCase();
      return q.split(/\\s+/).every(tok => hay.includes(tok));
    }}
    return true;
  }});

  countEl.textContent = `(${{currentFiltered.length.toLocaleString()}} shown)`;
  const slice = currentFiltered.slice(0, 200);
  tbody.innerHTML = slice.map(r => {{
    const link = r.doi ? `<a href="https://doi.org/${{encodeURIComponent(r.doi)}}" target="_blank" rel="noopener">${{esc(r.t)}}</a>` : esc(r.t);
    const badges = `<span class="badge">${{esc(r.p)}}</span> ${{r.code ? '<span class="badge code">code</span>' : ''}}`;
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
  const entries = currentFiltered.slice(0, 100).map((r, i) => `@article{{ref${{r.y || 'nd'}}_${{i+1}},\\n  title = {{${{r.t}}}},\\n  author = {{${{r.a || 'Unknown'}}}},\\n  year = {{${{r.y || ''}}}},\\n  journal = {{${{r.j}}}},\\n  doi = {{${{r.doi}}}}\\n}}`).join('\\n\\n');
  try {{
    await navigator.clipboard.writeText(entries);
    alert(`Copied ${{Math.min(currentFiltered.length, 100)}} BibTeX entries to clipboard.`);
  }} catch {{
    prompt('Copy BibTeX below:', entries.slice(0, 2000));
  }}
}});

[qEl, profEl, tierEl, ftEl, codeEl].forEach(el => el.addEventListener('input', render));
[profEl, tierEl, ftEl, codeEl].forEach(el => el.addEventListener('change', render));
render();
</script>
</body>
</html>
"""


def write_dashboard(
    conn: sqlite3.Connection,
    out_path: str | Path,
    *,
    title: str = "PaperLens Research Observatory",
    max_rows: int = 1200,
) -> Path:
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build_dashboard_html(conn, title=title, max_rows=max_rows), encoding="utf-8")
    return target
