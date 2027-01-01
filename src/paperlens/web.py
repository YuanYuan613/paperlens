"""Zero-dependency local browser studio for PaperLens (`paperlens serve`).

Runs a lightweight localhost-only HTTP server using Python's built-in `http.server`
(zero third-party web framework required) so non-CLI researchers can:
  - Drag & drop local `.pdf`, `.ris`, `.bib`, `.csv`, `.json`, `.jsonl` files
  - Fetch open metadata directly from OpenAlex by keyword
  - Run 1-click multi-domain analysis + 6D scoring + full-text FTS5 indexing (English or CJK)
  - Search titles, abstracts, and PDF full-text bodies in real time with highlighted snippets
  - Trace rule provenance (`explain`) for any paper right in the browser
  - Open or download the full offline interactive HTML Research Observatory (`en` / `zh`)
"""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import re
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import __version__
from .analyzer import explain_paper, rebuild_fts_index, run_batch_analysis
from .dashboard import build_dashboard_html
from .discover import backtest_discovery, run_discovery
from .ingest import (
    _extract_pdf_metadata_and_text,
    _fetch_crossref_by_doi,
    _upsert_paper,
    ingest_file,
    ingest_openalex,
)
from .profiles import PROFILES, register_profile_overrides
from .retrieval import search_papers
from .schema import connect, ensure_schema, get_fts_tokenizer, infer_data_root

SUPPORTED_UPLOAD_EXTS = {".pdf", ".ris", ".bib", ".csv", ".json", ".jsonl"}


def _safe_filename(name: str) -> str:
    base = Path(name or "upload.bin").name
    cleaned = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+", "_", base).strip("._")
    return cleaned or "upload.bin"


def _ingest_uploaded_files(
    db_path: Path,
    files: list[dict[str, Any]],
    *,
    crossref_enrich: bool = False,
    domain_tag: str = "",
    fts_tokenizer: str | None = None,
) -> dict[str, Any]:
    """Save uploaded base64 files into workspace and ingest them into SQLite."""
    data_root = infer_data_root(db_path)
    upload_dir = data_root / "web_uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = data_root / "raw_fulltext" / "pdf_ingest"
    cache_dir.mkdir(parents=True, exist_ok=True)

    conn = connect(db_path, readonly=False)
    try:
        ensure_schema(conn, with_fts=True, fts_tokenizer=fts_tokenizer)
        total_inserted = 0
        total_merged = 0
        total_skipped = 0
        processed: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []

        for item in files:
            raw_name = str(item.get("name") or "upload")
            safe_name = _safe_filename(raw_name)
            ext = Path(safe_name).suffix.lower()
            if ext not in SUPPORTED_UPLOAD_EXTS:
                errors.append({"file": raw_name, "error": f"Unsupported extension: {ext}"})
                continue
            b64 = str(item.get("content_base64") or "")
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            try:
                blob = base64.b64decode(b64)
            except Exception as exc:
                errors.append({"file": raw_name, "error": f"Invalid base64 payload: {exc}"})
                continue

            saved_path = upload_dir / safe_name
            saved_path.write_bytes(blob)

            try:
                if ext == ".pdf":
                    fulltext, title, authors, abstract, doi = _extract_pdf_metadata_and_text(saved_path)
                    if doi:
                        pid = f"doi:{doi}"
                    else:
                        digest_src = f"{saved_path.stem.lower()}::{fulltext[:4000]}".encode("utf-8", errors="ignore")
                        pid = f"pdf:{hashlib.sha1(digest_src).hexdigest()[:12]}"

                    cr_meta: dict[str, Any] = {}
                    if crossref_enrich and doi:
                        fetched = _fetch_crossref_by_doi(doi)
                        if fetched:
                            cr_meta = fetched

                    final_title = cr_meta.get("title") or title
                    final_authors = cr_meta.get("authors") or authors
                    final_abstract = cr_meta.get("abstract") or abstract
                    final_journal = cr_meta.get("journal") or ""
                    final_year = cr_meta.get("year")
                    if not final_year:
                        ym = re.search(r"\b(19\d{2}|20\d{2})\b", saved_path.stem)
                        if ym:
                            final_year = int(ym.group(1))

                    safe_slug = hashlib.sha1(pid.encode("utf-8")).hexdigest()[:16]
                    txt_file = cache_dir / f"{safe_slug}.txt"
                    if fulltext:
                        txt_file.write_text(fulltext, encoding="utf-8")
                        rel_path = str(txt_file.relative_to(data_root)).replace("\\", "/")
                        ft_source = "local_pdf"
                        ft_chars = len(fulltext)
                    else:
                        rel_path = None
                        ft_source = "none"
                        ft_chars = 0

                    status = _upsert_paper(
                        conn,
                        {
                            "paper_id": pid,
                            "doi": doi,
                            "title": final_title,
                            "authors": final_authors,
                            "year": final_year,
                            "journal": final_journal,
                            "journal_group": final_journal or "Local PDF Import",
                            "issn": cr_meta.get("issn"),
                            "domain_tag": domain_tag,
                            "cited_by_count": cr_meta.get("cited_by_count", 0),
                            "oa_url": cr_meta.get("oa_url"),
                            "pdf_url": str(saved_path),
                            "abstract": final_abstract,
                            "fulltext_source": ft_source,
                            "fulltext_path": rel_path,
                            "fulltext_chars": ft_chars,
                        },
                    )
                    conn.commit()
                    ins = 1 if status == "inserted" else 0
                    mrg = 1 if status == "merged" else 0
                    skp = 1 if status == "skipped" else 0
                    total_inserted += ins
                    total_merged += mrg
                    total_skipped += skp
                    processed.append(
                        {
                            "file": raw_name,
                            "type": "pdf",
                            "status": status,
                            "title": final_title,
                            "doi": doi,
                            "fulltext_chars": ft_chars,
                        }
                    )
                else:
                    res = ingest_file(conn, saved_path, domain_tag=domain_tag)
                    ins = int(res.get("inserted", 0))
                    mrg = int(res.get("merged_existing", 0))
                    skp = int(res.get("skipped_duplicates", 0))
                    total_inserted += ins
                    total_merged += mrg
                    total_skipped += skp
                    processed.append(
                        {
                            "file": raw_name,
                            "type": ext.lstrip("."),
                            "inserted": ins,
                            "merged_existing": mrg,
                            "skipped_duplicates": skp,
                        }
                    )
            except Exception as exc:
                errors.append({"file": raw_name, "error": str(exc)})

        return {
            "inserted": total_inserted,
            "merged_existing": total_merged,
            "skipped_duplicates": total_skipped,
            "processed": processed,
            "errors": errors,
        }
    finally:
        conn.close()


def _ensure_fts_ready(conn: sqlite3.Connection, db_path: Path) -> None:
    """Ensure schema is upgraded and immediately repopulate `papers_fts` if empty for a non-empty DB."""
    recreated = ensure_schema(conn, with_fts=True)
    paper_count = int(conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0])
    fts_count = int(conn.execute("SELECT COUNT(*) FROM papers_fts").fetchone()[0])
    if paper_count > 0 and (recreated or fts_count == 0):
        rebuild_fts_index(conn, db_path=db_path, include_fulltext=True)
        conn.commit()


def _corpus_status(db_path: Path) -> dict[str, Any]:
    conn = connect(db_path, readonly=False)
    try:
        _ensure_fts_ready(conn, db_path)
        total = int(conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0])
        fulltext = int(
            conn.execute("SELECT COUNT(*) FROM papers WHERE fulltext_source IS NOT NULL AND fulltext_source != 'none'").fetchone()[0]
        )
        analyzed = int(conn.execute("SELECT COUNT(DISTINCT paper_id) FROM paper_analyses").fetchone()[0])
        fts_rows = int(conn.execute("SELECT COUNT(*) FROM papers_fts").fetchone()[0])
        tok = get_fts_tokenizer(conn)
        profiles_rows = conn.execute(
            "SELECT profile_id, COUNT(*) AS n FROM paper_analyses GROUP BY profile_id ORDER BY n DESC"
        ).fetchall()
        try:
            import pypdf  # noqa: F401
            pdf_ready = True
        except ImportError:
            pdf_ready = False

        return {
            "version": __version__,
            "db_path": str(db_path.resolve()),
            "total_papers": total,
            "fulltext_papers": fulltext,
            "analyzed_papers": analyzed,
            "fts_indexed_rows": fts_rows,
            "fts_tokenizer": tok,
            "pdf_support": pdf_ready,
            "profile_counts": {r["profile_id"]: int(r["n"]) for r in profiles_rows},
            "available_profiles": [
                {"id": pid, "name": prof.display_name} for pid, prof in PROFILES.items()
            ],
        }
    finally:
        conn.close()


