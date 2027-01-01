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
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .schema import ensure_schema, infer_data_root, make_paper_id, norm_doi, now_iso

USER_AGENT = "PaperLens/0.6.1 (https://github.com/YuanYuan613/paperlens; mailto:research@paperlens.local)"
DOI_IN_TEXT_RE = re.compile(r"(?<![A-Za-z0-9])(10\.\d{4,9}/[^\s<>\"'\]\)]+)")
DOI_LABEL_RE = re.compile(
    r"(?i)(?:https?://(?:dx\.)?doi\.org/|doi\s*[:：]\s*)(10\.\d{4,9}/[^\s<>\"'\]\)]+)"
)

_TITLE_NORM_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")

# Lines commonly appearing as publisher banners / download stamps / arXiv headers on page 1 of PDFs
_PDF_BOILERPLATE_RE = re.compile(
    r"(?i)^("
    r"doi\s*:|https?://|www\.|arxiv\s*:|biorxiv|medrxiv|ssrn|preprint|"
    r"contents lists available at|journal homepage|available online at|"
    r"sciencedirect|elsevier|springer|wiley|taylor\s*&\s*francis|sagepub|ieee|acm|"
    r"downloaded from|all rights reserved|copyright|©|\(c\)|creative commons|cc\s+by|"
    r"open access|research article|original article|review article|regular paper|full length article|"
    r"article info|article history|received\s+\d|accepted\s+\d|published\s+online|"
    r"issn\b|e-issn\b|volume\s+\d|vol\.\s*\d|issue\s+\d|pages?\s+\d|pp\.\s*\d|"
    r"check for updates|cite this|crossmark|correspond(?:ing|ence)\s+author|"
    r"see discussions,\s*stats|researchgate|"
    r"[\d\s\-–—./:|]+$"
    r")"
)
_PDF_BOILERPLATE_SUBSTR_RE = re.compile(
    r"(?i)(contents lists available at|journal homepage:|downloaded from https?://|"
    r"all rights reserved|terms and conditions|creativecommons\.org|"
    r"sciencedirect\.com|elsevier\.com|springer\.com|arxiv:\d{4}\.\d{4,5}|"
    r"see discussions,\s*stats,\s*and author profiles|this article is protected by copyright)"
)
_PDF_BAD_META_TITLE_RE = re.compile(
    r"(?i)^(untitled|document|microsoft word|latex|tex|paper|manuscript|draft|slide|"
    r"pii:.*|s\d{4}-\d{4}.*|arxiv:.*|doi:.*|10\.\d{4,9}/.*|https?://.*|.+?\.(?:pdf|docx?|tex|dvi|ps))$"
)
_PDF_BAD_META_AUTHOR_RE = re.compile(
    r"(?i)^(admin|administrator|user|owner|author|unknown|anonymous|elsevier|springer|"
    r"ieee|acm|wiley|latex|pdftex|microsoft|hp|dell|lenovo|asus|macbook|pc)$"
)


def _norm_title_key(title: str | None) -> str:
    """Normalize a paper title for fuzzy cross-source matching (e.g., Zotero RIS + local PDF)."""
    if not title:
        return ""
    return _TITLE_NORM_RE.sub("", title.lower()).strip()


def _is_generic_journal_group(val: str | None) -> bool:
    return (val or "").strip().lower() in {
        "",
        "imported",
        "local pdf import",
        "openalex import",
        "crossref import",
    }


def _reconstruct_openalex_abstract(inv_index: dict[str, list[int]] | None) -> str:
    if not inv_index or not isinstance(inv_index, dict):
        return ""
    pairs: list[tuple[int, str]] = []
    for word, positions in inv_index.items():
        for pos in positions:
            pairs.append((pos, word))
    pairs.sort(key=lambda x: x[0])
    return " ".join(w for _, w in pairs)


