"""Hybrid retrieval engine: SQLite FTS5 BM25 + TF-IDF Cosine + Faceted Filtering.

Replaces naive SQL `LIKE '%kw%'` substring scans with:
  1. SQLite FTS5 with Porter stemming and column-weighted BM25 ranking
  2. Pure-Python TF-IDF cosine similarity for manuscript-to-corpus matching
     (zero numpy/sklearn required, works everywhere)
  3. Structured faceted filtering (profile, journal, year range, validation tier,
     fulltext-only, open-code-only)
"""
from __future__ import annotations

import math
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from typing import Any

from .schema import fts_has_fulltext_column, get_fts_tokenizer, has_table

STOPWORDS = {
    "the", "and", "for", "that", "with", "this", "from", "are", "was", "were", "have", "has",
    "into", "their", "which", "more", "than", "under", "using", "based", "study", "model",
    "models", "paper", "results", "data", "analysis", "system", "systems", "approach", "method",
    "methods", "used", "between", "these", "such", "also", "been", "only", "most", "both",
    "can", "may", "will", "not", "but", "our", "its", "they", "them", "when", "where", "while",
    "however", "through", "across", "within", "during", "show", "shown", "shows", "propose",
    "proposed", "present", "presented", "evaluate", "evaluated", "performance", "effect", "effects",
    "different", "two", "one", "three", "high", "low", "new", "large", "small", "time",
}

TOKEN_RE = re.compile(r"[a-z][a-z0-9_-]{2,}|[\u4e00-\u9fff]{2,}")


@dataclass(slots=True)
class SearchResult:
    paper_id: str
    score: float
    year: int | None
    journal: str
    journal_group: str
    domain_tag: str
    title: str
    doi: str | None
    cited_by_count: int
    has_fulltext: bool
    profile_id: str | None
    method_primary: str | None
    validation_tier: int | None
    open_science_tier: str | None
    snippet: str | None


def tokenize(text: str) -> list[str]:
    if not text:
        return []
    tokens = TOKEN_RE.findall(text.lower())
    return [t for t in tokens if t not in STOPWORDS and not t.isdigit()]


def sanitize_fts_query(raw_query: str) -> str:
    """Convert a natural-language user query into a safe FTS5 MATCH expression."""
    q = (raw_query or "").strip()
    if not q:
        return ""
    # Preserve explicit quoted phrases and boolean operators if user wrote valid FTS syntax
    if any(op in q for op in ('"', " AND ", " OR ", " NOT ", "*")):
        return q
    terms = re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]+", q)
    if not terms:
        return ""
    return " AND ".join(f'"{t}"' for t in terms[:12])