def _studio_html(default_lang: str = "zh") -> str:
    lang = "en" if default_lang == "en" else "zh"
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>PaperLens Local Studio · v{__version__}</title>
<style>
:root {{
  --bg: #0b1120;
  --surface: #111a2e;
  --surface-2: #17233d;
  --border: #243454;
  --text: #e2e8f0;
  --muted: #94a3b8;
  --accent: #38bdf8;
  --accent-2: #818cf8;
  --ok: #34d399;
  --warn: #fbbf24;
  --err: #fb7185;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  background: radial-gradient(circle at top right, #162447 0%, var(--bg) 52%);
  color: var(--text);
  min-height: 100vh;
}}
header {{
  display: flex; align-items: center; justify-content: space-between; gap: 16px;
  padding: 16px 28px; border-bottom: 1px solid var(--border);
  background: rgba(11, 17, 32, 0.85); backdrop-filter: blur(8px); position: sticky; top: 0; z-index: 10;
}}
.brand {{ display: flex; align-items: center; gap: 12px; }}
.logo {{
  width: 34px; height: 34px; border-radius: 9px;
  background: linear-gradient(135deg, var(--accent), var(--accent-2));
  display: grid; place-items: center; font-weight: 800; color: #0b1120; font-size: 16px;
}}
.brand h1 {{ margin: 0; font-size: 18px; letter-spacing: 0.2px; }}
.brand span {{ font-size: 12px; color: var(--muted); }}
.hdr-actions {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }}
button, select, input {{
  font: inherit; color: var(--text);
}}
.btn {{
  padding: 8px 14px; border-radius: 8px; border: 1px solid var(--border);
  background: var(--surface-2); cursor: pointer; font-weight: 600; font-size: 13px;
  transition: transform 0.08s, border-color 0.15s, background 0.15s;
}}
.btn:hover {{ border-color: var(--accent); background: #1d2d50; }}
.btn:active {{ transform: translateY(1px); }}
.btn.primary {{
  background: linear-gradient(135deg, #0284c7, #4f46e5); border-color: transparent; color: #fff;
}}
.btn.primary:hover {{ filter: brightness(1.08); }}
.btn:disabled {{ opacity: 0.5; cursor: not-allowed; }}
.container {{ max-width: 1260px; margin: 0 auto; padding: 24px 22px 48px; }}
.kpi-grid {{
  display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 14px; margin-bottom: 20px;
}}
.kpi {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px;
}}
.kpi .label {{ font-size: 12px; color: var(--muted); margin-bottom: 4px; }}
.kpi .val {{ font-size: 26px; font-weight: 800; color: var(--accent); }}
.kpi .sub {{ font-size: 11px; color: var(--muted); margin-top: 4px; word-break: break-all; }}
.grid-2 {{
  display: grid; grid-template-columns: 1.05fr 0.95fr; gap: 18px; margin-bottom: 20px;
}}
@media (max-width: 920px) {{ .grid-2 {{ grid-template-columns: 1fr; }} }}
.card {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 18px 20px;
}}
.card h2 {{ margin: 0 0 12px; font-size: 15px; display: flex; align-items: center; justify-content: space-between; }}
.dropzone {{
  border: 2px dashed #334e7d; border-radius: 12px; padding: 26px 18px; text-align: center;
  background: rgba(56, 189, 248, 0.04); cursor: pointer; transition: border-color 0.15s, background 0.15s;
}}
.dropzone.dragover {{ border-color: var(--accent); background: rgba(56, 189, 248, 0.12); }}
.dropzone p {{ margin: 6px 0; color: var(--muted); font-size: 13px; }}
.dropzone strong {{ color: var(--text); font-size: 14px; }}
.row {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-top: 12px; }}
.row input[type="text"], .row input[type="number"], .row select {{
  background: var(--bg); border: 1px solid var(--border); border-radius: 8px;
  padding: 8px 11px; font-size: 13px; outline: none;
}}
.row input[type="text"] {{ flex: 1; min-width: 180px; }}
.row input:focus, .row select:focus {{ border-color: var(--accent); }}
label.chk {{ display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--muted); cursor: pointer; }}
.log {{
  margin-top: 12px; background: #070c17; border: 1px solid var(--border); border-radius: 10px;
  padding: 10px 12px; font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px; color: #cbd5e1; max-height: 150px; overflow: auto; white-space: pre-wrap;
}}
.results {{ display: flex; flex-direction: column; gap: 10px; margin-top: 14px; }}
.hit {{
  background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px;
}}
.hit-top {{ display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }}
.hit-title {{ font-weight: 700; font-size: 14px; color: #f8fafc; }}
.badges {{ display: flex; gap: 6px; flex-wrap: wrap; margin: 6px 0; }}
.badge {{
  font-size: 11px; padding: 2px 8px; border-radius: 999px; border: 1px solid var(--border);
  background: rgba(15, 23, 42, 0.7); color: #cbd5e1;
}}
.badge.ft {{ border-color: rgba(52, 211, 153, 0.45); color: var(--ok); }}
.badge.tier {{ border-color: rgba(56, 189, 248, 0.45); color: var(--accent); }}
.snip {{ font-size: 12.5px; color: var(--muted); line-height: 1.5; }}
.snip mark {{ background: rgba(251, 191, 36, 0.25); color: #fde68a; padding: 0 3px; border-radius: 3px; }}
.modal-bg {{
  position: fixed; inset: 0; background: rgba(2, 6, 23, 0.75); display: none;
  place-items: center; padding: 20px; z-index: 40;
}}
.modal-bg.open {{ display: grid; }}
.modal {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
  max-width: 780px; width: 100%; max-height: 85vh; overflow: auto; padding: 20px 22px;
}}
.modal pre {{
  background: #070c17; padding: 12px; border-radius: 10px; overflow: auto; font-size: 12px; line-height: 1.5;
}}
.modal-body-rich {{ display: flex; flex-direction: column; gap: 12px; font-size: 13px; }}
.exp-meta {{
  display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px;
  background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px; padding: 12px;
}}
.exp-kv .k {{ font-size: 11px; color: var(--muted); }}
.exp-kv .v {{ font-size: 13.5px; font-weight: 700; color: var(--text); margin-top: 2px; }}
.exp-sec {{
  background: rgba(15, 23, 42, 0.55); border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px;
}}
.exp-sec h3 {{ margin: 0 0 8px; font-size: 13px; color: var(--accent); }}
.exp-rule {{
  border-left: 3px solid var(--accent-2); padding-left: 10px; margin: 8px 0;
}}
.exp-rule .rl {{ font-weight: 700; color: #f8fafc; }}
.exp-rule .rs {{ font-size: 11.5px; color: var(--muted); margin-top: 2px; }}
.exp-rule .rq {{
  font-size: 12px; color: #cbd5e1; background: #070c17; border-radius: 6px;
  padding: 6px 8px; margin-top: 5px; line-height: 1.45;
}}
details.raw-json {{ margin-top: 6px; }}
details.raw-json summary {{ cursor: pointer; font-size: 12px; color: var(--muted); user-select: none; }}
.pill-ok {{ color: var(--ok); font-size: 12px; }}
.pill-warn {{ color: var(--warn); font-size: 12px; }}
.disc-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; margin-top: 12px; }}
.disc-card {{
  background: var(--surface-2); border: 1px solid var(--border); border-radius: 12px; padding: 14px;
  display: flex; flex-direction: column; gap: 8px;
}}
.disc-card.pure {{ border-color: rgba(56, 189, 248, 0.55); box-shadow: 0 0 0 1px rgba(56, 189, 248, 0.18) inset; }}
.disc-card h3 {{ margin: 0; font-size: 14px; color: #f8fafc; line-height: 1.35; }}
.disc-sub {{ font-size: 12px; color: var(--muted); line-height: 1.45; }}
.badge.pure {{ border-color: rgba(56, 189, 248, 0.55); color: var(--accent); background: rgba(56, 189, 248, 0.1); }}
.badge.warn {{ border-color: rgba(251, 191, 36, 0.5); color: var(--warn); }}
.badge.err {{ border-color: rgba(251, 113, 133, 0.55); color: var(--err); }}
.disc-tbl {{ width: 100%; border-collapse: collapse; font-size: 12.5px; margin-top: 8px; }}
.disc-tbl th, .disc-tbl td {{ border-bottom: 1px solid var(--border); padding: 7px 8px; text-align: left; }}
.disc-tbl th {{ color: var(--muted); font-weight: 600; }}
.disc-anchor {{
  background: rgba(7, 12, 23, 0.65); border-left: 3px solid var(--accent-2); border-radius: 6px;
  padding: 7px 9px; font-size: 12px; line-height: 1.45;
}}
.disc-box {{
  background: rgba(15, 23, 42, 0.55); border: 1px solid var(--border); border-radius: 10px;
  padding: 12px 14px; margin-top: 12px;
}}
.disc-box h3 {{ margin: 0 0 8px; font-size: 13.5px; color: var(--accent); }}
</style>
</head>
<body>
<header>
  <div class="brand">
    <div class="logo">PL</div>
    <div>
      <h1>PaperLens Local Studio</h1>
      <span id="dbPathLabel">100% Local · Zero-Dependency · v{__version__}</span>
    </div>
  </div>
  <div class="hdr-actions">
    <button class="btn" id="langToggle" onclick="toggleLang()">EN / 中文</button>
    <a class="btn primary" id="dashBtn" href="/dashboard?lang={lang}" target="_blank" style="text-decoration:none">📊 打开完整离线交互看板</a>
  </div>
</header>

<div class="container">
  <div class="kpi-grid">
    <div class="kpi"><div class="label" data-i18n="kpi_total">文献总数</div><div class="val" id="kTotal">-</div><div class="sub" id="kDb">-</div></div>
    <div class="kpi"><div class="label" data-i18n="kpi_ft">含 PDF 全文</div><div class="val" id="kFt">-</div><div class="sub" id="kPdfState">-</div></div>
    <div class="kpi"><div class="label" data-i18n="kpi_an">已完成分析</div><div class="val" id="kAn">-</div><div class="sub" id="kProf">-</div></div>
    <div class="kpi"><div class="label" data-i18n="kpi_fts">全文检索索引</div><div class="val" id="kFts">-</div><div class="sub" id="kTok">-</div></div>
  </div>

  <div class="grid-2">
    <div class="card">
      <h2><span data-i18n="upload_hdr">1. 拖拽导入文献（Zotero .ris / .bib / .csv / 本地 .pdf）</span></h2>
      <div class="dropzone" id="dropzone">
        <strong data-i18n="drop_main">把 .pdf / .ris / .bib / .csv 文件拖到这里，或点击选择</strong>
        <p data-i18n="drop_sub">同 DOI 或同标题的 Zotero 题录 + PDF 会自动智能合并补全全文，不会重复建档</p>
        <input type="file" id="fileInput" multiple accept=".pdf,.ris,.bib,.csv,.json,.jsonl" style="display:none" />
      </div>
      <div class="row">
        <label class="chk"><input type="checkbox" id="chkCrossref" /> <span data-i18n="chk_cr">PDF 联网补全 Crossref 题录</span></label>
        <label class="chk"><input type="checkbox" id="chkAutoAnalyze" checked /> <span data-i18n="chk_auto">导入后自动分析 + 建全文索引</span></label>
      </div>
      <div class="row">
        <input type="text" id="oaQuery" placeholder="或者直接从 OpenAlex 拉取关键词文献，例如：hospital evacuation" />
        <input type="number" id="oaMax" value="25" min="5" max="200" style="width:82px" />
        <button class="btn" id="oaBtn" onclick="fetchOpenAlex()" data-i18n="btn_oa">OpenAlex 拉取</button>
      </div>
      <div class="log" id="ingestLog">Ready. 100% local SQLite engine — no cloud upload, no LLM token cost.</div>
    </div>

    <div class="card">
      <h2><span data-i18n="analyze_hdr">2. 一键分析、六维筛查指标与全文 FTS5 索引</span></h2>
      <div class="row">
        <select id="tokSelect">
          <option value="trigram">trigram（中英文 / CJK 全文检索推荐）</option>
          <option value="porter">porter（英文词干检索）</option>
        </select>
        <select id="profileSelect">
          <option value="">自动识别学科画像（Auto Route）</option>
        </select>
      </div>
      <div class="row">
        <label class="chk"><input type="checkbox" id="chkIncludeFt" checked /> <span data-i18n="chk_ft_idx">将 PDF 正文写入 FTS5 全文检索索引（自动剔除 References）</span></label>
      </div>
      <div class="row">
        <button class="btn primary" id="anBtn" onclick="runAnalyze()" data-i18n="btn_an">⚡ 一键分析全库并刷新索引</button>
        <button class="btn" onclick="openDashboard()" data-i18n="btn_dash">📊 查看交互看板</button>
        <button class="btn" onclick="downloadDashboard()" data-i18n="btn_dl">⬇️ 下载单文件离线 HTML</button>
      </div>
      <p style="font-size:12px;color:var(--muted);line-height:1.55;margin-top:12px" data-i18n="method_note">
        注：自动生成的验证等级（L0–L4）与 6 维评分是可追溯的辅助筛查与待核验指标，每条结果均可点击“规则溯源”查看原文证据片段，并支持人工覆盖（manual &gt; auto）。
      </p>
      <div class="log" id="analyzeLog">Waiting for action...</div>
    </div>
  </div>

  <div class="card">
    <h2>
      <span data-i18n="search_hdr">3. 毫秒级全文检索（标题 + 摘要 + PDF 正文）</span>
      <span id="searchCount" style="font-size:12px;color:var(--muted)"></span>
    </h2>
    <div class="row">
      <input type="text" id="qInput" placeholder="输入英文或中文关键词（含 PDF 正文独有术语）回车检索..." onkeydown="if(event.key==='Enter') runSearch()" />
      <label class="chk"><input type="checkbox" id="chkFtOnly" onchange="runSearch()" /> <span data-i18n="chk_ft_only">仅含全文</span></label>
      <label class="chk"><input type="checkbox" id="chkCodeOnly" onchange="runSearch()" /> <span data-i18n="chk_code_only">仅开源代码</span></label>
      <button class="btn primary" onclick="runSearch()" data-i18n="btn_search">🔍 检索</button>
    </div>
    <div class="results" id="results"></div>
  </div>

  <div class="card" style="margin-top:16px">
    <h2>
      <span data-i18n="disc_hdr">4. 跨学科 L3 结构发现、5 级研究空白与证据链自检雷达</span>
      <span id="discMeta" style="font-size:12px;color:var(--muted)"></span>
    </h2>
    <div class="row">
      <input type="text" id="discQuery" placeholder="输入你的研究问题（中英文均可），例如：如何在人员、转运设备和接收能力有限的情况下提高危重患者疏散效率并兼顾公平性？" onkeydown="if(event.key==='Enter') runDiscover()" />
    </div>
    <div class="row">
      <select id="discTargetProfile">
        <option value="">自动识别目标学科画像（Auto Target）</option>
      </select>
      <input type="number" id="discAsOfYear" placeholder="历史回溯年份 (如 2020)" min="1950" max="2030" style="width:180px" />
      <input type="number" id="discHorizon" value="5" min="1" max="15" title="Backtest horizon (years)" style="width:92px" />
      <label class="chk"><input type="checkbox" id="chkPureOnly" /> <span data-i18n="chk_pure">仅看纯结构类比灵感</span></label>
      <button class="btn primary" id="discBtn" onclick="runDiscover()" data-i18n="btn_disc">🧭 生成跨学科发现报告</button>
      <button class="btn" id="btBtn" onclick="runBacktest()" data-i18n="btn_bt">🕰️ 历史回溯检验</button>
    </div>
    <div id="discBacktestOut" style="margin-top:10px"></div>
    <div id="discOut" style="margin-top:10px;color:var(--muted);font-size:13px">
      点击“生成跨学科发现报告”，即可基于当前 SQLite 语料发现 L3 数学结构相似的跨学科高验证方法、5 级研究空白、假设冲突清单与证据链自检线索；或点击“历史回溯检验”按出版年份截断评估历史前瞻命中率。
    </div>
  </div>
</div>

<div class="modal-bg" id="modalBg" onclick="if(event.target===this) closeModal()">
  <div class="modal">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;gap:12px">
      <strong id="modalTitle">Rule Provenance (--explain)</strong>
      <button class="btn" onclick="closeModal()">✕</button>
    </div>
    <div id="modalBody" class="modal-body-rich"></div>
  </div>
</div>

<script>
let LANG = "{lang}";
const I18N = {{
  zh: {{
    kpi_total: "文献总数", kpi_ft: "含 PDF 全文", kpi_an: "已完成分析", kpi_fts: "FTS5 检索索引",
    upload_hdr: "1. 拖拽导入文献（Zotero .ris / .bib / .csv / 本地 .pdf）",
    drop_main: "把 .pdf / .ris / .bib / .csv 文件拖到这里，或点击选择",
    drop_sub: "同 DOI 或同标题的 Zotero 题录 + PDF 会自动智能合并补全全文，不会重复建档",
    chk_cr: "PDF 联网补全 Crossref 题录", chk_auto: "导入后自动分析 + 建全文索引",
    btn_oa: "OpenAlex 拉取", analyze_hdr: "2. 一键分析、六维筛查指标与全文 FTS5 索引",
    chk_ft_idx: "将 PDF 正文写入 FTS5 全文检索索引（自动剔除 References）",
    btn_an: "⚡ 一键分析全库并刷新索引", btn_dash: "📊 查看交互看板", btn_dl: "⬇️ 下载单文件离线 HTML",
    method_note: "注：自动生成的验证等级（L0–L4）与 6 维评分是可追溯的辅助筛查与待核验指标，每条结果均可点击“规则溯源”查看原文证据片段，并支持人工覆盖（manual > auto）。",
    search_hdr: "3. 毫秒级全文检索（标题 + 摘要 + PDF 正文）",
    chk_ft_only: "仅含全文", chk_code_only: "仅开源代码", btn_search: "🔍 检索",
    disc_hdr: "4. 跨学科 L3 结构发现、5 级研究空白与证据链自检雷达",
    chk_pure: "仅看纯结构类比灵感", btn_disc: "🧭 生成跨学科发现报告", btn_bt: "🕰️ 历史回溯检验",
    dash_btn: "📊 打开完整离线交互看板", explain_btn: "规则溯源",
  }},
  en: {{
    kpi_total: "Total Papers", kpi_ft: "With PDF Fulltext", kpi_an: "Analyzed Papers", kpi_fts: "FTS5 Indexed Rows",
    upload_hdr: "1. Drag & Drop Ingestion (Zotero .ris / .bib / .csv / Local .pdf)",
    drop_main: "Drop .pdf / .ris / .bib / .csv files here, or click to browse",
    drop_sub: "Matching DOI or title automatically merges local PDFs into existing Zotero/RIS records without duplicates",
    chk_cr: "Enrich PDFs via Crossref API", chk_auto: "Auto-analyze & index after upload",
    btn_oa: "Fetch OpenAlex", analyze_hdr: "2. One-Click Analysis, 6D Screening Indicators & Full-Text FTS5",
    chk_ft_idx: "Index cleaned PDF full-text body into FTS5 (references stripped)",
    btn_an: "⚡ Analyze Corpus & Rebuild FTS5", btn_dash: "📊 Open Observatory", btn_dl: "⬇️ Download Offline HTML",
    method_note: "Note: Automated validation tiers (L0–L4) and 6D scores are traceable screening indicators for human review. Click 'Explain' on any hit to inspect exact matched rules and text snippets.",
    search_hdr: "3. Instant Full-Text Search (Title + Abstract + PDF Body)",
    chk_ft_only: "Fulltext only", chk_code_only: "Open-code only", btn_search: "🔍 Search",
    disc_hdr: "4. L3 Cross-Disciplinary Discovery, 5-Level Gaps & Evidence-Chain Radar",
    chk_pure: "Pure structural analogies only", btn_disc: "🧭 Run Discovery Engine", btn_bt: "🕰️ Historical Backtest",
    dash_btn: "📊 Open Full Offline Dashboard", explain_btn: "Explain",
  }}
}};

function applyLang() {{
  const dict = I18N[LANG] || I18N.zh;
  document.querySelectorAll("[data-i18n]").forEach(el => {{
    const k = el.getAttribute("data-i18n");
    if (dict[k]) el.textContent = dict[k];
  }});
  const db = document.getElementById("dashBtn");
  db.href = "/dashboard?lang=" + LANG;
  db.textContent = dict.dash_btn;
}}
function toggleLang() {{
  LANG = LANG === "zh" ? "en" : "zh";
  applyLang();
  runSearch();
}}
function escHtml(s) {{
  return String(s || "").replace(/[&<>"]/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}})[c]);
}}
function formatSnippet(s) {{
  return escHtml(s || "").replace(/\\[([^\\]]+)\\]/g, "<mark>$1</mark>");
}}

async function refreshStatus() {{
  const r = await fetch("/api/status");
  const d = await r.json();
  document.getElementById("kTotal").textContent = d.total_papers;
  document.getElementById("kDb").textContent = d.db_path.split(/[\\\\/]/).slice(-2).join("/");
  document.getElementById("kFt").textContent = d.fulltext_papers;
  document.getElementById("kPdfState").innerHTML = d.pdf_support
    ? '<span class="pill-ok">pypdf ready</span>'
    : '<span class="pill-warn">install paperlens[pdf] for PDF</span>';
  document.getElementById("kAn").textContent = d.analyzed_papers;
  document.getElementById("kProf").textContent = Object.keys(d.profile_counts || {{}}).length + " active profiles";
  document.getElementById("kFts").textContent = d.fts_indexed_rows;
  document.getElementById("kTok").textContent = "tokenizer: " + d.fts_tokenizer;
  document.getElementById("dbPathLabel").textContent = "Local DB: " + d.db_path + " · v" + d.version;

  const sel = document.getElementById("profileSelect");
  const dsel = document.getElementById("discTargetProfile");
  if (sel.options.length <= 1 && d.available_profiles) {{
    d.available_profiles.forEach(p => {{
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.id + " — " + p.name;
      sel.appendChild(opt);
      if (dsel) {{
        const opt2 = opt.cloneNode(true);
        dsel.appendChild(opt2);
      }}
    }});
  }}
}}

const dz = document.getElementById("dropzone");
const fi = document.getElementById("fileInput");
dz.addEventListener("click", () => fi.click());
dz.addEventListener("dragover", e => {{ e.preventDefault(); dz.classList.add("dragover"); }});
dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
dz.addEventListener("drop", e => {{
  e.preventDefault(); dz.classList.remove("dragover");
  if (e.dataTransfer.files && e.dataTransfer.files.length) uploadFiles(e.dataTransfer.files);
}});
fi.addEventListener("change", () => {{ if (fi.files.length) uploadFiles(fi.files); fi.value = ""; }});

function readAsBase64(file) {{
  return new Promise((resolve, reject) => {{
    const fr = new FileReader();
    fr.onload = () => resolve(fr.result);
    fr.onerror = reject;
    fr.readAsDataURL(file);
  }});
}}

async function uploadFiles(fileList) {{
  const log = document.getElementById("ingestLog");
  log.textContent = "Uploading & ingesting " + fileList.length + " file(s)...";
  const payloadFiles = [];
  for (const f of fileList) {{
    const b64 = await readAsBase64(f);
    payloadFiles.push({{ name: f.name, content_base64: b64 }});
  }}
  const res = await fetch("/api/upload", {{
    method: "POST",
    headers: {{ "Content-Type": "application/json" }},
    body: JSON.stringify({{
      files: payloadFiles,
      crossref_enrich: document.getElementById("chkCrossref").checked,
      fts_tokenizer: document.getElementById("tokSelect").value,
    }})
  }});
  const data = await res.json();
  log.textContent = JSON.stringify(data, null, 2);
  await refreshStatus();
  if (document.getElementById("chkAutoAnalyze").checked && ((data.inserted || 0) + (data.merged_existing || 0) > 0)) {{
    await runAnalyze();
  }} else {{
    await runSearch();
  }}
}}

async function fetchOpenAlex() {{
  const q = document.getElementById("oaQuery").value.trim();
  if (!q) return;
  const log = document.getElementById("ingestLog");
  const btn = document.getElementById("oaBtn");
  btn.disabled = true;
  log.textContent = "Fetching OpenAlex records for: " + q + " ...";
  try {{
    const res = await fetch("/api/openalex", {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{ query: q, max_records: Number(document.getElementById("oaMax").value) || 25 }})
    }});
    const data = await res.json();
    log.textContent = JSON.stringify(data, null, 2);
    await refreshStatus();
    if (document.getElementById("chkAutoAnalyze").checked && ((data.inserted || 0) + (data.merged_existing || 0) > 0)) {{
      await runAnalyze();
    }}
  }} finally {{
    btn.disabled = false;
  }}
}}

async function runAnalyze() {{
  const btn = document.getElementById("anBtn");
  const log = document.getElementById("analyzeLog");
  btn.disabled = true;
  log.textContent = "Running multi-domain analysis & building FTS5 index...";
  try {{
    const res = await fetch("/api/analyze", {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{
        fts_tokenizer: document.getElementById("tokSelect").value,
        profile: document.getElementById("profileSelect").value || null,
        include_fulltext: document.getElementById("chkIncludeFt").checked,
      }})
    }});
    const data = await res.json();
    log.textContent = JSON.stringify(data, null, 2);
    await refreshStatus();
    await runSearch();
  }} finally {{
    btn.disabled = false;
  }}
}}

