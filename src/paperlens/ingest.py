"""Zero-dependency bibliographic ingestor for PaperLens (with optional PDF support).

Allows any user to populate a PaperLens SQLite database directly from:
  - OpenAlex public REST API (query by keyword, journal ISSN, year range)
  - Crossref public REST API (query by keyword, journal ISSN, year range, or DOI)
  - Local BibTeX (.bib) & RIS (.ris) files (e.g. Zotero, EndNote, Web of Science, Scopus, IEEE, Elsevier)
  - Local CSV / JSON / JSONL metadata tables
  - Local PDF folder (`--pdf-dir`) using optional `pypdf>=4.0` (`pip install "paperlens[pdf]"`)

Core bibliographic ingestion uses Python stdlib `urllib.request` only — zero third-party packages required.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .schema import ensure_schema, infer_data_root, make_paper_id, norm_doi, now_iso

USER_AGENT = "PaperLens/0.5.0 (https://github.com/YuanYuan613/paperlens; mailto:research@paperlens.local)"
DOI_IN_TEXT_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")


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
    pid = rec.get("paper_id") or make_paper_id(doi, oa_id, title)

    existing = conn.execute(
        "SELECT 1 FROM papers WHERE paper_id = ? OR (? IS NOT NULL AND lower(doi) = lower(?))",
        (pid, doi, doi),
    ).fetchone()
    if existing:
        return False

    ft_source = (rec.get("fulltext_source") or "none").strip() or "none"
    ft_path = rec.get("fulltext_path")
    ft_chars = int(rec.get("fulltext_chars") or 0)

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
            ft_source,
            ft_path,
            ft_chars,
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


JATS_TAG_RE = re.compile(r"<[^>]+>")


def _clean_crossref_abstract(raw: str | None) -> str:
    if not raw:
        return ""
    text = JATS_TAG_RE.sub(" ", raw)
    return re.sub(r"\s+", " ", text).strip()


def ingest_crossref(
    conn: sqlite3.Connection,
    query: str,
    *,
    max_records: int = 50,
    year_min: int | None = None,
    year_max: int | None = None,
    issn: str | None = None,
    domain_tag: str = "",
    journal_group: str = "",
    timeout: int = 25,
) -> dict[str, Any]:
    """Fetch public bibliographic metadata from the Crossref Works REST API (zero dependencies)."""
    ensure_schema(conn, with_fts=True)
    filters: list[str] = ["type:journal-article"]
    if year_min:
        filters.append(f"from-pub-date:{year_min}-01-01")
    if year_max:
        filters.append(f"until-pub-date:{year_max}-12-31")
    if issn:
        filters.append(f"issn:{issn.strip()}")

    rows_per_page = min(100, max(1, int(max_records)))
    fetched = 0
    inserted = 0
    offset = 0

    while fetched < max_records:
        params: dict[str, str] = {
            "query.bibliographic": query,
            "filter": ",".join(filters),
            "rows": str(min(rows_per_page, max_records - fetched)),
            "offset": str(offset),
            "sort": "is-referenced-by-count",
            "order": "desc",
        }
        url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))

        items = (payload.get("message") or {}).get("items") or []
        if not items:
            break

        for item in items:
            titles = item.get("title") or []
            title = titles[0] if isinstance(titles, list) and titles else str(titles or "")
            containers = item.get("container-title") or []
            journal = containers[0] if isinstance(containers, list) and containers else str(containers or "")
            auths: list[str] = []
            for a in (item.get("author") or [])[:20]:
                given = (a.get("given") or "").strip()
                family = (a.get("family") or "").strip()
                full = f"{given} {family}".strip() or (a.get("name") or "").strip()
                if full:
                    auths.append(full)
            year = None
            for date_key in ("published-print", "published-online", "issued", "created"):
                parts = ((item.get(date_key) or {}).get("date-parts") or [[]])[0]
                if parts and str(parts[0]).isdigit():
                    year = int(parts[0])
                    break
            issns = item.get("ISSN") or []
            rec = {
                "doi": item.get("DOI"),
                "title": title,
                "authors": "; ".join(auths),
                "year": year,
                "journal": journal,
                "journal_group": journal_group or journal or "Crossref Import",
                "issn": issns[0] if isinstance(issns, list) and issns else None,
                "domain_tag": domain_tag,
                "subtopic_tag": query[:80],
                "cited_by_count": int(item.get("is-referenced-by-count") or 0),
                "is_oa": False,
                "oa_url": item.get("URL"),
                "abstract": _clean_crossref_abstract(item.get("abstract")),
            }
            if _upsert_paper(conn, rec):
                inserted += 1
            fetched += 1
            if fetched >= max_records:
                break

        offset += len(items)
        if len(items) < rows_per_page:
            break

    conn.commit()
    return {"source": "crossref", "query": query, "fetched": fetched, "inserted": inserted, "skipped_duplicates": fetched - inserted}


RIS_LINE_RE = re.compile(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$")


def parse_ris_text(text: str) -> list[dict[str, Any]]:
    """Parse standard RIS (.ris) bibliographic exports (Zotero, EndNote, Scopus, WoS)."""
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    authors: list[str] = []
    keywords: list[str] = []
    last_tag = ""

    def _flush() -> None:
        nonlocal cur, authors, keywords
        if cur.get("title"):
            cur["authors"] = "; ".join(authors)
            if keywords and not cur.get("subtopic_tag"):
                cur["subtopic_tag"] = ", ".join(keywords[:6])
            records.append(cur)
        cur = {}
        authors = []
        keywords = []

    for raw_line in text.splitlines():
        line = raw_line.rstrip("\r\n")
        m = RIS_LINE_RE.match(line)
        if not m:
            if last_tag in ("AB", "N2") and line.strip() and cur.get("abstract"):
                cur["abstract"] = f"{cur['abstract']} {line.strip()}"
            elif last_tag in ("TI", "T1") and line.strip() and cur.get("title"):
                cur["title"] = f"{cur['title']} {line.strip()}"
            continue

        tag, val = m.group(1), m.group(2).strip()
        last_tag = tag
        if tag == "TY":
            if cur:
                _flush()
        elif tag == "ER":
            _flush()
            last_tag = ""
        elif tag in ("TI", "T1") and val:
            cur["title"] = val
        elif tag in ("AU", "A1") and val:
            authors.append(val)
        elif tag in ("PY", "Y1", "DA") and val and not cur.get("year"):
            ym = re.search(r"\b(19\d{2}|20\d{2})\b", val)
            if ym:
                cur["year"] = int(ym.group(1))
        elif tag in ("JO", "JF", "T2", "JA") and val and not cur.get("journal"):
            cur["journal"] = val
        elif tag == "DO" and val:
            cur["doi"] = val
        elif tag == "SN" and val and not cur.get("issn"):
            cur["issn"] = val
        elif tag in ("AB", "N2") and val:
            cur["abstract"] = f"{cur['abstract']} {val}".strip() if cur.get("abstract") else val
        elif tag in ("UR", "L1") and val and not cur.get("oa_url"):
            cur["oa_url"] = val
        elif tag == "KW" and val:
            keywords.append(val)

    if cur:
        _flush()
    return records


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
    elif suf == ".ris":
        rows = parse_ris_text(p.read_text(encoding="utf-8-sig", errors="replace"))
    elif suf == ".csv":
        with p.open("r", encoding="utf-8-sig", newline="") as f:
            rows = [dict(r) for r in csv.DictReader(f)]
    elif suf == ".jsonl":
        rows = [json.loads(ln) for ln in p.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
    elif suf == ".json":
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        rows = data if isinstance(data, list) else data.get("papers", data.get("items", []))
    else:
        raise ValueError(f"Unsupported file format: {suf} (use .bib, .ris, .csv, .json, or .jsonl)")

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


def _fetch_crossref_by_doi(doi: str, *, timeout: int = 15) -> dict[str, Any] | None:
    """Look up a single DOI on the public Crossref API to enrich local PDF metadata."""
    clean = norm_doi(doi)
    if not clean:
        return None
    url = f"https://api.crossref.org/works/{urllib.parse.quote(clean, safe='')}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return None
    item = payload.get("message") or {}
    if not isinstance(item, dict) or not item:
        return None
    titles = item.get("title") or []
    title = titles[0] if isinstance(titles, list) and titles else str(titles or "")
    containers = item.get("container-title") or []
    journal = containers[0] if isinstance(containers, list) and containers else str(containers or "")
    auths: list[str] = []
    for a in (item.get("author") or [])[:20]:
        given = (a.get("given") or "").strip()
        family = (a.get("family") or "").strip()
        full = f"{given} {family}".strip() or (a.get("name") or "").strip()
        if full:
            auths.append(full)
    year = None
    for date_key in ("published-print", "published-online", "issued", "created"):
        parts = ((item.get(date_key) or {}).get("date-parts") or [[]])[0]
        if parts and str(parts[0]).isdigit():
            year = int(parts[0])
            break
    issns = item.get("ISSN") or []
    return {
        "title": title.strip(),
        "authors": "; ".join(auths),
        "year": year,
        "journal": journal.strip(),
        "issn": issns[0] if isinstance(issns, list) and issns else None,
        "cited_by_count": int(item.get("is-referenced-by-count") or 0),
        "oa_url": item.get("URL"),
        "abstract": _clean_crossref_abstract(item.get("abstract")),
    }


def _extract_pdf_metadata_and_text(pdf_path: Path) -> tuple[str, str, str, str, str | None]:
    """Extract (fulltext, title, authors, abstract, doi) from a local PDF via optional `pypdf`."""
    try:
        from pypdf import PdfReader  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Local PDF ingestion requires the optional 'pypdf' package. "
            "Install it with: pip install \"paperlens[pdf]\" (or pip install pypdf>=4.0)"
        ) from exc

    reader = PdfReader(str(pdf_path))
    pages_txt: list[str] = []
    for page in reader.pages:
        try:
            txt = page.extract_text() or ""
        except Exception:
            txt = ""
        if txt.strip():
            pages_txt.append(txt)
    fulltext = "\n\n".join(pages_txt).strip()
    first_page = pages_txt[0] if pages_txt else ""

    meta = reader.metadata or {}
    meta_title = str(getattr(meta, "title", None) or meta.get("/Title") or "").strip() if hasattr(meta, "get") else ""
    meta_author = str(getattr(meta, "author", None) or meta.get("/Author") or "").strip() if hasattr(meta, "get") else ""

    # 1. Extract DOI from first two pages (or fulltext head)
    head_for_doi = "\n".join(pages_txt[:2])[:8000]
    doi_m = DOI_IN_TEXT_RE.search(head_for_doi)
    doi = norm_doi(doi_m.group(1).rstrip(".,;:)")) if doi_m else None

    # 2. Infer title from PDF metadata or first meaningful line(s) of page 1
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in first_page.splitlines() if ln.strip()]
    non_trivial = [ln for ln in lines if len(ln) >= 12 and not re.match(r"^(doi:|http|www\.|volume|issn|journal|article|\d+)$", ln, re.I)]
    if meta_title and len(meta_title) >= 8 and meta_title.lower() not in {"untitled", "document", pdf_path.stem.lower()}:
        title = re.sub(r"\s+", " ", meta_title).strip()
    elif non_trivial:
        title = non_trivial[0][:240]
    else:
        title = pdf_path.stem.replace("_", " ").replace("-", " ").strip()

    # 3. Extract abstract block or fall back to opening paragraphs
    abs_m = re.search(
        r"(?is)\babstract\b[\s:.-]*(.{80,2200}?)(?:\n\s*(?:keywords?|index terms|1\.?\s+introduction|introduction)\b|\n\n)",
        first_page + "\n" + (pages_txt[1] if len(pages_txt) > 1 else ""),
    )
    if abs_m:
        abstract = re.sub(r"\s+", " ", abs_m.group(1)).strip()[:2000]
    else:
        paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", first_page) if len(p.strip()) >= 60]
        abstract = " ".join(paragraphs[:2])[:1600] if paragraphs else re.sub(r"\s+", " ", fulltext[:1200]).strip()

    return fulltext, title, meta_author, abstract, doi


def ingest_pdf_dir(
    conn: sqlite3.Connection,
    db_path: str | Path,
    pdf_dir: str | Path,
    *,
    recursive: bool = False,
    crossref_enrich: bool = False,
    domain_tag: str = "",
    journal_group: str = "",
    fts_tokenizer: str | None = None,
) -> dict[str, Any]:
    """Batch-ingest a folder of local PDFs, caching extracted text for section-aware analysis."""
    ensure_schema(conn, with_fts=True, fts_tokenizer=fts_tokenizer)
    src_dir = Path(pdf_dir).resolve()
    if not src_dir.is_dir():
        raise FileNotFoundError(f"PDF directory not found: {src_dir}")

    # Fail fast with helpful message if pypdf isn't installed
    try:
        import pypdf  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "Local PDF ingestion requires the optional 'pypdf' package. "
            "Install it with: pip install \"paperlens[pdf]\" (or pip install pypdf>=4.0)"
        ) from exc

    pdf_files = sorted(src_dir.rglob("*.pdf") if recursive else src_dir.glob("*.pdf"))
    data_root = infer_data_root(Path(db_path))
    cache_dir = data_root / "raw_fulltext" / "pdf_ingest"
    cache_dir.mkdir(parents=True, exist_ok=True)

    inserted = 0
    skipped_duplicates = 0
    enriched = 0
    errors: list[dict[str, str]] = []

    for pdf_p in pdf_files:
        try:
            fulltext, title, authors, abstract, doi = _extract_pdf_metadata_and_text(pdf_p)
            if doi:
                pid = f"doi:{doi}"
            else:
                digest_src = f"{pdf_p.stem.lower()}::{fulltext[:4000]}".encode("utf-8", errors="ignore")
                pid = f"pdf:{hashlib.sha1(digest_src).hexdigest()[:12]}"

            cr_meta: dict[str, Any] = {}
            if crossref_enrich and doi:
                fetched = _fetch_crossref_by_doi(doi)
                if fetched:
                    cr_meta = fetched
                    enriched += 1

            final_title = cr_meta.get("title") or title
            final_authors = cr_meta.get("authors") or authors
            final_abstract = cr_meta.get("abstract") or abstract
            final_journal = cr_meta.get("journal") or ""
            final_year = cr_meta.get("year")
            if not final_year:
                ym = re.search(r"\b(19\d{2}|20\d{2})\b", pdf_p.stem)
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

            rec = {
                "paper_id": pid,
                "doi": doi,
                "title": final_title,
                "authors": final_authors,
                "year": final_year,
                "journal": final_journal,
                "journal_group": journal_group or final_journal or "Local PDF Import",
                "issn": cr_meta.get("issn"),
                "domain_tag": domain_tag,
                "cited_by_count": cr_meta.get("cited_by_count", 0),
                "oa_url": cr_meta.get("oa_url"),
                "pdf_url": str(pdf_p),
                "abstract": final_abstract,
                "fulltext_source": ft_source,
                "fulltext_path": rel_path,
                "fulltext_chars": ft_chars,
            }
            if _upsert_paper(conn, rec):
                inserted += 1
            else:
                skipped_duplicates += 1
        except Exception as exc:
            errors.append({"file": pdf_p.name, "error": str(exc)})

    conn.commit()
    return {
        "source": "pdf_dir",
        "pdf_dir": str(src_dir),
        "total_pdfs": len(pdf_files),
        "inserted": inserted,
        "skipped_duplicates": skipped_duplicates,
        "crossref_enriched": enriched,
        "errors": errors,
    }
