"""SQLite schema management, non-destructive layering, and connection utilities."""
from __future__ import annotations

import hashlib
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

BASE_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS papers (
    paper_id TEXT PRIMARY KEY,
    doi TEXT UNIQUE,
    openalex_id TEXT,
    pmcid TEXT,
    pmid TEXT,
    title TEXT NOT NULL,
    authors TEXT,
    year INTEGER,
    journal TEXT,
    journal_group TEXT,
    issn TEXT,
    domain_tag TEXT,
    subtopic_tag TEXT,
    cited_by_count INTEGER DEFAULT 0,
    is_oa INTEGER DEFAULT 0,
    oa_status TEXT,
    oa_url TEXT,
    pdf_url TEXT,
    abstract TEXT,
    fulltext_source TEXT DEFAULT 'none',
    fulltext_path TEXT,
    fulltext_chars INTEGER DEFAULT 0,
    imported_at TEXT
);

CREATE TABLE IF NOT EXISTS distillations (
    paper_id TEXT PRIMARY KEY REFERENCES papers(paper_id) ON DELETE CASCADE,
    method_family TEXT,
    spatial_setting TEXT,
    vv_level INTEGER,
    vv_evidence TEXT,
    safety_endpoint TEXT,
    theoretical_anchor TEXT,
    causal_design TEXT,
    sensitivity_analysis TEXT,
    open_science_status TEXT,
    code_repo_mentioned INTEGER DEFAULT 0,
    ethics_irb_mentioned INTEGER DEFAULT 0,
    admitted_limitations TEXT,
    claim_tone TEXT,
    core_contribution TEXT,
    distill_source TEXT,
    distilled_at TEXT
);