async function runSearch() {{
  const q = document.getElementById("qInput").value.trim();
  const ft = document.getElementById("chkFtOnly").checked ? "1" : "0";
  const code = document.getElementById("chkCodeOnly").checked ? "1" : "0";
  const url = "/api/search?q=" + encodeURIComponent(q) + "&fulltext=" + ft + "&code_only=" + code + "&limit=25";
  const r = await fetch(url);
  const data = await r.json();
  const box = document.getElementById("results");
  document.getElementById("searchCount").textContent = (data.hits || []).length + " results";
  const dict = I18N[LANG] || I18N.zh;
  if (!data.hits || !data.hits.length) {{
    box.innerHTML = '<div style="color:var(--muted);font-size:13px;padding:10px 2px">No matching papers yet. Upload files or broaden your query.</div>';
    return;
  }}
  box.innerHTML = data.hits.map(h => `
    <div class="hit">
      <div class="hit-top">
        <div class="hit-title">${{escHtml(h.title)}}</div>
        <button class="btn" style="padding:4px 10px;font-size:12px" onclick="explainHit('${{encodeURIComponent(h.paper_id)}}')">${{dict.explain_btn}}</button>
      </div>
      <div class="badges">
        <span class="badge">${{h.year || "----"}}</span>
        <span class="badge">${{escHtml(h.journal || "Unknown Venue")}}</span>
        ${{h.profile ? `<span class="badge">${{escHtml(h.profile)}}</span>` : ""}}
        ${{h.tier !== null && h.tier !== undefined ? `<span class="badge tier">L${{h.tier}}</span>` : ""}}
        ${{h.method ? `<span class="badge">${{escHtml(h.method)}}</span>` : ""}}
        ${{h.fulltext ? `<span class="badge ft">Full-Text</span>` : `<span class="badge">Abstract</span>`}}
        <span class="badge">Cites: ${{h.citations || 0}}</span>
      </div>
      ${{h.snippet ? `<div class="snip">${{formatSnippet(h.snippet)}}</div>` : ""}}
    </div>
  `).join("");
}}

