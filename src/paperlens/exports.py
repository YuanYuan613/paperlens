"""Academic citation export (BibTeX, RIS) & PRISMA-style evidence synthesis matrix."""
from __future__ import annotations

import csv
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from .retrieval import search_papers
from .schema import has_table


def _clean_bib_key(paper_id: str, authors: str, year: int | None, title: str) -> str:
    first_author = re.split(r"[;；|,]", authors or "")[0].strip()
    surname = re.sub(r"[^A-Za-z]", "", first_author.split()[-1]) if first_author else "Anon"
    if not surname:
        surname = "Ref"
    first_word = re.findall(r"[A-Za-z]{3,}", title or "")
    kw = first_word[0].lower() if first_word else "paper"
    yr = str(year or "nd")
    suffix = re.sub(r"[^A-Za-z0-9]", "", paper_id)[-4:]
    return f"{surname}{yr}{kw}{suffix}"


def _escape_bib(text: str) -> str:
    return (
        (text or "")
        .replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace("\n", " ")
        .strip()
    )


def _format_bibtex_authors(authors: str) -> str:
    parts = [p.strip() for p in re.split(r"[;；|]", authors or "") if p.strip()]
    if len(parts) > 15:
        parts = parts[:12] + ["others"]
    return " and ".join(parts) if parts else "Unknown"


def fetch_records_for_export(
    conn: sqlite3.Connection,
    *,
    query: str = "",
    profile: str | None = None,
    journal: str | None = None,
    domain: str | None = None,
    year_min: int | None = None,
    year_max: int | None = None,
    tier_min: int | None = None,
    tier_max: int | None = None,
    fulltext_only: bool = False,
    code_only: bool = False,
    limit: int = 100,
) -> list[dict[str, Any]]:
    hits = search_papers(
        conn,
        query,
        profile=profile,
        journal=journal,
        domain=domain,
        year_min=year_min,
        year_max=year_max,
        tier_min=tier_min,
        tier_max=tier_max,
        fulltext_only=fulltext_only,
        code_only=code_only,
        limit=limit,
    )
    if not hits:
        return []
    ids = [h.paper_id for h in hits]
    order = {pid: idx for idx, pid in enumerate(ids)}
    placeholders = ",".join("?" for _ in ids)

    use_v2 = has_table(conn, "paper_analyses") and conn.execute("SELECT COUNT(*) FROM paper_analyses").fetchone()[0] > 0
    if use_v2:
        rows = conn.execute(
            f"""SELECT p.paper_id, p.doi, p.title, p.authors, p.year, p.journal, p.journal_group,
                       p.domain_tag, p.subtopic_tag, p.cited_by_count, p.is_oa, p.oa_url, p.abstract,
                       p.fulltext_source, pa.profile_id, pa.evidence_scope, pa.method_primary,
                       pa.validation_tier, pa.validation_label, pa.primary_outcome,
                       pa.theoretical_lens, pa.causal_or_design, pa.sensitivity_rigor,
                       pa.open_science_tier, pa.code_repo_detected, pa.code_urls_json,
                       pa.limitations_json, pa.claim_calibration, pa.confidence
                FROM papers p
                LEFT JOIN paper_analyses pa ON p.paper_id = pa.paper_id
                WHERE p.paper_id IN ({placeholders})""",
            ids,
        ).fetchall()
    else:
        rows = conn.execute(
            f"""SELECT p.paper_id, p.doi, p.title, p.authors, p.year, p.journal, p.journal_group,
                       p.domain_tag, p.subtopic_tag, p.cited_by_count, p.is_oa, p.oa_url, p.abstract,
                       p.fulltext_source, NULL AS profile_id, p.fulltext_source AS evidence_scope,
                       NULL AS method_primary, NULL AS validation_tier, NULL AS validation_label,
                       NULL AS primary_outcome, NULL AS theoretical_lens, NULL AS causal_or_design,
                       NULL AS sensitivity_rigor, NULL AS open_science_tier, 0 AS code_repo_detected,
                       '[]' AS code_urls_json, '[]' AS limitations_json, NULL AS claim_calibration,
                       0.0 AS confidence
                FROM papers p
                WHERE p.paper_id IN ({placeholders})""",
            ids,
        ).fetchall()

    result = [dict(r) for r in rows]
    result.sort(key=lambda r: order.get(r["paper_id"], 999999))
    return result


