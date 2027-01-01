"""Zero-dependency bibliographic ingestor for PaperLens.

Allows any user to populate a PaperLens SQLite database directly from:
  - OpenAlex public REST API (query by keyword, journal ISSN, year range)
  - Local BibTeX (.bib) files (e.g. exported from Zotero, Google Scholar, IEEE, Elsevier)
  - Local CSV / JSON metadata tables

Uses Python stdlib `urllib.request` only — zero third-party packages required.
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .schema import ensure_schema, make_paper_id, norm_doi, now_iso

USER_AGENT = "PaperLens/0.3.1 (https://github.com/YuanYuan613/paperlens; mailto:research@paperlens.local)"


def _reconstruct_openalex_abstract(inv_index: dict[str, list[int]] | None) -> str:
    if not inv_index or not isinstance(inv_index, dict):
        return ""
    pairs: list[tuple[int, str]] = []
    for word, positions in inv_index.items():
        for pos in positions:
            pairs.append((pos, word))
    pairs.sort(key=lambda x: x[0])
    return " ".join(w for _, w in pairs)


def _upsert_paper(conn: sqlite3.Connection, rec: dict[str, Any]) -> bool:
    """Insert or ignore a normalized paper record. Returns True if newly inserted."""
    title = (rec.get("title") or "").strip()
    if not title:
        return False
    doi = norm_doi(rec.get("doi")) or None
    oa_id = (rec.get("openalex_id") or "").strip() or None
    pid = make_paper_id(doi, oa_id, title)

    existing = conn.execute(
        "SELECT 1 FROM papers WHERE paper_id = ? OR (? IS NOT NULL AND lower(doi) = lower(?))",
        (pid, doi, doi),
    ).fetchone()
    if existing:
        return False

    conn.execute(
        """INSERT INTO papers (
               paper_id, doi, openalex_id, pmcid, pmid, title, authors, year,
               journal, journal_group, issn, domain_tag, subtopic_tag,
               cited_by_count, is_oa, oa_status, oa_url, pdf_url, abstract,
               fulltext_source, fulltext_path, fulltext_chars, imported_at
           ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            pid,
            doi,
            oa_id,
            rec.get("pmcid"),
            rec.get("pmid"),
            title,
            (rec.get("authors") or "")[:4000],
            int(rec["year"]) if str(rec.get("year") or "").isdigit() else None,
            (rec.get("journal") or "").strip() or None,
            (rec.get("journal_group") or rec.get("journal") or "Imported").strip(),
            rec.get("issn"),
            (rec.get("domain_tag") or "").strip() or None,
            (rec.get("subtopic_tag") or "").strip() or None,
            int(rec.get("cited_by_count") or 0),
            1 if rec.get("is_oa") else 0,
            rec.get("oa_status"),
            rec.get("oa_url"),
            rec.get("pdf_url"),
            (rec.get("abstract") or "").strip() or None,
            "none",
            None,
            0,
            now_iso(),
        ),
    )
    return True


