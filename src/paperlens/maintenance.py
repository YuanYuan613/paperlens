"""Database health checks (`doctor`), privacy-safe exports, and sanitized demo DB builder."""
from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path
from typing import Any

from .analyzer import run_batch_analysis
from .schema import connect, ensure_schema, has_table, infer_data_root, now_iso


def run_doctor(conn: sqlite3.Connection, db_path: Path) -> dict[str, Any]:
    """Run non-destructive integrity, path, duplicate, and coverage diagnostics."""
    data_root = infer_data_root(db_path)

    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    fk_issues = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    total_papers = conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]

    # Check fulltext paths
    ft_rows = conn.execute(
        "SELECT paper_id, fulltext_path, fulltext_chars FROM papers WHERE fulltext_source != 'none'"
    ).fetchall()
    missing_ft = 0
    zero_byte_ft = 0
    for r in ft_rows:
        fp = r["fulltext_path"]
        if not fp:
            missing_ft += 1
            continue
        p = Path(fp) if Path(fp).is_absolute() else (data_root / fp)
        if not p.is_file():
            missing_ft += 1
        elif p.stat().st_size == 0:
            zero_byte_ft += 1

    dup_dois = conn.execute(
        "SELECT COUNT(*) FROM (SELECT lower(doi) FROM papers WHERE doi IS NOT NULL AND trim(doi)!='' GROUP BY lower(doi) HAVING COUNT(*)>1)"
    ).fetchone()[0]
    dup_titles = conn.execute(
        "SELECT COUNT(*) FROM (SELECT lower(trim(title)) FROM papers GROUP BY lower(trim(title)) HAVING COUNT(*)>1)"
    ).fetchone()[0]

    has_v2 = has_table(conn, "paper_analyses")
    v2_count = conn.execute("SELECT COUNT(DISTINCT paper_id) FROM paper_analyses").fetchone()[0] if has_v2 else 0
    has_dims = has_table(conn, "paper_dimensions")
    dims_papers = conn.execute("SELECT COUNT(DISTINCT paper_id) FROM paper_dimensions").fetchone()[0] if has_dims else 0
    has_fts = has_table(conn, "papers_fts")
    fts_count = conn.execute("SELECT COUNT(*) FROM papers_fts").fetchone()[0] if has_fts else 0
    has_legacy = has_table(conn, "distillations")
    legacy_count = conn.execute("SELECT COUNT(*) FROM distillations").fetchone()[0] if has_legacy else 0
    has_private = has_table(conn, "local_research_12d")
    private_count = conn.execute("SELECT COUNT(*) FROM local_research_12d").fetchone()[0] if has_private else 0

    status = "healthy" if (integrity == "ok" and fk_issues == 0 and missing_ft == 0 and zero_byte_ft == 0 and dup_dois == 0) else "warnings"

    return {
        "checked_at": now_iso(),
        "db_path": str(db_path.resolve()),
        "db_size_mb": round(db_path.stat().st_size / 1_048_576, 2),
        "status": status,
        "sqlite_integrity": integrity,
        "foreign_key_violations": fk_issues,
        "total_papers": total_papers,
        "fulltext_papers": len(ft_rows),
        "missing_fulltext_files": missing_ft,
        "zero_byte_fulltext_files": zero_byte_ft,
        "duplicate_dois": dup_dois,
        "duplicate_exact_titles": dup_titles,
        "legacy_distillations_rows": legacy_count,
        "v2_paper_analyses_papers": v2_count,
        "paper_dimensions_papers": dims_papers,
        "fts5_indexed_rows": fts_count,
        "private_local_research_rows": private_count,
    }