function renderRuleList(title, items) {{
  if (!items || !items.length) {{
    return `<div class="exp-sec"><h3>${{escHtml(title)}}</h3><div style="color:var(--muted);font-size:12px">${{LANG === "zh" ? "未命中显式规则（已回退默认）" : "No explicit rules matched (fallback applied)"}}</div></div>`;
  }}
  const htmlItems = items.map(r => `
    <div class="exp-rule">
      <div class="rl">${{escHtml(r.label || r.tier_label || "-")}}</div>
      <div class="rs">scope: <code>${{escHtml(r.scope || "-")}}</code>${{r.hits ? ` · hits: ${{r.hits}}` : ""}}${{r.score ? ` · score: ${{r.score}}` : ""}}</div>
      ${{r.snippet ? `<div class="rq">“${{escHtml(r.snippet)}}”</div>` : ""}}
    </div>
  `).join("");
  return `<div class="exp-sec"><h3>${{escHtml(title)}}</h3>${{htmlItems}}</div>`;
}}

function renderExplainHtml(d) {{
  const isZh = LANG === "zh";
  const rt = d.routing || {{}};
  const rm = d.rules_matched || {{}};
  const cb = d.confidence_breakdown || {{}};
  const val = rm.validation || {{}};
  const os = rm.open_science || {{}};
  const urls = (os.code_urls || []).map(u => `<a href="${{escHtml(u)}}" target="_blank" style="color:var(--accent)">${{escHtml(u)}}</a>`).join(" · ");

  const valBlock = val && (val.tier !== undefined || val.label)
    ? `<div class="exp-sec">
         <h3>${{isZh ? "实证验证阶梯（L0–L4）" : "Validation Ladder (L0–L4)"}}</h3>
         <div class="exp-rule">
           <div class="rl">L${{val.tier ?? 0}} — ${{escHtml(val.label || "-")}}</div>
           <div class="rs">scope: <code>${{escHtml(val.scope || "-")}}</code></div>
           ${{val.snippet ? `<div class="rq">“${{escHtml(val.snippet)}}”</div>` : ""}}
         </div>
       </div>`
    : "";

  const osBlock = `<div class="exp-sec">
    <h3>${{isZh ? "开放科学、伦理与结论审慎度" : "Open Science, Ethics & Claim Calibration"}}</h3>
    <div class="rs">${{isZh ? "开源等级" : "Open Science"}}: <strong>${{escHtml(os.tier || "-")}}</strong> · ${{isZh ? "伦理/IRB" : "Ethics/IRB"}}: <strong>${{rm.ethics_irb_detected ? "Yes" : "No"}}</strong> · ${{isZh ? "结论审慎度" : "Claim Tone"}}: <strong>${{escHtml(rm.claim_calibration || "-")}}</strong></div>
    ${{urls ? `<div class="rs" style="margin-top:6px">${{isZh ? "代码/数据仓库" : "Repositories"}}: ${{urls}}</div>` : ""}}
    ${{os.snippet ? `<div class="rq">“${{escHtml(os.snippet)}}”</div>` : ""}}
  </div>`;

  return `
    <div class="exp-meta">
      <div class="exp-kv"><div class="k">${{isZh ? "匹配学科画像" : "Domain Profile"}}</div><div class="v">${{escHtml(rt.profile_id || "-")}}</div></div>
      <div class="exp-kv"><div class="k">${{isZh ? "路由依据" : "Routing Reason"}}</div><div class="v">${{escHtml(rt.reason || "-")}}</div></div>
      <div class="exp-kv"><div class="k">${{isZh ? "文本范围" : "Evidence Scope"}}</div><div class="v">${{escHtml(d.evidence_scope || "-")}}</div></div>
      <div class="exp-kv"><div class="k">${{isZh ? "规则置信度" : "Confidence"}}</div><div class="v">${{cb.final_confidence ?? "-"}}</div></div>
    </div>
    ${{valBlock}}
    ${{renderRuleList(isZh ? "研究方法命中证据" : "Matched Method Rules", rm.methods)}}
    ${{renderRuleList(isZh ? "研究设计与稳健性检验" : "Study Design & Rigor", [...(rm.design || []), ...(rm.rigor || [])])}}
    ${{renderRuleList(isZh ? "核心结果与理论框架" : "Outcomes & Theoretical Lens", [...(rm.outcomes || []), ...(rm.theory || [])])}}
    ${{renderRuleList(isZh ? "局限性披露证据" : "Acknowledged Limitations", rm.limitations)}}
    ${{osBlock}}
    <details class="raw-json">
      <summary>${{isZh ? "查看原始技术追溯 JSON（供复现/调试）" : "Inspect Raw Provenance JSON (for debugging)"}}</summary>
      <pre>${{escHtml(JSON.stringify(d, null, 2))}}</pre>
    </details>
  `;
}}