CREATE TABLE IF NOT EXISTS review_benchmarks (
    benchmark_id TEXT PRIMARY KEY,
    target_journal TEXT,
    topic_filter TEXT,
    paper_count INTEGER,
    fulltext_count INTEGER,
    summary_json TEXT,
    created_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_papers_domain ON papers(domain_tag);
CREATE INDEX IF NOT EXISTS idx_papers_journal ON papers(journal);
CREATE INDEX IF NOT EXISTS idx_papers_year ON papers(year);
CREATE INDEX IF NOT EXISTS idx_papers_ft ON papers(fulltext_source);
CREATE INDEX IF NOT EXISTS idx_distill_vv ON distillations(vv_level);
"""

# PaperLens v2 extension tables — strictly additive, never mutating legacy tables/views.
EXTENSION_SCHEMA_SQL = """
-- Multi-domain, non-destructive analysis table (preserves manual/curated legacy distillations)
CREATE TABLE IF NOT EXISTS paper_analyses (
    paper_id TEXT NOT NULL REFERENCES papers(paper_id) ON DELETE CASCADE,
    profile_id TEXT NOT NULL,
    analyzer_version TEXT NOT NULL,
    evidence_scope TEXT NOT NULL,
    method_primary TEXT,
    method_tags_json TEXT,
    validation_tier INTEGER,
    validation_label TEXT,
    validation_evidence TEXT,
    primary_outcome TEXT,
    theoretical_lens TEXT,
    causal_or_design TEXT,
    sensitivity_rigor TEXT,
    open_science_tier TEXT,
    code_repo_detected INTEGER DEFAULT 0,
    code_urls_json TEXT,
    ethics_irb_detected INTEGER DEFAULT 0,
    limitations_json TEXT,
    claim_calibration TEXT,
    domain_metrics_json TEXT,
    evidence_snippets_json TEXT,
    confidence REAL DEFAULT 0.0,
    source_layer TEXT DEFAULT 'auto',
    analyzed_at TEXT NOT NULL,
    PRIMARY KEY (paper_id, profile_id)
);

CREATE INDEX IF NOT EXISTS idx_analyses_profile ON paper_analyses(profile_id);
CREATE INDEX IF NOT EXISTS idx_analyses_method ON paper_analyses(method_primary);
CREATE INDEX IF NOT EXISTS idx_analyses_tier ON paper_analyses(validation_tier);
CREATE INDEX IF NOT EXISTS idx_analyses_profile_method ON paper_analyses(profile_id, method_primary);
CREATE INDEX IF NOT EXISTS idx_analyses_profile_tier ON paper_analyses(profile_id, validation_tier);
CREATE INDEX IF NOT EXISTS idx_analyses_claim_tier ON paper_analyses(claim_calibration, validation_tier);
CREATE INDEX IF NOT EXISTS idx_analyses_tier_code ON paper_analyses(validation_tier DESC, code_repo_detected DESC, paper_id);

-- Compact structural motif postings table for O(log N) L3 cross-disciplinary retrieval at 100k-500k+ scale
CREATE TABLE IF NOT EXISTS discovery_motifs (
    paper_id TEXT NOT NULL REFERENCES papers(paper_id) ON DELETE CASCADE,
    motif_key TEXT NOT NULL,
    strength INTEGER NOT NULL,
    role_mask INTEGER NOT NULL DEFAULT 0,
    profile_id TEXT NOT NULL,
    year INTEGER,
    validation_tier INTEGER DEFAULT 0,
    PRIMARY KEY (paper_id, motif_key)
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS idx_dm_anchor
ON discovery_motifs(motif_key, profile_id, validation_tier DESC, strength DESC, paper_id);

CREATE INDEX IF NOT EXISTS idx_dm_history
ON discovery_motifs(motif_key, profile_id, year, validation_tier DESC, strength DESC, paper_id);

-- Optional manual overrides that always take precedence over automated labels
CREATE TABLE IF NOT EXISTS manual_overrides (
    paper_id TEXT NOT NULL REFERENCES papers(paper_id) ON DELETE CASCADE,
    field_name TEXT NOT NULL,
    field_value TEXT,
    note TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (paper_id, field_name)
);

-- Generic multi-dimension scoring table (supports arbitrary user rubrics, e.g., 6-12D evaluation frameworks)
CREATE TABLE IF NOT EXISTS paper_dimensions (
    paper_id TEXT NOT NULL REFERENCES papers(paper_id) ON DELETE CASCADE,
    framework_id TEXT NOT NULL DEFAULT 'default',
    dim_key TEXT NOT NULL,
    dim_label TEXT,
    score REAL NOT NULL,
    max_score REAL NOT NULL DEFAULT 5.0,
    rationale TEXT,
    source_layer TEXT NOT NULL DEFAULT 'auto',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (paper_id, framework_id, dim_key)
);

CREATE INDEX IF NOT EXISTS idx_dimensions_fw ON paper_dimensions(framework_id);
CREATE INDEX IF NOT EXISTS idx_dimensions_key ON paper_dimensions(dim_key);

-- Metadata & audit log for analyzer runs
CREATE TABLE IF NOT EXISTS analysis_runs (
    run_id TEXT PRIMARY KEY,
    analyzer_version TEXT NOT NULL,
    profiles_used TEXT,
    paper_count INTEGER,
    fulltext_count INTEGER,
    elapsed_seconds REAL,
    created_at TEXT NOT NULL
);
"""

FTS_TOKENIZER_MAP = {
    "porter": "porter unicode61",
    "porter unicode61": "porter unicode61",
    "trigram": "trigram",
}


def resolve_fts_tokenizer(tokenizer: str | None) -> str:
    """Resolve user-facing tokenizer alias ('porter' | 'trigram') and validate SQLite support."""
    key = (tokenizer or "porter").strip().lower()
    if key not in FTS_TOKENIZER_MAP:
        raise ValueError(f"Unsupported FTS5 tokenizer '{tokenizer}'. Choose 'porter' or 'trigram'.")
    resolved = FTS_TOKENIZER_MAP[key]
    if resolved == "trigram" and sqlite3.sqlite_version_info < (3, 34, 0):
        raise RuntimeError(
            f"SQLite >= 3.34.0 is required for the 'trigram' FTS5 tokenizer (current: {sqlite3.sqlite_version}). "
            "Use '--fts-tokenizer porter' or upgrade Python/SQLite."
        )
    return resolved


def get_fts_tokenizer(conn: sqlite3.Connection) -> str:
    """Inspect sqlite_master to determine the active tokenizer of `papers_fts`."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'papers_fts'"
    ).fetchone()
    if not row or not row["sql"]:
        return "porter unicode61"
    m = re.search(r"tokenize\s*=\s*'([^']+)'", row["sql"], re.I)
    return m.group(1).strip().lower() if m else "porter unicode61"


def _fts_schema_sql(tokenizer: str) -> str:
    return f"""
CREATE VIRTUAL TABLE IF NOT EXISTS papers_fts USING fts5(
    paper_id UNINDEXED,
    title,
    abstract,
    journal,
    journal_group,
    domain_tag,
    subtopic_tag,
    method_tags,
    core_contribution,
    fulltext_body,
    tokenize='{tokenizer}'
);
"""


FTS_SCHEMA_SQL = _fts_schema_sql("porter unicode61")


def fts_has_fulltext_column(conn: sqlite3.Connection) -> bool:
    if not has_table(conn, "papers_fts"):
        return False
    return "fulltext_body" in table_columns(conn, "papers_fts")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def norm_doi(doi: str | None) -> str:
    if not doi:
        return ""
    s = doi.strip().lower()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    return s.strip()


def make_paper_id(doi: str | None, openalex_id: str | None, title: str) -> str:
    d = norm_doi(doi)
    if d:
        return f"doi:{d}"
    if openalex_id:
        oa = openalex_id.strip().rstrip("/").split("/")[-1]
        if oa:
            return f"oa:{oa}"
    digest = hashlib.sha1((title or "").strip().lower().encode("utf-8")).hexdigest()[:16]
    return f"title:{digest}"


def infer_data_root(db_path: Path) -> Path:
    """Infer root directory containing raw_fulltext/ relative to the SQLite file."""
    resolved = db_path.resolve()
    if resolved.parent.name.lower() in {"db", "database", "data"}:
        candidate = resolved.parent.parent
        if (candidate / "raw_fulltext").exists() or (candidate / "raw_pdfs").exists():
            return candidate
    return resolved.parent


def connect(db_path: str | Path, *, readonly: bool = False) -> sqlite3.Connection:
    path = Path(db_path).resolve()
    if readonly:
        uri = f"{path.as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    if not readonly:
        conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def ensure_schema(
    conn: sqlite3.Connection,
    *,
    with_fts: bool = True,
    fts_tokenizer: str | None = None,
) -> bool:
    """Ensure base, extension, and FTS5 tables exist.

    Returns True if `papers_fts` was newly created or recreated (e.g., upgraded from a legacy
    9-column schema or tokenizer change), signaling callers that the FTS5 index should be
    repopulated when `papers` already contains rows.
    """
    conn.executescript(BASE_SCHEMA_SQL)
    conn.executescript(EXTENSION_SCHEMA_SQL)
    fts_recreated = False
    if with_fts:
        target_tok = resolve_fts_tokenizer(fts_tokenizer) if fts_tokenizer is not None else None
        if has_table(conn, "papers_fts"):
            cur_tok = get_fts_tokenizer(conn)
            needs_drop = (target_tok is not None and cur_tok != target_tok) or (not fts_has_fulltext_column(conn))
            if needs_drop:
                conn.execute("DROP TABLE IF EXISTS papers_fts")
                conn.executescript(_fts_schema_sql(target_tok or cur_tok))
                fts_recreated = True
        else:
            conn.executescript(_fts_schema_sql(target_tok or "porter unicode61"))
            fts_recreated = True
    conn.commit()
    return fts_recreated


def has_table(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def table_columns(conn: sqlite3.Connection, table_name: str) -> list[str]:
    return [r["name"] for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()]


def load_paper_text(
    row: sqlite3.Row | dict,
    data_root: Path,
    *,
    max_chars: int = 120_000,
) -> tuple[str, str]:
    """Return (text, scope) where scope is 'fulltext', 'abstract', or 'metadata'."""
    ft_path = row["fulltext_path"] if "fulltext_path" in row.keys() else None
    ft_source = row["fulltext_source"] if "fulltext_source" in row.keys() else "none"
    if ft_path and ft_source and ft_source != "none":
        p = Path(ft_path)
        if not p.is_absolute():
            p = data_root / p
        if p.is_file():
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")
                if len(txt.strip()) >= 1200:
                    return txt[:max_chars], "fulltext"
            except OSError:
                pass
    title = row["title"] or ""
    abstract = row["abstract"] or ""
    if abstract.strip():
        return f"{title}\n\n{abstract}", "abstract"
    return title, "metadata"


def iter_batches(items: list, size: int) -> Iterable[list]:
    for i in range(0, len(items), size):
        yield items[i : i + size]