def export_csv_json(
    conn: sqlite3.Connection,
    out_path: str | Path,
    *,
    fmt: str = "csv",
    profile: str | None = None,
    journal: str | None = None,
    fulltext_only: bool = False,
) -> int:
    """Export public bibliographic + v2 analysis records (never exports private local manuscripts)."""
    use_v2 = has_table(conn, "paper_analyses") and conn.execute("SELECT COUNT(*) FROM paper_analyses").fetchone()[0] > 0
    where: list[str] = []
    params: list[Any] = []

    if profile and use_v2:
        where.append("pa.profile_id = ?")
        params.append(profile)
    if journal:
        where.append("(lower(p.journal) LIKE lower(?) OR lower(p.journal_group) LIKE lower(?))")
        params.extend([f"%{journal}%", f"%{journal}%"])
    if fulltext_only:
        where.append("p.fulltext_source != 'none'")

    if use_v2:
        sql = """
            SELECT p.paper_id, p.doi, p.year, p.journal, p.journal_group, p.domain_tag,
                   p.subtopic_tag, p.cited_by_count, p.is_oa, p.title, p.authors,
                   pa.profile_id, pa.evidence_scope, pa.method_primary, pa.method_tags_json,
                   pa.validation_tier, pa.validation_label, pa.primary_outcome,
                   pa.theoretical_lens, pa.causal_or_design, pa.sensitivity_rigor,
                   pa.open_science_tier, pa.code_repo_detected, pa.limitations_json,
                   pa.claim_calibration, pa.confidence
            FROM papers p
            JOIN paper_analyses pa ON p.paper_id = pa.paper_id
        """
    else:
        sql = """
            SELECT p.paper_id, p.doi, p.year, p.journal, p.journal_group, p.domain_tag,
                   p.subtopic_tag, p.cited_by_count, p.is_oa, p.title, p.authors
            FROM papers p
        """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY p.year DESC, p.cited_by_count DESC"

    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    if fmt.lower() == "json":
        target.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        if rows:
            with target.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader()
                for r in rows:
                    # Guard against Excel's 32,767-char cell limit on huge author lists
                    if r.get("authors") and len(str(r["authors"])) > 8000:
                        r = dict(r)
                        parts = str(r["authors"]).split(";")
                        r["authors"] = "; ".join(parts[:10]) + " et al."
                    w.writerow(r)
    return len(rows)