def _extract_pdf_doi(text: str) -> str | None:
    """Extract and normalize a clean DOI from raw PDF header text.

    Prefers explicit `doi:` / `https://doi.org/` prefixes and handles line-wrapped
    or concatenated PDF text (e.g., `doi:10.1016/j.ssci.2024.106500` or `DOI:10.1016/...`).
    """
    if not text:
        return None
    # Repair occasional line-break right after the DOI slash or hyphenated wrap
    compact = re.sub(r"(10\.\d{4,9}/)\s*\n\s*([A-Za-z0-9])", r"\1\2", text)
    m = DOI_LABEL_RE.search(compact)
    if not m:
        m = DOI_IN_TEXT_RE.search(compact)
    if not m:
        return None
    return norm_doi(m.group(1)) or None


_SURNAME_PARTICLES = {"van", "von", "de", "del", "della", "da", "di", "du", "la", "le", "st", "mc", "mac", "al", "el", "bin", "ben"}
_AUTHOR_NOISE_RE = re.compile(
    r"(?i)\b(?:university|institute|department|school|college|hospital|laboratory|center|centre|faculty|correspond|abstract|introduction|keywords?)\b"
)


def _strip_accents_ascii(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _looks_like_inverted_author_list(text: str) -> bool:
    """Detect 'Last, First' single-author or 'Last, F., Last2, F2.' inverted lists vs 'First Last, First2 Last2'."""
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if len(parts) < 2:
        return False
    # Single "Surname, Given" (2 comma parts): if part 0 has 1-2 short tokens and part 1 is initials or given name
    if len(parts) == 2:
        p0_toks = parts[0].split()
        p1_toks = parts[1].split()
        if len(p0_toks) <= 2 and len(p1_toks) >= 1:
            # Distinguish "Jane Doe, John Smith" (both sides >=2 multi-letter words) from "Doe, Jane" (left side 1 word)
            if len(p0_toks) == 1:
                return True
            if len(p0_toks) == 2 and p0_toks[0].lower().rstrip(".") in _SURNAME_PARTICLES:
                return True
            # "Doe, J. R." -> right side contains initials
            if all(len(t.rstrip(".")) <= 2 for t in p1_toks):
                return True
        return False
    # 3+ comma parts: check whether every odd-indexed segment looks like initials ("J.", "A. B.")
    odd_parts = parts[1::2]
    if odd_parts and all(
        re.match(r"^[A-Z]\.?(?:\s*[-.]?\s*[A-Z]\.?)*$", op.strip())
        for op in odd_parts
    ):
        return True
    return False


def _extract_author_surnames(authors: str | None) -> set[str]:
    """Extract normalized author surnames / CJK full names for title-merge conflict detection.

    Supports:
      - Semicolon/newline/`and` separated lists (`Doe, Jane; Smith, John`)
      - Comma-separated PDF author lines (`Jane Doe, John Smith, and Alice Zhang`)
      - Comma-separated inverted initials (`Doe, J., Smith, A.`)
      - Diacritics / Unicode accents (`Müller` -> `muller`, `García` -> `garcia`)
      - Chinese/Japanese/Korean full names (`张三`, `李四`)
    """
    if not authors or not authors.strip():
        return set()
    # Strip affiliations/superscripts/emails
    cleaned = re.sub(r"\S+@\S+", " ", authors)
    cleaned = re.sub(r"[*†‡§\d]+", " ", cleaned)
    surnames: set[str] = set()

    # Split major segments by ; / newline / " and " / " & "
    major_parts = [p.strip() for p in re.split(r"[;\n]+|\s+(?:and|&)\s+", cleaned, flags=re.I) if p.strip()]
    for part in major_parts:
        # CJK author names separated by commas / Chinese commas / spaces
        if re.search(r"[\u4e00-\u9fff]", part):
            for c_seg in re.split(r"[,，、\s]+", part):
                cjk = "".join(re.findall(r"[\u4e00-\u9fff]", c_seg))
                if 2 <= len(cjk) <= 4:
                    surnames.add(cjk)
            # Also allow Latin names if mixed
        if "," in part:
            if _looks_like_inverted_author_list(part):
                sub_parts = [sp.strip() for sp in part.split(",") if sp.strip()]
                # Even-indexed segments are surnames (0, 2, 4...)
                for sn_raw in sub_parts[0::2]:
                    sn = re.sub(r"[^a-z]+", "", _strip_accents_ascii(sn_raw).lower())
                    if len(sn) >= 2:
                        surnames.add(sn)
            else:
                # Comma-separated "First Last, First2 Last2" (very common in PDFs!)
                for person in part.split(","):
                    p_ascii = _strip_accents_ascii(person).strip()
                    toks = [re.sub(r"[^a-z]+", "", t.lower()) for t in p_ascii.split() if re.sub(r"[^a-z]+", "", t.lower())]
                    # Skip institutional fragments or single-letter initials
                    toks = [t for t in toks if len(t) >= 2]
                    if toks:
                        surnames.add(toks[-1])
        else:
            p_ascii = _strip_accents_ascii(part).strip()
            toks = [re.sub(r"[^a-z]+", "", t.lower()) for t in p_ascii.split() if re.sub(r"[^a-z]+", "", t.lower())]
            toks = [t for t in toks if len(t) >= 2]
            if toks:
                surnames.add(toks[-1])
    return surnames


def _authors_reliable_for_conflict(authors: str | None, surnames: set[str]) -> bool:
    """Return False if raw author string looks noisy/garbled so it won't falsely block a valid title merge."""
    if not authors or not surnames:
        return False
    if _AUTHOR_NOISE_RE.search(authors):
        return False
    if len(authors) > 600:
        return False
    return True


def _title_merge_has_conflict(
    cand: sqlite3.Row,
    *,
    doi: str | None,
    new_year: int | None,
    new_authors: str,
) -> bool:
    """Return True if a normalized-title match actually represents a DIFFERENT paper."""
    # 1. Hard veto: both records have DOIs and they differ
    cand_doi = norm_doi(cand["doi"]) or None
    if cand_doi and doi and cand_doi.lower() != doi.lower():
        return True
    # 2. Year conflict: both have publication years differing by > 2 years (e.g., 2018 vs 2024)
    cand_year = cand["year"]
    if cand_year and new_year and abs(int(cand_year) - int(new_year)) > 2:
        return True
    # 3. Author conflict: both have reliable parsed author lists with zero overlapping surnames
    old_sn = _extract_author_surnames(cand["authors"])
    new_sn = _extract_author_surnames(new_authors)
    if (
        _authors_reliable_for_conflict(cand["authors"], old_sn)
        and _authors_reliable_for_conflict(new_authors, new_sn)
        and not (old_sn & new_sn)
    ):
        return True
    return False


def _upsert_paper(conn: sqlite3.Connection, rec: dict[str, Any]) -> str:
    """Insert a new paper or non-destructively merge richer fields/fulltext into an existing record.

    Returns one of: ``"inserted"``, ``"merged"``, or ``"skipped"``.
    Matching priority: exact ``doi`` -> exact ``paper_id`` -> unique normalized ``title`` (>=18 chars)
    guarded against conflicting DOIs, publication years (>2 yr gap), or disjoint author surnames.
    """
    title = (rec.get("title") or "").strip()
    if not title:
        return "skipped"
    doi = norm_doi(rec.get("doi")) or None
    oa_id = (rec.get("openalex_id") or "").strip() or None
    pid = rec.get("paper_id") or make_paper_id(doi, oa_id, title)

    ft_source = (rec.get("fulltext_source") or "none").strip() or "none"
    ft_path = rec.get("fulltext_path")
    ft_chars = int(rec.get("fulltext_chars") or 0)
    new_year = int(rec["year"]) if str(rec.get("year") or "").isdigit() else None
    new_authors = (rec.get("authors") or "")[:4000].strip()
    new_journal = (rec.get("journal") or "").strip() or None
    new_jg = (rec.get("journal_group") or rec.get("journal") or "Imported").strip()
    new_domain = (rec.get("domain_tag") or "").strip() or None
    new_subtopic = (rec.get("subtopic_tag") or "").strip() or None
    new_abstract = (rec.get("abstract") or "").strip() or None
    new_cites = int(rec.get("cited_by_count") or 0)

    cols_sql = """paper_id, doi, openalex_id, title, authors, year, journal, journal_group,
                  issn, domain_tag, subtopic_tag, cited_by_count, is_oa, oa_status, oa_url,
                  pdf_url, abstract, fulltext_source, fulltext_path, fulltext_chars"""

    # 1. Exact DOI match ALWAYS takes precedence over title-derived paper_id
    existing = None
    if doi:
        existing = conn.execute(
            f"SELECT {cols_sql} FROM papers WHERE lower(doi) = lower(?) LIMIT 1",
            (doi,),
        ).fetchone()

    # 2. Exact paper_id lookup (if no DOI hit)
    if not existing:
        existing = conn.execute(
            f"SELECT {cols_sql} FROM papers WHERE paper_id = ? LIMIT 1",
            (pid,),
        ).fetchone()

    # If matched solely by title-derived paper_id (e.g., two different papers sharing an exact title
    # without DOIs, or one with a different DOI), apply the conflict guard and disambiguate pid!
    if existing:
        ex_doi = norm_doi(existing["doi"]) or None
        same_doi = bool(ex_doi and doi and ex_doi.lower() == doi.lower())
        if not same_doi and _title_merge_has_conflict(
            existing, doi=doi, new_year=new_year, new_authors=new_authors
        ):
            existing = None
            salt = f"{doi or ''}::{new_year or ''}::{new_authors[:80]}::{title}"
            salted_pid = f"title:{hashlib.sha1(salt.encode('utf-8')).hexdigest()[:12]}"
            # Re-check salted paper_id so re-importing the SAME second paper merges/skips idempotently!
            existing_salted = conn.execute(
                f"SELECT {cols_sql} FROM papers WHERE paper_id = ? LIMIT 1",
                (salted_pid,),
            ).fetchone()
            if existing_salted and not _title_merge_has_conflict(
                existing_salted, doi=doi, new_year=new_year, new_authors=new_authors
            ):
                existing = existing_salted
            else:
                pid = salted_pid

    # 3. Normalized title lookup (only when no DOI/pid hit); refuse ambiguous multi-candidate matches
    if not existing:
        norm_t = _norm_title_key(title)
        if len(norm_t) >= 18:
            cand_rows = conn.execute(f"SELECT {cols_sql} FROM papers").fetchall()
            compatible: list[sqlite3.Row] = []
            for cand in cand_rows:
                if _norm_title_key(cand["title"]) != norm_t:
                    continue
                if _title_merge_has_conflict(
                    cand, doi=doi, new_year=new_year, new_authors=new_authors
                ):
                    continue
                compatible.append(cand)
            if len(compatible) == 1:
                existing = compatible[0]
            elif len(compatible) > 1:
                # Ambiguous: only merge if exactly one candidate shares an author surname or exact year
                new_sn = _extract_author_surnames(new_authors)
                narrowed = [
                    c for c in compatible
                    if (new_sn and (new_sn & _extract_author_surnames(c["authors"])))
                    or (new_year and c["year"] and int(c["year"]) == int(new_year))
                ]
                if len(narrowed) == 1:
                    existing = narrowed[0]
                elif conn.execute("SELECT 1 FROM papers WHERE paper_id = ?", (pid,)).fetchone():
                    salt = f"{doi or ''}::{new_year or ''}::{new_authors[:80]}::{title}"
                    pid = f"title:{hashlib.sha1(salt.encode('utf-8')).hexdigest()[:12]}"

    if existing:
        updates: dict[str, Any] = {}
        # Backfill DOI only if existing has none and no other row already owns this DOI
        if not existing["doi"] and doi:
            conflict = conn.execute(
                "SELECT 1 FROM papers WHERE lower(doi) = lower(?) AND paper_id != ?",
                (doi, existing["paper_id"]),
            ).fetchone()
            if not conflict:
                updates["doi"] = doi
        if not existing["openalex_id"] and oa_id:
            updates["openalex_id"] = oa_id
        if (not existing["authors"] or len(existing["authors"]) < 3) and new_authors:
            updates["authors"] = new_authors
        if not existing["year"] and new_year:
            updates["year"] = new_year
        if not existing["journal"] and new_journal:
            updates["journal"] = new_journal
        if _is_generic_journal_group(existing["journal_group"]) and not _is_generic_journal_group(new_jg):
            updates["journal_group"] = new_jg
        if not existing["issn"] and rec.get("issn"):
            updates["issn"] = rec.get("issn")
        if not existing["domain_tag"] and new_domain:
            updates["domain_tag"] = new_domain
        if not existing["subtopic_tag"] and new_subtopic:
            updates["subtopic_tag"] = new_subtopic
        if new_cites > int(existing["cited_by_count"] or 0):
            updates["cited_by_count"] = new_cites
        if not existing["is_oa"] and rec.get("is_oa"):
            updates["is_oa"] = 1
        if not existing["oa_status"] and rec.get("oa_status"):
            updates["oa_status"] = rec.get("oa_status")
        if not existing["oa_url"] and rec.get("oa_url"):
            updates["oa_url"] = rec.get("oa_url")
        if not existing["pdf_url"] and rec.get("pdf_url"):
            updates["pdf_url"] = rec.get("pdf_url")
        # Backfill abstract if missing or substantially richer (e.g., Crossref/RIS replacing short snippet)
        old_abs = (existing["abstract"] or "").strip()
        if new_abstract and (not old_abs or (len(old_abs) < 120 and len(new_abstract) > len(old_abs) + 80)):
            updates["abstract"] = new_abstract
        # Backfill or upgrade full-text attachment (core Zotero RIS + local PDF merge path!)
        old_ft_source = (existing["fulltext_source"] or "none").strip()
        old_ft_chars = int(existing["fulltext_chars"] or 0)
        if ft_source != "none" and ft_path and (old_ft_source == "none" or not existing["fulltext_path"] or ft_chars > old_ft_chars):
            updates["fulltext_source"] = ft_source
            updates["fulltext_path"] = ft_path
            updates["fulltext_chars"] = ft_chars

        if updates:
            set_clause = ", ".join(f"{col} = ?" for col in updates)
            conn.execute(
                f"UPDATE papers SET {set_clause} WHERE paper_id = ?",
                [*updates.values(), existing["paper_id"]],
            )
            return "merged"
        return "skipped"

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
            new_authors,
            new_year,
            new_journal,
            new_jg,
            rec.get("issn"),
            new_domain,
            new_subtopic,
            new_cites,
            1 if rec.get("is_oa") else 0,
            rec.get("oa_status"),
            rec.get("oa_url"),
            rec.get("pdf_url"),
            new_abstract,
            ft_source,
            ft_path,
            ft_chars,
            now_iso(),
        ),
    )
    return "inserted"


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
    merged_existing = 0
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
            status = _upsert_paper(conn, rec)
            if status == "inserted":
                inserted += 1
            elif status == "merged":
                merged_existing += 1
            fetched += 1
            if fetched >= max_records:
                break

        next_cursor = (payload.get("meta") or {}).get("next_cursor")
        if not next_cursor or next_cursor == cursor:
            break
        cursor = next_cursor

    conn.commit()
    return {
        "source": "openalex",
        "query": query,
        "fetched": fetched,
        "inserted": inserted,
        "merged_existing": merged_existing,
        "skipped_duplicates": fetched - inserted - merged_existing,
    }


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
    merged_existing = 0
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
            status = _upsert_paper(conn, rec)
            if status == "inserted":
                inserted += 1
            elif status == "merged":
                merged_existing += 1
            fetched += 1
            if fetched >= max_records:
                break

        offset += len(items)
        if len(items) < rows_per_page:
            break

    conn.commit()
    return {
        "source": "crossref",
        "query": query,
        "fetched": fetched,
        "inserted": inserted,
        "merged_existing": merged_existing,
        "skipped_duplicates": fetched - inserted - merged_existing,
    }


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
    merged_existing = 0
    for r in rows:
        rec = dict(r)
        if domain_tag and not rec.get("domain_tag"):
            rec["domain_tag"] = domain_tag
        if journal_group and not rec.get("journal_group"):
            rec["journal_group"] = journal_group
        status = _upsert_paper(conn, rec)
        if status == "inserted":
            inserted += 1
        elif status == "merged":
            merged_existing += 1

    conn.commit()
    return {
        "source": str(p.name),
        "total_rows": len(rows),
        "inserted": inserted,
        "merged_existing": merged_existing,
        "skipped_duplicates": len(rows) - inserted - merged_existing,
    }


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