async function explainHit(encodedId) {{
  const r = await fetch("/api/explain?paper_id=" + encodedId);
  const d = await r.json();
  document.getElementById("modalTitle").textContent = (LANG === "zh" ? "规则溯源与原文证据：" : "Rule Provenance: ") + (d.title || decodeURIComponent(encodedId));
  document.getElementById("modalBody").innerHTML = renderExplainHtml(d);
  document.getElementById("modalBg").classList.add("open");
}}
function closeModal() {{ document.getElementById("modalBg").classList.remove("open"); }}
function openDashboard() {{ window.open("/dashboard?lang=" + LANG, "_blank"); }}
function downloadDashboard() {{ window.location.href = "/dashboard?lang=" + LANG + "&download=1"; }}

async function runDiscover() {{
  const btn = document.getElementById("discBtn");
  const out = document.getElementById("discOut");
  const meta = document.getElementById("discMeta");
  const q = document.getElementById("discQuery").value.trim();
  const tp = document.getElementById("discTargetProfile").value;
  const yr = document.getElementById("discAsOfYear").value.trim();
  const pure = document.getElementById("chkPureOnly").checked ? "1" : "0";
  btn.disabled = true;
  out.innerHTML = LANG === "zh" ? "正在执行 L3 数学结构匹配、5 级空白分级与证据链自检..." : "Running L3 structural discovery, 5-level gap grading & evidence-chain screening...";
  try {{
    let url = "/api/discover?q=" + encodeURIComponent(q) + "&lang=" + LANG + "&pure_only=" + pure + "&top_k=8";
    if (tp) url += "&target_profile=" + encodeURIComponent(tp);
    if (yr) url += "&as_of_year=" + encodeURIComponent(yr);
    const r = await fetch(url);
    const d = await r.json();
    if (d.error) {{ out.textContent = "Error: " + d.error; return; }}
    const sm = d.scale_metadata || {{}};
    meta.textContent = `${{sm.temporal_eligible_rows || 0}}/${{sm.total_corpus_rows || 0}} papers · shortlist ${{sm.candidate_pool_size || 0}} (${{sm.retrieval_mode || "-"}}) · ${{sm.elapsed_ms || 0}} ms`;
    out.innerHTML = renderDiscoveryHtml(d);
  }} finally {{
    btn.disabled = false;
  }}
}}