def build_sanitized_sample_db(
    source_db: str | Path,
    target_db: str | Path,
    *,
    per_profile: int = 30,
    include_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Create a lightweight, copyright-safe, public-metadata-only SQLite sample for GitHub."""
    src_path = Path(source_db).resolve()
    dst_path = Path(target_db).resolve()
    if dst_path.exists():
        dst_path.unlink()

    src = connect(src_path, readonly=True)
    dst = connect(dst_path, readonly=False)
    ensure_schema(dst, with_fts=True)

    # Select representative, clean, high-signal papers across all 5 domain profiles
    use_v2 = has_table(src, "paper_analyses") and src.execute("SELECT COUNT(*) FROM paper_analyses").fetchone()[0] > 0
    selected_ids: list[str] = list(include_ids or [])

    if use_v2:
        profiles = [r[0] for r in src.execute("SELECT DISTINCT profile_id FROM paper_analyses ORDER BY profile_id").fetchall()]
        for prof_id in profiles:
            # Prefer clean canonical domain tags (excluding broad catch-all batches) & rich abstracts
            rows = src.execute(
                """SELECT p.paper_id
                   FROM papers p
                   JOIN paper_analyses pa ON p.paper_id = pa.paper_id
                   WHERE pa.profile_id = ?
                     AND COALESCE(p.domain_tag, '') NOT IN ('broad_safety_and_nature', 'research_articles')
                     AND p.doi IS NOT NULL AND trim(p.doi) != ''
                     AND p.abstract IS NOT NULL AND length(trim(p.abstract)) >= 180
                     AND p.year BETWEEN 2018 AND 2026
                   ORDER BY p.is_oa DESC, pa.validation_tier DESC, p.cited_by_count DESC, p.year DESC
                   LIMIT ?""",
                (prof_id, int(per_profile)),
            ).fetchall()
            # Keep total per profile bounded at per_profile while retaining pinned include_ids
            prof_existing = [
                pid for pid in selected_ids
                if src.execute("SELECT 1 FROM paper_analyses WHERE paper_id=? AND profile_id=?", (pid, prof_id)).fetchone()
            ]
            need = max(0, int(per_profile) - len(prof_existing))
            added = 0
            for r in rows:
                pid = r["paper_id"]
                if pid not in selected_ids and added < need:
                    selected_ids.append(pid)
                    added += 1
    else:
        rows = src.execute(
            """SELECT paper_id FROM papers
               WHERE doi IS NOT NULL AND trim(doi) != ''
                 AND abstract IS NOT NULL AND length(trim(abstract)) >= 120
               ORDER BY is_oa DESC, cited_by_count DESC
               LIMIT ?""",
            (int(per_profile * 5),),
        ).fetchall()
        selected_ids.extend(r["paper_id"] for r in rows)

    selected_ids = list(dict.fromkeys(selected_ids))
    placeholders = ",".join("?" for _ in selected_ids)
    paper_rows = src.execute(
        f"SELECT * FROM papers WHERE paper_id IN ({placeholders})",
        selected_ids,
    ).fetchall()

    inserted = 0
    for r in paper_rows:
        authors = r["authors"] or ""
        if len(authors) > 2000:
            parts = [p.strip() for p in authors.split(";") if p.strip()]
            authors = "; ".join(parts[:12]) + " et al."
        dst.execute(
            """INSERT OR REPLACE INTO papers (
                   paper_id, doi, openalex_id, pmcid, pmid, title, authors, year,
                   journal, journal_group, issn, domain_tag, subtopic_tag,
                   cited_by_count, is_oa, oa_status, oa_url, pdf_url, abstract,
                   fulltext_source, fulltext_path, fulltext_chars, imported_at
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                r["paper_id"],
                r["doi"],
                r["openalex_id"],
                r["pmcid"],
                r["pmid"],
                r["title"],
                authors,
                r["year"],
                r["journal"],
                r["journal_group"],
                r["issn"],
                r["domain_tag"],
                r["subtopic_tag"],
                r["cited_by_count"],
                r["is_oa"],
                r["oa_status"],
                r["oa_url"],
                None,  # strip direct pdf_url to keep metadata purely bibliographic
                r["abstract"],
                "none",
                None,
                0,
                r["imported_at"],
            ),
        )
        inserted += 1
    dst.commit()
    src.close()

    # Run fresh PaperLens v2 analysis + FTS5 on the sanitized sample DB
    stats = run_batch_analysis(dst, dst_path, rebuild_fts=True)
    dst.execute("VACUUM")
    dst.close()

    return {
        "target_db": str(dst_path),
        "papers_included": inserted,
        "size_kb": round(dst_path.stat().st_size / 1024, 1),
        "profiles": stats["profiles"],
    }


DIMENSION_CSV_FIELDS = ["paper_id", "dim_key", "dim_label", "score", "max_score", "rationale", "reviewer"]

DEFAULT_6D_TEMPLATE = [
    ("empirical_validation", "Empirical Validation", 5.0),
    ("open_reproducibility", "Open Science & Code", 5.0),
    ("methodological_rigor", "Sensitivity & Rigor", 5.0),
    ("theoretical_anchoring", "Theoretical Anchoring", 5.0),
    ("causal_study_design", "Study / Causal Design", 5.0),
    ("transparency_calibration", "Transparency & Calibration", 5.0),
]