def to_bibtex(records: list[dict[str, Any]]) -> str:
    entries: list[str] = []
    seen_keys: set[str] = set()
    for r in records:
        key = _clean_bib_key(r["paper_id"], r.get("authors") or "", r.get("year"), r.get("title") or "")
        base_key = key
        i = 2
        while key in seen_keys:
            key = f"{base_key}_{i}"
            i += 1
        seen_keys.add(key)

        fields = [
            f"  title = {{{_escape_bib(r.get('title') or '')}}}",
            f"  author = {{{_escape_bib(_format_bibtex_authors(r.get('authors') or ''))}}}",
        ]
        if r.get("year"):
            fields.append(f"  year = {{{r['year']}}}")
        if r.get("journal"):
            fields.append(f"  journal = {{{_escape_bib(r['journal'])}}}")
        if r.get("doi"):
            fields.append(f"  doi = {{{r['doi']}}}")
            fields.append(f"  url = {{https://doi.org/{r['doi']}}}")
        elif r.get("oa_url"):
            fields.append(f"  url = {{{r['oa_url']}}}")
        if r.get("method_primary"):
            note = f"PaperLens: profile={r.get('profile_id')}; method={r.get('method_primary')}; tier=L{r.get('validation_tier') or 0}"
            fields.append(f"  note = {{{_escape_bib(note)}}}")

        entries.append(f"@article{{{key},\n" + ",\n".join(fields) + "\n}")
    return "\n\n".join(entries) + ("\n" if entries else "")


def to_ris(records: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for r in records:
        lines = ["TY  - JOUR", f"TI  - {(r.get('title') or '').replace(chr(10), ' ').strip()}"]
        for au in re.split(r"[;；|]", r.get("authors") or "")[:15]:
            au = au.strip()
            if au:
                lines.append(f"AU  - {au}")
        if r.get("year"):
            lines.append(f"PY  - {r['year']}")
        if r.get("journal"):
            lines.append(f"JO  - {r['journal']}")
        if r.get("doi"):
            lines.append(f"DO  - {r['doi']}")
            lines.append(f"UR  - https://doi.org/{r['doi']}")
        if r.get("abstract"):
            clean_abs = re.sub(r"\s+", " ", r["abstract"]).strip()[:1800]
            lines.append(f"AB  - {clean_abs}")
        if r.get("method_primary"):
            lines.append(f"KW  - {r['method_primary']}")
        if r.get("profile_id"):
            lines.append(f"KW  - {r['profile_id']}")
        lines.append("ER  - ")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def to_evidence_matrix_markdown(records: list[dict[str, Any]], title: str = "Evidence Synthesis Matrix") -> str:
    """Render a PRISMA-ready Markdown evidence synthesis table."""
    lines = [
        f"# {title}",
        "",
        f"- **Included studies**: **{len(records)}** (Full-text: **{sum(1 for r in records if r.get('evidence_scope') == 'fulltext')}**)",
        "",
        "| # | Year | Author & Title | Venue | Profile | Method | Tier | Outcome | Open Science | Limitations | DOI |",
        "|---:|---:|---|---|---|---|---:|---|---|---|---|",
    ]
    for idx, r in enumerate(records, 1):
        first_au = re.split(r"[;；|]", r.get("authors") or "")[0].strip()
        short_au = (first_au.split()[-1] + " et al.") if first_au else "Unknown"
        t = (r.get("title") or "").replace("|", "/")[:68]
        venue = (r.get("journal") or "").replace("|", "/")[:28]
        lims_raw = r.get("limitations_json") or "[]"
        try:
            lims = ", ".join(json.loads(lims_raw)[:3])
        except Exception:
            lims = ""
        doi = f"[link](https://doi.org/{r['doi']})" if r.get("doi") else "—"
        lines.append(
            f"| {idx} | {r.get('year') or ''} | **{short_au}** — {t} | {venue} | `{r.get('profile_id') or '-'}` | "
            f"{(r.get('method_primary') or '-')[:30]} | L{r.get('validation_tier') or 0} | "
            f"{(r.get('primary_outcome') or '-')[:32]} | {(r.get('open_science_tier') or '-')[:24]} | "
            f"`{lims or '—'}` | {doi} |"
        )
    return "\n".join(lines) + "\n"


def save_citation_export(records: list[dict[str, Any]], out_path: str | Path, fmt: str) -> Path:
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fmt_l = fmt.lower()
    if fmt_l == "bib":
        target.write_text(to_bibtex(records), encoding="utf-8")
    elif fmt_l == "ris":
        target.write_text(to_ris(records), encoding="utf-8")
    elif fmt_l == "matrix":
        target.write_text(to_evidence_matrix_markdown(records), encoding="utf-8")
    elif fmt_l == "csv":
        if records:
            with target.open("w", encoding="utf-8-sig", newline="") as f:
                cols = [
                    "paper_id", "year", "journal", "title", "authors", "doi",
                    "profile_id", "evidence_scope", "method_primary", "validation_tier",
                    "primary_outcome", "open_science_tier", "code_repo_detected",
                    "cited_by_count", "confidence",
                ]
                w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
                w.writeheader()
                w.writerows(records)
    else:
        raise ValueError(f"Unsupported citation export format: {fmt}")
    return target