def _is_pdf_boilerplate_line(line: str) -> bool:
    s = re.sub(r"\s+", " ", (line or "")).strip()
    if len(s) < 8:
        return True
    if _PDF_BOILERPLATE_RE.match(s) or _PDF_BOILERPLATE_SUBSTR_RE.search(s):
        return True
    # Filter email/URL heavy lines and pure uppercase short headers like "ORIGINAL RESEARCH"
    if "@" in s and ("." in s.split("@", 1)[1]):
        return True
    if s.isupper() and len(s) <= 32:
        return True
    # Filter pure dates / month-year stamps like "12 January 2025"
    if re.match(r"^(?:\d{1,2}\s+)?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,4}$", s, re.I):
        return True
    return False


def _clean_pdf_metadata(
    first_page: str,
    second_page: str,
    fulltext: str,
    *,
    meta_title: str = "",
    meta_author: str = "",
    fallback_stem: str = "document",
) -> tuple[str, str, str, str | None]:
    """Infer clean (title, authors, abstract, doi) from raw PDF text + embedded metadata."""
    head_for_doi = (first_page + "\n" + second_page)[:8000]
    doi = _extract_pdf_doi(head_for_doi)

    clean_meta_title = re.sub(r"\s+", " ", meta_title or "").strip()
    if (
        len(clean_meta_title) < 10
        or _PDF_BAD_META_TITLE_RE.match(clean_meta_title)
        or _PDF_BOILERPLATE_SUBSTR_RE.search(clean_meta_title)
        or clean_meta_title.lower() == fallback_stem.lower()
    ):
        clean_meta_title = ""

    clean_meta_author = re.sub(r"\s+", " ", meta_author or "").strip()
    if (
        len(clean_meta_author) < 3
        or _PDF_BAD_META_AUTHOR_RE.match(clean_meta_author)
        or "http" in clean_meta_author.lower()
    ):
        clean_meta_author = ""

    raw_lines = [re.sub(r"\s+", " ", ln).strip() for ln in first_page.splitlines() if ln.strip()]
    # Only scan before Abstract/Introduction heading for title/author candidates
    header_lines: list[str] = []
    for ln in raw_lines[:40]:
        if re.match(r"^(?:a\s*b\s*s\s*t\s*r\s*a\s*c\s*t|abstract|summary|1\.?\s+introduction|keywords?)\b", ln, re.I):
            break
        header_lines.append(ln)

    candidates = [ln for ln in header_lines if not _is_pdf_boilerplate_line(ln)]
    title_idx = -1
    if clean_meta_title:
        title = clean_meta_title[:240]
    elif candidates:
        # Prefer the first substantive title-like line (avoid short affiliation/city lines)
        chosen_idx = 0
        for idx, ln in enumerate(candidates[:6]):
            if len(ln) >= 22 and not re.search(r"\b(university|institute|department|school of|hospital|laboratory)\b", ln, re.I):
                chosen_idx = idx
                break
        title_parts = [candidates[chosen_idx]]
        title_idx = chosen_idx
        # Join wrapped 2nd title line if first line doesn't end with punctuation and 2nd line isn't authors/affiliation
        if chosen_idx + 1 < len(candidates):
            nxt = candidates[chosen_idx + 1]
            if (
                len(title_parts[0]) < 110
                and not title_parts[0].endswith((".", "?", "!"))
                and 12 <= len(nxt) <= 120
                and "," not in nxt[:35]
                and not re.search(r"\b(university|department|institute|orcid|correspond)\b", nxt, re.I)
                and not re.match(r"^[A-Z][a-z]+\s+[A-Z][a-z]+(?:\s*[,*†‡1-9])", nxt)
            ):
                title_parts.append(nxt)
                title_idx = chosen_idx + 1
        title = " ".join(title_parts)[:240]
    else:
        title = fallback_stem.replace("_", " ").replace("-", " ").strip()

    # Best-effort author line fallback when embedded PDF author metadata is blank/noisy
    authors = clean_meta_author
    if not authors and title_idx >= 0 and title_idx + 1 < len(candidates):
        maybe_auth = candidates[title_idx + 1]
        if (
            6 <= len(maybe_auth) <= 180
            and not re.search(r"\b(university|department|institute|college|school|abstract|introduction)\b", maybe_auth, re.I)
            and ("," in maybe_auth or " and " in maybe_auth.lower() or re.match(r"^[A-Z][a-z]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-z]+", maybe_auth))
        ):
            authors = re.sub(r"[*†‡§\d]+", "", maybe_auth).strip(" ,;")

    # Extract abstract block or fall back to cleaned opening paragraphs
    abs_m = re.search(
        r"(?is)\babstract\b[\s:.-]*(.{80,2200}?)(?:\n\s*(?:keywords?|index terms|1\.?\s+introduction|introduction|highlights)\b|\n\n)",
        first_page + "\n" + second_page,
    )
    if abs_m:
        abstract = re.sub(r"\s+", " ", abs_m.group(1)).strip()[:2000]
    else:
        paragraphs = [
            re.sub(r"\s+", " ", p).strip()
            for p in re.split(r"\n\s*\n", first_page)
            if len(p.strip()) >= 60 and not _PDF_BOILERPLATE_SUBSTR_RE.search(p)
        ]
        abstract = " ".join(paragraphs[:2])[:1600] if paragraphs else re.sub(r"\s+", " ", fulltext[:1200]).strip()

    return title, authors, abstract, doi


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
    second_page = pages_txt[1] if len(pages_txt) > 1 else ""

    meta = reader.metadata or {}
    meta_title = str(getattr(meta, "title", None) or meta.get("/Title") or "").strip() if hasattr(meta, "get") else ""
    meta_author = str(getattr(meta, "author", None) or meta.get("/Author") or "").strip() if hasattr(meta, "get") else ""

    title, authors, abstract, doi = _clean_pdf_metadata(
        first_page,
        second_page,
        fulltext,
        meta_title=meta_title,
        meta_author=meta_author,
        fallback_stem=pdf_path.stem,
    )
    return fulltext, title, authors, abstract, doi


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
    merged_existing = 0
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
            status = _upsert_paper(conn, rec)
            if status == "inserted":
                inserted += 1
            elif status == "merged":
                merged_existing += 1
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
        "merged_existing": merged_existing,
        "skipped_duplicates": skipped_duplicates,
        "crossref_enriched": enriched,
        "errors": errors,
    }