def ingest_openalex(
    conn: sqlite3.Connection,
    query: str,
    *,
    max_records: int = 50,
    year_min: int | None = None,
    year_max: int | None = None,
    issn: str | None = None,
    domain_tag: str = "",
    journal_group: str = "",
    oa_only: bool = False,
    timeout: int = 25,
) -> dict[str, Any]:
    """Fetch public bibliographic metadata + abstracts from OpenAlex API."""
    ensure_schema(conn, with_fts=True)
    filters = ["type:article|preprint|review"]
    if year_min and year_max:
        filters.append(f"publication_year:{year_min}-{year_max}")
    elif year_min:
        filters.append(f"from_publication_date:{year_min}-01-01")
    elif year_max:
        filters.append(f"to_publication_date:{year_max}-12-31")
    if issn:
        filters.append(f"primary_location.source.issn:{issn.strip()}")
    if oa_only:
        filters.append("open_access.is_oa:true")

    per_page = min(100, max(1, int(max_records)))
    fetched = 0
    inserted = 0
    cursor = "*"

    while fetched < max_records:
        params = {
            "search": query,
            "filter": ",".join(filters),
            "per-page": str(min(per_page, max_records - fetched)),
            "cursor": cursor,
            "sort": "cited_by_count:desc",
        }
        url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))

        results = payload.get("results") or []
        if not results:
            break

        for w in results:
            loc = w.get("primary_location") or {}
            src = loc.get("source") or {}
            oa = w.get("open_access") or {}
            auths = [
                (a.get("author") or {}).get("display_name", "")
                for a in (w.get("authorships") or [])[:20]
            ]
            rec = {
                "doi": w.get("doi"),
                "openalex_id": (w.get("id") or "").split("/")[-1],
                "title": w.get("display_name") or w.get("title") or "",
                "authors": "; ".join(a for a in auths if a),
                "year": w.get("publication_year"),
                "journal": src.get("display_name") or "",
                "journal_group": journal_group or src.get("display_name") or "OpenAlex Import",
                "issn": (src.get("issn") or [None])[0] if isinstance(src.get("issn"), list) else src.get("issn_l"),
                "domain_tag": domain_tag,
                "subtopic_tag": query[:80],
                "cited_by_count": w.get("cited_by_count") or 0,
                "is_oa": bool(oa.get("is_oa")),
                "oa_status": oa.get("oa_status"),
                "oa_url": oa.get("oa_url"),
                "abstract": _reconstruct_openalex_abstract(w.get("abstract_inverted_index")),
            }
            if _upsert_paper(conn, rec):
                inserted += 1
            fetched += 1
            if fetched >= max_records:
                break

        next_cursor = (payload.get("meta") or {}).get("next_cursor")
        if not next_cursor or next_cursor == cursor:
            break
        cursor = next_cursor

    conn.commit()
    return {"source": "openalex", "query": query, "fetched": fetched, "inserted": inserted, "skipped_duplicates": fetched - inserted}


BIB_ENTRY_RE = re.compile(r"@\w+\s*\{[^,]+,(.*?)\n\}", re.S)
BIB_FIELD_RE = re.compile(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", re.S)


def parse_bibtex_text(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for m in BIB_ENTRY_RE.finditer(text):
        body = m.group(1)
        fields: dict[str, str] = {}
        for fm in BIB_FIELD_RE.finditer(body):
            k = fm.group(1).lower()
            v = fm.group(2) if fm.group(2) is not None else (fm.group(3) if fm.group(3) is not None else fm.group(4))
            fields[k] = re.sub(r"\s+", " ", (v or "")).replace("{", "").replace("}", "").strip()
        if fields.get("title"):
            records.append(
                {
                    "title": fields.get("title", ""),
                    "authors": fields.get("author", "").replace(" and ", "; "),
                    "year": fields.get("year"),
                    "journal": fields.get("journal") or fields.get("booktitle") or "",
                    "doi": fields.get("doi"),
                    "abstract": fields.get("abstract", ""),
                    "oa_url": fields.get("url"),
                }
            )
    return records


def ingest_file(
    conn: sqlite3.Connection,
    file_path: str | Path,
    *,
    domain_tag: str = "",
    journal_group: str = "",
) -> dict[str, Any]:
    """Ingest records from a local BibTeX (.bib), CSV (.csv), or JSON (.json/.jsonl) file."""
    ensure_schema(conn, with_fts=True)
    p = Path(file_path).resolve()
    suf = p.suffix.lower()

    if suf == ".bib":
        rows = parse_bibtex_text(p.read_text(encoding="utf-8-sig", errors="replace"))
    elif suf == ".csv":
        with p.open("r", encoding="utf-8-sig", newline="") as f:
            rows = [dict(r) for r in csv.DictReader(f)]
    elif suf == ".jsonl":
        rows = [json.loads(ln) for ln in p.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
    elif suf == ".json":
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        rows = data if isinstance(data, list) else data.get("papers", data.get("items", []))
    else:
        raise ValueError(f"Unsupported file format: {suf} (use .bib, .csv, .json, or .jsonl)")

    inserted = 0
    for r in rows:
        rec = dict(r)
        if domain_tag and not rec.get("domain_tag"):
            rec["domain_tag"] = domain_tag
        if journal_group and not rec.get("journal_group"):
            rec["journal_group"] = journal_group
        if _upsert_paper(conn, rec):
            inserted += 1

    conn.commit()
    return {"source": str(p.name), "total_rows": len(rows), "inserted": inserted, "skipped_duplicates": len(rows) - inserted}