def search_papers(
    conn: sqlite3.Connection,
    query: str = "",
    *,
    profile: str | None = None,
    journal: str | None = None,
    domain: str | None = None,
    method: str | None = None,
    year_min: int | None = None,
    year_max: int | None = None,
    tier_min: int | None = None,
    tier_max: int | None = None,
    fulltext_only: bool = False,
    code_only: bool = False,
    limit: int = 20,
) -> list[SearchResult]:
    """Search papers using FTS5 BM25 when available, falling back to SQL filtering."""
    use_v2 = has_table(conn, "paper_analyses")
    use_fts = bool(query.strip()) and has_table(conn, "papers_fts")
    if use_fts:
        # Guard against an empty FTS table on a non-empty corpus (e.g., upgraded legacy DB
        # before rebuild-fts was run): transparently fall back to SQL LIKE instead of returning 0 hits.
        try:
            fts_n = int(conn.execute("SELECT COUNT(*) FROM papers_fts").fetchone()[0])
            if fts_n == 0:
                use_fts = False
        except sqlite3.OperationalError:
            use_fts = False

    params: list[Any] = []
    where: list[str] = []

    if use_v2:
        analysis_join = """
            LEFT JOIN (
                SELECT paper_id, profile_id, method_primary, validation_tier,
                       open_science_tier, code_repo_detected
                FROM paper_analyses
                GROUP BY paper_id
            ) pa ON p.paper_id = pa.paper_id
        """
        prof_col = "pa.profile_id"
        meth_col = "pa.method_primary"
        tier_col = "pa.validation_tier"
        os_col = "pa.open_science_tier"
        code_col = "pa.code_repo_detected"
    else:
        analysis_join = "LEFT JOIN distillations d ON p.paper_id = d.paper_id"
        prof_col = "NULL"
        meth_col = "d.method_family"
        tier_col = "d.vv_level"
        os_col = "d.open_science_status"
        code_col = "d.code_repo_mentioned"

    if profile and use_v2:
        where.append("pa.profile_id = ?")
        params.append(profile)
    if journal:
        where.append("(lower(p.journal) LIKE lower(?) OR lower(p.journal_group) LIKE lower(?))")
        params.extend([f"%{journal}%", f"%{journal}%"])
    if domain:
        where.append("(lower(p.domain_tag) LIKE lower(?) OR lower(p.subtopic_tag) LIKE lower(?))")
        params.extend([f"%{domain}%", f"%{domain}%"])
    if method:
        where.append(f"lower(COALESCE({meth_col}, '')) LIKE lower(?)")
        params.append(f"%{method}%")
    if year_min is not None:
        where.append("p.year >= ?")
        params.append(int(year_min))
    if year_max is not None:
        where.append("p.year <= ?")
        params.append(int(year_max))
    if tier_min is not None:
        where.append(f"{tier_col} >= ?")
        params.append(int(tier_min))
    if tier_max is not None:
        where.append(f"{tier_col} <= ?")
        params.append(int(tier_max))
    if fulltext_only:
        where.append("p.fulltext_source != 'none'")
    if code_only:
        where.append(f"{code_col} = 1")

    if use_fts:
        active_tok = get_fts_tokenizer(conn)
        is_trigram = "trigram" in active_tok
        q_clean = query.strip()
        if is_trigram:
            # SQLite FTS5 trigram indexes substrings of length >= 3; shorter terms (1-2 chars)
            # automatically fall back to LIKE substring matching so short CJK queries still match.
            raw_terms = [t for t in re.split(r"\s+", q_clean) if t]
            if not raw_terms or any(len(t) < 3 for t in raw_terms):
                use_fts = False
            else:
                fts_expr = " AND ".join(f'"{t.replace(chr(34), "")}"' for t in raw_terms[:12])
        else:
            fts_expr = sanitize_fts_query(query)

    if use_fts:
        has_ft_col = fts_has_fulltext_column(conn)
        bm25_weights = (
            "0.0, 6.0, 2.5, 1.5, 1.2, 1.2, 1.5, 2.0, 1.5, 1.0"
            if has_ft_col
            else "0.0, 6.0, 2.5, 1.5, 1.2, 1.2, 1.5, 2.0, 1.5"
        )
        sql = f"""
            SELECT p.paper_id, p.year, p.journal, p.journal_group, p.domain_tag,
                   p.title, p.doi, p.cited_by_count, p.fulltext_source,
                   {prof_col} AS profile_id,
                   {meth_col} AS method_primary,
                   {tier_col} AS validation_tier,
                   {os_col} AS open_science_tier,
                   -bm25(papers_fts, {bm25_weights}) AS score,
                   snippet(papers_fts, -1, '[', ']', '...', 18) AS snip
            FROM papers_fts
            JOIN papers p ON papers_fts.paper_id = p.paper_id
            {analysis_join}
            WHERE papers_fts MATCH ?
        """
        full_params: list[Any] = [fts_expr] + params
        if where:
            sql += " AND " + " AND ".join(where)
        sql += " ORDER BY score DESC, p.cited_by_count DESC LIMIT ?"
        full_params.append(int(limit))
        try:
            rows = conn.execute(sql, full_params).fetchall()
        except sqlite3.OperationalError:
            # Fallback if user query had invalid FTS punctuation
            use_fts = False

    if not use_fts:
        has_fts_tbl = has_table(conn, "papers_fts")
        has_ft_col = has_fts_tbl and fts_has_fulltext_column(conn)
        ft_join = "LEFT JOIN papers_fts pf ON pf.paper_id = p.paper_id" if has_ft_col else ""
        if query.strip():
            like = f"%{query.strip()}%"
            if has_ft_col:
                where.append(
                    "(lower(p.title) LIKE lower(?) OR lower(COALESCE(p.abstract,'')) LIKE lower(?) "
                    "OR lower(COALESCE(p.subtopic_tag,'')) LIKE lower(?) "
                    "OR lower(COALESCE(pf.fulltext_body,'')) LIKE lower(?))"
                )
                params.extend([like, like, like, like])
            else:
                where.append(
                    "(lower(p.title) LIKE lower(?) OR lower(COALESCE(p.abstract,'')) LIKE lower(?) "
                    "OR lower(COALESCE(p.subtopic_tag,'')) LIKE lower(?))"
                )
                params.extend([like, like, like])
        sql = f"""
            SELECT p.paper_id, p.year, p.journal, p.journal_group, p.domain_tag,
                   p.title, p.doi, p.cited_by_count, p.fulltext_source,
                   {prof_col} AS profile_id,
                   {meth_col} AS method_primary,
                   {tier_col} AS validation_tier,
                   {os_col} AS open_science_tier,
                   CAST(COALESCE(p.cited_by_count, 0) AS REAL) AS score,
                   substr(COALESCE(p.abstract, ''), 1, 180) AS snip
            FROM papers p
            {ft_join}
            {analysis_join}
        """
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY p.year DESC, p.cited_by_count DESC LIMIT ?"
        params.append(int(limit))
        rows = conn.execute(sql, params).fetchall()

    return [
        SearchResult(
            paper_id=r["paper_id"],
            score=round(float(r["score"] or 0.0), 4),
            year=r["year"],
            journal=r["journal"] or "",
            journal_group=r["journal_group"] or "",
            domain_tag=r["domain_tag"] or "",
            title=r["title"] or "",
            doi=r["doi"],
            cited_by_count=int(r["cited_by_count"] or 0),
            has_fulltext=(r["fulltext_source"] not in (None, "", "none")),
            profile_id=r["profile_id"],
            method_primary=r["method_primary"],
            validation_tier=r["validation_tier"],
            open_science_tier=r["open_science_tier"],
            snippet=(r["snip"] or "").replace("\n", " ").strip() or None,
        )
        for r in rows
    ]