async function runBacktest() {{
  const btn = document.getElementById("btBtn");
  const out = document.getElementById("discBacktestOut");
  const tp = document.getElementById("discTargetProfile").value;
  const yrRaw = document.getElementById("discAsOfYear").value.trim();
  const hzRaw = document.getElementById("discHorizon").value.trim();
  const cutoff = yrRaw ? Number(yrRaw) : 2020;
  const horizon = hzRaw ? Number(hzRaw) : 5;
  btn.disabled = true;
  out.innerHTML = `<div class="disc-box">${{LANG === "zh" ? "正在执行出版年份截断历史回溯检验..." : "Running publication-cutoff historical backtest..."}}</div>`;
  try {{
    const res = await fetch("/api/discover/backtest", {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{
        cutoff_year: cutoff,
        horizon_years: horizon,
        target_profile: tp || null,
        top_k: 8,
        random_trials: 200,
        seed: 42,
        lang: LANG,
      }})
    }});
    const d = await res.json();
    if (!res.ok || d.error) {{
      out.innerHTML = `<div class="disc-box" style="color:var(--err)">Error: ${{escHtml(d.error || ("HTTP " + res.status))}}</div>`;
      return;
    }}
    out.innerHTML = renderBacktestHtml(d);
  }} finally {{
    btn.disabled = false;
  }}
}}

function renderBacktestHtml(d) {{
  const isZh = LANG === "zh";
  const m = d.metrics || {{}};
  const prec = m.precision_pct !== null && m.precision_pct !== undefined ? `${{m.precision_pct}}%` : "N/A";
  const ci = m.precision_ci95 ? `[${{m.precision_ci95[0]}}–${{m.precision_ci95[1]}}%]` : "N/A";
  const rand = m.random_baseline_precision !== null && m.random_baseline_precision !== undefined ? `${{(m.random_baseline_precision * 100).toFixed(1)}}%` : "N/A";
  const lift = m.lift_over_random !== null && m.lift_over_random !== undefined ? `${{m.lift_over_random}}x` : "N/A";
  const preds = d.predictions || [];
  const rows = preds.length
    ? `<table class="disc-tbl"><thead><tr><th>#</th><th>${{isZh ? "预测迁移方法" : "Predicted Method"}}</th><th>${{isZh ? "来源学科" : "Source"}}</th><th>Score</th><th>${{isZh ? "后续采用" : "Adopted?"}}</th><th>${{isZh ? "未来篇数" : "Future N"}}</th><th>${{isZh ? "滞后(年)" : "Lag"}}</th></tr></thead><tbody>${{
        preds.map((p, i) => `<tr><td>${{i + 1}}</td><td>${{escHtml(p.source_method)}}</td><td><code>${{escHtml(p.source_profile)}}</code></td><td>${{p.score}}</td><td><span class="badge ${{p.adoption_hit ? "ft" : ""}}">${{p.adoption_hit ? "YES" : "No"}}</span></td><td>${{p.future_papers_n}}</td><td>${{p.years_to_adoption !== null && p.years_to_adoption !== undefined ? p.years_to_adoption : "-"}}</td></tr>`).join("")
      }}</tbody></table>`
    : `<div class="disc-sub">${{isZh ? "该截断年份前未产生可评估的跨学科新方法预测（可调整截断年份或补充语料）。" : "No novel cross-domain predictions available before this cutoff year."}}</div>`;
  return `
    <div class="disc-box">
      <h3>🕰️ ${{isZh ? "历史回溯检验结果" : "Historical Backtest Result"}} (year ≤ ${{d.cutoff_year}} → ${{d.future_window[0]}}–${{d.future_window[1]}} · Target: ${{escHtml(d.target_profile || "-")}})</h3>
      <div class="badges">
        <span class="badge tier">Precision@K: ${{prec}} ${{ci}}</span>
        <span class="badge">Hits: ${{m.adoption_hits ?? 0}}/${{d.evaluated_k ?? 0}}</span>
        <span class="badge">Random: ${{rand}}</span>
        <span class="badge">Lift: ${{lift}} (p=${{m.randomization_p_value ?? "N/A"}})</span>
        <span class="badge">Hist: ${{d.historical_eligible_rows ?? 0}} · Fut: ${{d.future_target_rows ?? 0}}</span>
      </div>
      <div class="disc-sub" style="margin-top:4px">${{escHtml(d.note || "")}}</div>
      ${{rows}}
    </div>`;
}}