def export_dimensions_template(
    conn: sqlite3.Connection,
    out_path: str | Path,
    *,
    framework_id: str = "paperlens_6d",
    profile: str | None = None,
    limit: int | None = None,
    blank: bool = False,
) -> dict[str, Any]:
    """Export a UTF-8 BOM CSV spreadsheet of multi-dimension scores for Excel/Notion/Feishu team review."""
    ensure_schema(conn, with_fts=False)
    params: list[Any] = []
    where: list[str] = []
    use_v2 = has_table(conn, "paper_analyses") and conn.execute("SELECT COUNT(*) FROM paper_analyses").fetchone()[0] > 0

    if profile and use_v2:
        sql = """
            SELECT p.paper_id, p.title, p.year, p.journal
            FROM papers p
            JOIN paper_analyses pa ON p.paper_id = pa.paper_id
            WHERE pa.profile_id = ?
            ORDER BY p.cited_by_count DESC, p.year DESC
        """
        params.append(profile)
    else:
        sql = "SELECT paper_id, title, year, journal FROM papers ORDER BY cited_by_count DESC, year DESC"
    if limit:
        sql += f" LIMIT {int(limit)}"
    papers = conn.execute(sql, params).fetchall()

    existing_map: dict[str, list[sqlite3.Row]] = {}
    if has_table(conn, "paper_dimensions"):
        for r in conn.execute(
            "SELECT paper_id, dim_key, dim_label, score, max_score, rationale FROM paper_dimensions WHERE framework_id = ? ORDER BY dim_key",
            (framework_id,),
        ):
            existing_map.setdefault(r["paper_id"], []).append(r)

    rows_out: list[dict[str, Any]] = []
    for p in papers:
        pid = p["paper_id"]
        existing = existing_map.get(pid) or []
        if existing:
            for dr in existing:
                rows_out.append(
                    {
                        "paper_id": pid,
                        "dim_key": dr["dim_key"],
                        "dim_label": dr["dim_label"] or dr["dim_key"],
                        "score": "" if blank else dr["score"],
                        "max_score": dr["max_score"],
                        "rationale": "" if blank else (dr["rationale"] or ""),
                        "reviewer": "",
                    }
                )
        else:
            for dk, dl, mx in DEFAULT_6D_TEMPLATE:
                rows_out.append(
                    {
                        "paper_id": pid,
                        "dim_key": dk,
                        "dim_label": dl,
                        "score": "",
                        "max_score": mx,
                        "rationale": "",
                        "reviewer": "",
                    }
                )

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=DIMENSION_CSV_FIELDS)
        w.writeheader()
        for r in rows_out:
            w.writerow(r)

    return {
        "out_path": str(target.resolve()),
        "framework_id": framework_id,
        "papers": len(papers),
        "rows_written": len(rows_out),
    }


def import_dimensions_csv(
    conn: sqlite3.Connection,
    csv_path: str | Path,
    *,
    framework_id: str = "paperlens_6d",
) -> dict[str, Any]:
    """Batch-import human-reviewed multi-dimension scores from CSV (always sets source_layer='manual')."""
    ensure_schema(conn, with_fts=False)
    src = Path(csv_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Dimensions CSV not found: {src}")

    valid_ids = {r[0] for r in conn.execute("SELECT paper_id FROM papers").fetchall()}
    to_upsert: list[tuple[Any, ...]] = []
    skipped_blank = 0
    skipped_unknown = 0
    ts = now_iso()

    with src.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            pid = (row.get("paper_id") or "").strip()
            dim_key = (row.get("dim_key") or "").strip()
            raw_score = (row.get("score") or "").strip()
            if not pid or not dim_key or raw_score == "":
                skipped_blank += 1
                continue
            if pid not in valid_ids:
                skipped_unknown += 1
                continue
            score = float(raw_score)
            raw_max = (row.get("max_score") or "").strip()
            max_score = float(raw_max) if raw_max else 5.0
            dim_label = (row.get("dim_label") or dim_key).strip()
            rationale = (row.get("rationale") or "").strip()
            reviewer = (row.get("reviewer") or "").strip()
            if reviewer:
                rationale = f"[{reviewer}] {rationale}".strip()
            to_upsert.append((pid, framework_id, dim_key, dim_label, score, max_score, rationale, "manual", ts))

    if to_upsert:
        conn.executemany(
            """INSERT OR REPLACE INTO paper_dimensions
               (paper_id, framework_id, dim_key, dim_label, score, max_score, rationale, source_layer, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            to_upsert,
        )
        conn.commit()

    return {
        "source_csv": str(src),
        "framework_id": framework_id,
        "imported_rows": len(to_upsert),
        "skipped_blank": skipped_blank,
        "skipped_unknown_paper_id": skipped_unknown,
    }