class TfidfMatcher:
    """Lightweight pure-Python TF-IDF cosine matcher for manuscript/query similarity."""

    def __init__(self, docs: list[tuple[str, str]]) -> None:
        self.doc_ids: list[str] = []
        self.tf_vecs: list[dict[str, float]] = []
        df: Counter[str] = Counter()

        tokenized: list[tuple[str, Counter[str]]] = []
        for doc_id, text in docs:
            counts = Counter(tokenize(text))
            tokenized.append((doc_id, counts))
            for tok in counts:
                df[tok] += 1

        n_docs = max(len(tokenized), 1)
        self.idf: dict[str, float] = {
            tok: math.log((n_docs + 1.0) / (freq + 1.0)) + 1.0
            for tok, freq in df.items()
        }

        for doc_id, counts in tokenized:
            vec: dict[str, float] = {}
            norm_sq = 0.0
            for tok, c in counts.items():
                w = (1.0 + math.log(c)) * self.idf.get(tok, 1.0)
                vec[tok] = w
                norm_sq += w * w
            norm = math.sqrt(norm_sq) or 1.0
            self.doc_ids.append(doc_id)
            self.tf_vecs.append({k: v / norm for k, v in vec.items()})

    def query(self, text: str, *, top_k: int = 15) -> list[tuple[str, float]]:
        counts = Counter(tokenize(text))
        if not counts:
            return []
        q_vec: dict[str, float] = {}
        norm_sq = 0.0
        for tok, c in counts.items():
            if tok not in self.idf:
                continue
            w = (1.0 + math.log(c)) * self.idf[tok]
            q_vec[tok] = w
            norm_sq += w * w
        if norm_sq <= 0.0:
            return []
        norm = math.sqrt(norm_sq)
        q_unit = {k: v / norm for k, v in q_vec.items()}

        scored: list[tuple[str, float]] = []
        for doc_id, d_unit in zip(self.doc_ids, self.tf_vecs):
            if not d_unit:
                continue
            shared_terms = sorted(q_unit.keys() & d_unit.keys())
            if not shared_terms:
                continue
            sim = math.fsum(q_unit[k] * d_unit[k] for k in shared_terms)
            if sim > 0.0:
                scored.append((doc_id, round(sim, 4)))
        scored.sort(key=lambda x: (-x[1], x[0]))
        return scored[:top_k]