function renderDiscoveryHtml(d) {{
  const isZh = LANG === "zh";
  const tr = d.transfers || {{}};
  const gaps = d.gaps || {{}};
  const fr = d.frontiers || {{}};
  const ev = d.evidence || {{}};

  const motifsHtml = (tr.query_motifs || []).length
    ? `<div class="badges" style="margin-bottom:10px">${{(tr.query_motifs || []).map(m => `<span class="badge pure">🧩 ${{escHtml(m.label)}} (${{m.weight}})</span>`).join("")}}</div>`
    : "";

  const cards = tr.transfer_cards || [];
  const cardsHtml = cards.length
    ? `<div class="disc-grid">${{cards.map(c => {{
        const feas = c.feasibility || {{}};
        const ge = c.gap_evidence || {{}};
        const fClass = feas.status === "blocked_as_stated" ? "err" : (feas.status === "conditional" ? "warn" : "ft");
        const aligned = (feas.verified_alignments || []).slice(0, 2).map(va => `<span class="badge ft">✓ ${{escHtml(va.rule_id)}}</span>`).join("");
        const conflicts = (feas.assumption_conflicts || []).slice(0, 2).map(cf => `<li><strong>[${{escHtml(cf.rule_id)}}]</strong> ${{escHtml(cf.source_assumption)}} ↔ ${{escHtml(cf.target_constraint)}}</li>`).join("");
        const precs = (feas.precautions || []).slice(0, 2).map(pr => `<li><strong>[${{escHtml(pr.rule_id)}}]</strong> ${{escHtml(pr.check_prompt)}}</li>`).join("");
        const anchors = (c.anchors || []).slice(0, 2).map(a => `<div class="disc-anchor"><strong>[L${{a.validation_tier}} | ${{a.year || "----"}}]</strong> ${{escHtml(a.title)}} <span style="color:var(--muted)">(${{escHtml(a.journal || "-")}})</span>${{a.evidence_snippet ? `<div style="color:var(--muted);margin-top:3px">“${{escHtml(a.evidence_snippet)}}”</div>` : ""}}</div>`).join("");
        const adjInfo = ge.adjacent_total_n !== undefined ? `<span class="badge">${{isZh ? "相邻" : "Adj"}}: ${{ge.adjacent_total_n}} (L3/L4: ${{ge.adjacent_l34_n ?? 0}})</span>` : "";
        return `
          <div class="disc-card ${{c.pure_structural_analogy ? "pure" : ""}}">
            <div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start">
              <h3>${{escHtml(c.source_method)}}</h3>
              <span class="badge tier">${{c.score}}</span>
            </div>
            <div class="badges">
              <span class="badge">${{isZh ? "来源" : "From"}}: ${{escHtml(c.source_profile)}}</span>
              ${{c.pure_structural_analogy ? `<span class="badge pure">${{isZh ? "纯结构类比" : "Pure Analogy"}}</span>` : ""}}
              <span class="badge">${{escHtml(c.gap_grade_label || c.gap_grade)}}</span>
              ${{adjInfo}}
              <span class="badge ${{fClass}}">${{escHtml(feas.status || "-")}}</span>
              ${{aligned}}
            </div>
            ${{(c.shared_motifs || []).length ? `<div class="disc-sub"><strong>${{isZh ? "共享数学结构" : "Shared Motifs"}}:</strong> ${{c.shared_motifs.map(m => escHtml(m.label)).join(" · ")}}</div>` : ""}}
            ${{ge.reason ? `<div class="disc-sub">${{escHtml(ge.reason)}}</div>` : ""}}
            ${{conflicts ? `<ul style="margin:2px 0 2px 16px;padding:0;font-size:12px;color:#fcd34d">${{conflicts}}</ul>` : ""}}
            ${{precs ? `<ul style="margin:2px 0 2px 16px;padding:0;font-size:11.5px;color:#93c5fd">${{precs}}</ul>` : ""}}
            ${{anchors}}
          </div>`;
      }}).join("")}}</div>`
    : `<div class="disc-sub">${{isZh ? "当前语料暂未发现跨学科方法迁移卡片（尝试导入更多学科文献或输入具体研究问题）。" : "No cross-disciplinary transfer cards matched yet."}}</div>`;

  const cpg = gaps.cross_profile_method_gaps || [];
  const gapsTbl = cpg.length
    ? `<table class="disc-tbl"><thead><tr><th>${{isZh ? "跨学科方法概念" : "Method Concept"}}</th><th>${{isZh ? "5级空白分级" : "Epistemic Grade"}}</th><th>${{isZh ? "目标学科 N" : "Target N"}}</th><th>${{isZh ? "相邻学科 N (L3/L4)" : "Adjacent N (L3/L4)"}}</th><th>${{isZh ? "机会分" : "Opp Score"}}</th></tr></thead><tbody>${{
        cpg.slice(0, 6).map(g => `<tr><td>${{escHtml(g.method_label)}}</td><td><span class="badge">${{escHtml(g.grade_label)}}</span></td><td>${{g.direct_target_n}}</td><td>${{g.adjacent_total_n}} (${{g.adjacent_l34_n}} / ${{g.adjacent_l34_pct}}%)</td><td><strong>${{g.opportunity_score}}</strong></td></tr>`).join("")
      }}</tbody></table>`
    : `<div class="disc-sub">${{isZh ? "当前语料规模尚不足以生成跨学科方法空白矩阵。" : "Not enough multi-profile coverage for cross-discipline gap matrix."}}</div>`;

  const clues = ev.screening_clues || [];
  const evSummary = ev.summary || {{}};
  const cluesHtml = clues.length
    ? clues.slice(0, 5).map(cl => `<div class="disc-anchor" style="margin-top:6px"><span class="badge ${{cl.severity === "high" ? "err" : "warn"}}">${{cl.severity.toUpperCase()}} · ${{cl.evidence_scope}} · L${{cl.validation_tier}}</span> <strong>${{escHtml(cl.title)}}</strong> (${{cl.year || "----"}})<div style="color:#cbd5e1;margin-top:3px">${{cl.tension_signals.map(escHtml).join("；")}}</div></div>`).join("")
    : `<div class="disc-sub">${{isZh ? "未检测到高张力证据链线索。" : "No high-tension evidence-chain clues detected."}}</div>`;

  return `
    ${{motifsHtml}}
    <div class="disc-box">
      <h3>${{isZh ? "1. 跨学科 L3 结构方法迁移灵感卡（含假设冲突护栏）" : "1. Cross-Disciplinary L3 Method-Transfer Cards (with Assumption Guardrails)"}}</h3>
      ${{cardsHtml}}
    </div>
    <div class="disc-box">
      <h3>${{isZh ? "2. 5 级研究空白矩阵（目标学科: " + escHtml(d.target_profile || "-") + "）" : "2. Five-Level Epistemic Research Gaps (Target: " + escHtml(d.target_profile || "-") + ")"}}</h3>
      <div class="disc-sub">${{escHtml(gaps.epistemic_disclaimer || "")}}</div>
      ${{gapsTbl}}
    </div>
    <div class="disc-box">
      <h3>${{isZh ? "3. 证据链与可复现性自检雷达（仅人工复核线索）" : "3. Evidence-Chain & Reproducibility Screening Radar (Human Review Only)"}}</h3>
      <div class="disc-sub">${{escHtml(ev.integrity_disclaimer || "")}} · Eligible: ${{evSummary.total_eligible || 0}} (FT: ${{evSummary.fulltext_eligible || 0}}) · High-Rigor FT Exemplars: ${{evSummary.high_rigor_fulltext_exemplars || 0}}</div>
      ${{cluesHtml}}
    </div>
  `;
}}

applyLang();
refreshStatus().then(runSearch);
</script>
</body>
</html>
"""


def create_server(
    db_path: str | Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    lang: str = "zh",
    profiles_config: str | Path | None = None,
) -> ThreadingHTTPServer:
    """Create a configured localhost ThreadingHTTPServer for PaperLens Local Studio."""
    resolved_db = Path(db_path).resolve()
    if profiles_config:
        register_profile_overrides(profiles_config)
    # Ensure DB exists & legacy FTS5 index is immediately upgraded + repopulated on startup
    conn = connect(resolved_db, readonly=False)
    try:
        _ensure_fts_ready(conn, resolved_db)
    finally:
        conn.close()

    write_lock = threading.Lock()
    default_lang = "en" if lang == "en" else "zh"

    class StudioHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            # Keep terminal output quiet unless debugging
            return

        def _send_bytes(self, body: bytes, content_type: str, status: int = 200, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, obj: Any, status: int = 200) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(raw, "application/json; charset=utf-8", status=status)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            # Cap single upload request at 128 MB to prevent accidental memory exhaustion
            if length > 128 * 1024 * 1024:
                raise ValueError("Payload exceeds 128 MB limit")
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)

            try:
                if parsed.path in ("/", "/index.html"):
                    html_doc = _studio_html(default_lang=default_lang).encode("utf-8")
                    self._send_bytes(html_doc, "text/html; charset=utf-8")
                    return

                if parsed.path == "/api/status":
                    self._send_json(_corpus_status(resolved_db))
                    return

                if parsed.path == "/api/search":
                    q = (qs.get("q") or [""])[0]
                    ft_only = (qs.get("fulltext") or ["0"])[0] == "1"
                    code_only = (qs.get("code_only") or ["0"])[0] == "1"
                    limit = min(100, max(1, int((qs.get("limit") or ["25"])[0])))
                    conn = connect(resolved_db, readonly=True)
                    try:
                        hits = search_papers(
                            conn,
                            q,
                            fulltext_only=ft_only,
                            code_only=code_only,
                            limit=limit,
                        )
                    finally:
                        conn.close()
                    self._send_json(
                        {
                            "query": q,
                            "hits": [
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
                        }
                    )
                    return

                if parsed.path == "/api/explain":
                    pid = (qs.get("paper_id") or [""])[0]
                    if not pid:
                        self._send_json({"error": "Missing paper_id"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    conn = connect(resolved_db, readonly=True)
                    try:
                        trace = explain_paper(conn, resolved_db, pid)
                    finally:
                        conn.close()
                    self._send_json(trace)
                    return

                if parsed.path == "/api/discover":
                    q = (qs.get("q") or [""])[0]
                    tp = (qs.get("target_profile") or [""])[0].strip() or None
                    req_lang = (qs.get("lang") or [default_lang])[0]
                    pure_only = (qs.get("pure_only") or ["0"])[0] == "1"
                    try:
                        top_k = min(30, max(1, int((qs.get("top_k") or ["8"])[0])))
                        max_cand = min(10000, max(200, int((qs.get("max_candidates") or ["2500"])[0])))
                    except ValueError:
                        self._send_json({"error": "Invalid integer parameter for top_k or max_candidates"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    as_of_raw = (qs.get("as_of_year") or [""])[0].strip()
                    as_of_yr: int | None = None
                    if as_of_raw:
                        try:
                            as_of_yr = int(as_of_raw)
                        except ValueError:
                            self._send_json({"error": f"Invalid as_of_year: {as_of_raw!r} (expected integer 1900-2030)"}, status=HTTPStatus.BAD_REQUEST)
                            return
                        if not (1900 <= as_of_yr <= 2030):
                            self._send_json({"error": f"as_of_year out of valid range 1900-2030: {as_of_yr}"}, status=HTTPStatus.BAD_REQUEST)
                            return
                    conn = connect(resolved_db, readonly=True)
                    try:
                        res = run_discovery(
                            conn,
                            query=q,
                            target_profile=tp,
                            top_k=top_k,
                            max_candidates=max_cand,
                            as_of_year=as_of_yr,
                            pure_analogies_only=pure_only,
                            lang="en" if req_lang == "en" else "zh",
                        )
                    finally:
                        conn.close()
                    self._send_json(res)
                    return

                if parsed.path == "/dashboard":
                    req_lang = (qs.get("lang") or [default_lang])[0]
                    download = (qs.get("download") or ["0"])[0] == "1"
                    conn = connect(resolved_db, readonly=True)
                    try:
                        html_str = build_dashboard_html(conn, lang="en" if req_lang == "en" else "zh")
                    finally:
                        conn.close()
                    extra = None
                    if download:
                        extra = {"Content-Disposition": f'attachment; filename="paperlens_observatory_{req_lang}.html"'}
                    self._send_bytes(html_str.encode("utf-8"), "text/html; charset=utf-8", extra_headers=extra)
                    return

                self._send_json({"error": f"Not found: {parsed.path}"}, status=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            try:
                body = self._read_json_body()
                if parsed.path == "/api/upload":
                    files = body.get("files") or []
                    if not isinstance(files, list) or not files:
                        self._send_json({"error": "No files supplied"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    with write_lock:
                        res = _ingest_uploaded_files(
                            resolved_db,
                            files,
                            crossref_enrich=bool(body.get("crossref_enrich", False)),
                            domain_tag=str(body.get("domain_tag") or ""),
                            fts_tokenizer=body.get("fts_tokenizer"),
                        )
                    self._send_json(res)
                    return

                if parsed.path == "/api/openalex":
                    q = str(body.get("query") or "").strip()
                    if not q:
                        self._send_json({"error": "Empty query"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    max_rec = min(200, max(1, int(body.get("max_records") or 25)))
                    with write_lock:
                        conn = connect(resolved_db, readonly=False)
                        try:
                            res = ingest_openalex(conn, q, max_records=max_rec)
                        finally:
                            conn.close()
                    self._send_json(res)
                    return

                if parsed.path == "/api/analyze":
                    fts_tok = body.get("fts_tokenizer") or None
                    prof = body.get("profile") or None
                    inc_ft = bool(body.get("include_fulltext", True))
                    with write_lock:
                        conn = connect(resolved_db, readonly=False)
                        try:
                            res = run_batch_analysis(
                                conn,
                                resolved_db,
                                profile_override=prof,
                                rebuild_fts=True,
                                fts_tokenizer=fts_tok,
                                include_fulltext_in_fts=inc_ft,
                            )
                        finally:
                            conn.close()
                    self._send_json(res)
                    return

                if parsed.path == "/api/rebuild-fts":
                    fts_tok = body.get("fts_tokenizer") or "trigram"
                    inc_ft = bool(body.get("include_fulltext", True))
                    with write_lock:
                        conn = connect(resolved_db, readonly=False)
                        try:
                            details = rebuild_fts_index(
                                conn,
                                db_path=resolved_db,
                                fts_tokenizer=fts_tok,
                                include_fulltext=inc_ft,
                                return_details=True,
                            )
                            conn.commit()
                        finally:
                            conn.close()
                    self._send_json(details)
                    return

                if parsed.path == "/api/discover/backtest":
                    try:
                        cutoff_raw = body.get("cutoff_year", 2020)
                        cutoff = int(cutoff_raw) if cutoff_raw is not None and str(cutoff_raw).strip() != "" else 2020
                        horizon = min(15, max(1, int(body.get("horizon_years", 5) if body.get("horizon_years") is not None else 5)))
                        top_k = min(30, max(1, int(body.get("top_k", 10) if body.get("top_k") is not None else 10)))
                        max_cand = min(10000, max(200, int(body.get("max_candidates", 2500) if body.get("max_candidates") is not None else 2500)))
                        trials = min(1000, max(20, int(body.get("random_trials", 200) if body.get("random_trials") is not None else 200)))
                        seed_raw = body.get("seed", 42)
                        seed = int(seed_raw) if seed_raw is not None and str(seed_raw).strip() != "" else 42
                    except (TypeError, ValueError) as exc:
                        self._send_json({"error": f"Invalid numeric parameter: {exc}"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    if not (1900 <= cutoff <= 2030):
                        self._send_json({"error": f"cutoff_year out of valid range 1900-2030: {cutoff}"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    tp = (str(body.get("target_profile") or "").strip()) or None
                    req_lang = "en" if body.get("lang") == "en" else "zh"
                    conn = connect(resolved_db, readonly=True)
                    try:
                        bt = backtest_discovery(
                            conn,
                            cutoff_year=cutoff,
                            horizon_years=horizon,
                            target_profile=tp,
                            top_k=top_k,
                            max_candidates=max_cand,
                            random_trials=trials,
                            seed=seed,
                            lang=req_lang,
                        )
                    finally:
                        conn.close()
                    self._send_json(bt)
                    return

                self._send_json({"error": f"Not found: {parsed.path}"}, status=HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    # Register common mime types silently if needed
    mimetypes.init()
    return ThreadingHTTPServer((host, int(port)), StudioHandler)


def run_studio_server(
    db_path: str | Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    lang: str = "zh",
    profiles_config: str | Path | None = None,
    open_browser: bool = True,
) -> None:
    """Start the blocking localhost PaperLens Studio server until Ctrl+C."""
    srv = create_server(
        db_path,
        host=host,
        port=port,
        lang=lang,
        profiles_config=profiles_config,
    )
    actual_port = srv.server_address[1]
    url = f"http://{host}:{actual_port}/"
    print(f"PaperLens Local Studio v{__version__} running at {url}")
    print(f"Database: {Path(db_path).resolve()}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping PaperLens Local Studio.")
    finally:
        srv.server_close()
