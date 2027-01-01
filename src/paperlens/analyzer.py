"""Core multi-domain analysis & distillation engine.

Writes structured, evidence-backed analysis records into `paper_analyses` without
ever clobbering legacy/curated `distillations` or `local_research_12d` rows.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .profiles import DomainProfile, PROFILES, Rule, route_profile
from .schema import (
    ensure_schema,
    has_table,
    infer_data_root,
    load_paper_text,
    now_iso,
)
from .sections import ParsedPaper, find_snippet, parse_document

ANALYZER_VERSION = "0.3.2"

STRONG_CLAIM_RE = re.compile(
    r"\b(proves?|guarantees?|eliminates?|solves? (?:the|all)|optimal solution|universally|always outperforms|first to solve|definitive proof)\b",
    re.I,
)
CAUTIOUS_CLAIM_RE = re.compile(
    r"\b(suggests?|indicates?|exploratory|under (?:the )?(?:assumed|given|stylized) conditions|conditional on|preliminary|may |could |within the scope|stylized|archetype|subject to limitations)\b",
    re.I,
)
ETHICS_IRB_RE = re.compile(
    r"\b(ethics committee|institutional review board|\birb\b|ethical approval|informed consent|declaration of helsinki|human subjects approval)\b",
    re.I,
)
UPON_REQUEST_RE = re.compile(
    r"\b(upon (?:reasonable )?request|available from the (?:corresponding )?author|on request)\b",
    re.I,
)
AVAILABILITY_STMT_RE = re.compile(
    r"\b(data availability|code availability|software availability|replication package|reproducibility package|supplementary (?:material|code|data))\b",
    re.I,
)


@dataclass(slots=True)
class AnalysisResult:
    paper_id: str
    profile_id: str
    analyzer_version: str
    evidence_scope: str
    method_primary: str
    method_tags: list[str]
    validation_tier: int
    validation_label: str
    validation_evidence: str
    primary_outcome: str
    theoretical_lens: str
    causal_or_design: str
    sensitivity_rigor: str
    open_science_tier: str
    code_repo_detected: int
    code_urls: list[str]
    ethics_irb_detected: int
    limitations: list[str]
    claim_calibration: str
    domain_metrics: dict[str, Any]
    evidence_snippets: dict[str, str]
    confidence: float
    source_layer: str
    analyzed_at: str


def _pick_scope_text(doc: ParsedPaper, scope: str) -> str:
    if scope == "title":
        return f"{doc.title}\n{doc.abstract}"
    if scope == "method":
        return doc.own_method_text
    if scope == "results":
        return doc.results_text
    if scope == "limitations":
        return doc.limitations_text
    return doc.body_no_refs


def _score_rules(
    doc: ParsedPaper, rules: tuple[Rule, ...], *, max_tags: int = 4
) -> tuple[list[tuple[str, float, str | None]], dict[str, int]]:
    scored: list[tuple[str, float, str | None]] = []
    hit_counts: dict[str, int] = {}
    for rule in rules:
        text = _pick_scope_text(doc, rule.scope)
        if not text:
            continue
        matches = list(re.finditer(rule.pattern, text, re.I))
        if not matches:
            continue
        count = len(matches)
        # Log-dampened frequency + weight avoids one repeated word dominating
        score = rule.weight * (1.0 + min(count - 1, 5) * 0.22)
        snippet = find_snippet(text, rule.pattern)
        scored.append((rule.label, score, snippet))
        hit_counts[rule.label] = count
    scored.sort(key=lambda x: -x[1])
    return scored[:max_tags], hit_counts


def _detect_validation(
    doc: ParsedPaper, profile: DomainProfile, method_primary: str
) -> tuple[int, str, str, str | None]:
    # Survey / Review / Taxonomy papers are secondary synthesis works (L0 on empirical validation)
    # unless they explicitly run a primary empirical study/experiment.
    is_review = any(k in method_primary.lower() for k in ("survey", "review", "taxonomy", "meta-analysis"))
    if is_review and not re.search(r"\b(we conducted (?:a |an )?(?:experiment|survey|field|drill)|our (?:empirical|experimental) study)\b", doc.own_method_text, re.I):
        return 0, profile.default_validation_label, f"[{doc.scope}] secondary review/survey synthesis (L0)", None

    for tier_rule in profile.validation_ladder:
        text = _pick_scope_text(doc, tier_rule.scope)
        if not text:
            continue
        m = re.search(tier_rule.pattern, text, re.I | re.S)
        if m:
            snippet = find_snippet(text, tier_rule.pattern)
            ev = f"[{doc.scope}] matched tier {tier_rule.tier}: {snippet or m.group(0)[:120]}"
            return tier_rule.tier, tier_rule.label, ev, snippet
    return 0, profile.default_validation_label, f"[{doc.scope}] no explicit empirical/validation tier signal detected", None


def _detect_open_science(doc: ParsedPaper) -> tuple[str, int, list[str], str | None]:
    avail_text = doc.availability_text or doc.body_no_refs
    urls = doc.repo_urls
    if urls:
        return "Public Code/Data Repository", 1, urls, urls[0]
    if UPON_REQUEST_RE.search(avail_text):
        return "Upon Request Only", 0, [], find_snippet(avail_text, UPON_REQUEST_RE)
    if AVAILABILITY_STMT_RE.search(avail_text):
        return "Availability / Supplement Statement (No Public Repo URL)", 0, [], find_snippet(avail_text, AVAILABILITY_STMT_RE)
    if doc.scope != "fulltext":
        return "Not Identifiable from Abstract/Metadata", 0, [], None
    return "Not Reported in Fulltext", 0, [], None


def _detect_claim_calibration(doc: ParsedPaper) -> str:
    head = f"{doc.title}\n{doc.abstract}"
    has_strong = bool(STRONG_CLAIM_RE.search(head))
    has_cautious = bool(CAUTIOUS_CLAIM_RE.search(head))
    if has_cautious and not has_strong:
        return "Cautious / Conditional"
    if has_strong and not has_cautious:
        return "Strong / Prescriptive"
    if has_strong and has_cautious:
        return "Mixed (Strong Claim with Qualifiers)"
    return "Moderate / Applied"


def analyze_paper(
    row: sqlite3.Row | dict[str, Any],
    data_root: Path,
    *,
    profile_override: str | None = None,
) -> AnalysisResult:
    """Analyze a single paper with section-aware parsing and domain-specific rules."""
    raw_text, scope = load_paper_text(row, data_root)
    doc = parse_document(row["title"] or "", row["abstract"] or "", raw_text, scope)

    if profile_override:
        if profile_override not in PROFILES:
            raise ValueError(f"Unknown profile '{profile_override}'. Available: {sorted(PROFILES)}")
        profile = PROFILES[profile_override]
    else:
        profile = route_profile(
            row["domain_tag"],
            row["journal_group"],
            row["journal"],
            row["title"],
            row["abstract"],
        )

    snippets: dict[str, str] = {}

    methods_scored, _ = _score_rules(doc, profile.method_rules, max_tags=4)
    if methods_scored:
        method_primary = methods_scored[0][0]
        method_tags = [m[0] for m in methods_scored]
        if methods_scored[0][2]:
            snippets["method"] = methods_scored[0][2]
    else:
        method_primary = profile.default_method
        method_tags = [profile.default_method]

    val_tier, val_label, val_ev, val_snip = _detect_validation(doc, profile, method_primary)
    if val_snip:
        snippets["validation"] = val_snip

    outcomes_scored, _ = _score_rules(doc, profile.outcome_rules, max_tags=3)
    primary_outcome = " + ".join(x[0] for x in outcomes_scored[:2]) if outcomes_scored else profile.default_outcome
    if outcomes_scored and outcomes_scored[0][2]:
        snippets["outcome"] = outcomes_scored[0][2]

    theory_scored, _ = _score_rules(doc, profile.theory_rules, max_tags=2)
    theoretical_lens = " + ".join(x[0] for x in theory_scored) if theory_scored else "Not Explicitly Anchored"

    design_scored, _ = _score_rules(doc, profile.design_rules, max_tags=2)
    causal_or_design = " + ".join(x[0] for x in design_scored) if design_scored else "Descriptive / Unspecified"

    rigor_scored, _ = _score_rules(doc, profile.rigor_rules, max_tags=2)
    sensitivity_rigor = " + ".join(x[0] for x in rigor_scored) if rigor_scored else (
        "Not Detected in Fulltext" if scope == "fulltext" else "Unobserved (Abstract/Metadata Only)"
    )

    os_tier, code_flag, code_urls, os_snip = _detect_open_science(doc)
    if os_snip:
        snippets["open_science"] = os_snip

    ethics_flag = 1 if ETHICS_IRB_RE.search(doc.body_no_refs) else 0

    lim_scored, _ = _score_rules(doc, profile.limitation_rules, max_tags=6)
    limitations = [x[0] for x in lim_scored]
    if lim_scored and lim_scored[0][2]:
        snippets["limitations"] = lim_scored[0][2]

    claim_cal = _detect_claim_calibration(doc)

    # Confidence reflects both evidence depth (fulltext vs abstract vs metadata) and rule hit coverage
    scope_base = {"fulltext": 0.72, "abstract": 0.45, "metadata": 0.22}[scope]
    signal_bonus = 0.0
    if methods_scored:
        signal_bonus += 0.10
    if val_tier > 0:
        signal_bonus += 0.08
    if outcomes_scored:
        signal_bonus += 0.05
    if limitations:
        signal_bonus += 0.05
    confidence = round(min(0.99, scope_base + signal_bonus), 3)

    domain_metrics = {
        "fulltext_chars": int(row["fulltext_chars"] or 0),
        "has_abstract": bool((row["abstract"] or "").strip()),
        "cited_by_count": int(row["cited_by_count"] or 0),
        "year": row["year"],
        "method_hit_count": len(methods_scored),
        "limitation_count": len(limitations),
    }

    return AnalysisResult(
        paper_id=row["paper_id"],
        profile_id=profile.profile_id,
        analyzer_version=ANALYZER_VERSION,
        evidence_scope=scope,
        method_primary=method_primary,
        method_tags=method_tags,
        validation_tier=val_tier,
        validation_label=val_label,
        validation_evidence=val_ev,
        primary_outcome=primary_outcome,
        theoretical_lens=theoretical_lens,
        causal_or_design=causal_or_design,
        sensitivity_rigor=sensitivity_rigor,
        open_science_tier=os_tier,
        code_repo_detected=code_flag,
        code_urls=code_urls,
        ethics_irb_detected=ethics_flag,
        limitations=limitations,
        claim_calibration=claim_cal,
        domain_metrics=domain_metrics,
        evidence_snippets=snippets,
        confidence=confidence,
        source_layer="auto",
        analyzed_at=now_iso(),
    )


def run_batch_analysis(
    conn: sqlite3.Connection,
    db_path: Path,
    *,
    profile_override: str | None = None,
    domain_filter: str | None = None,
    limit: int | None = None,
    rebuild_fts: bool = True,
) -> dict[str, Any]:
    """Run multi-domain analysis across the DB and store results in `paper_analyses`."""
    t0 = time.perf_counter()
    ensure_schema(conn, with_fts=rebuild_fts)
    data_root = infer_data_root(db_path)

    sql = "SELECT * FROM papers"
    params: list[Any] = []
    if domain_filter:
        sql += " WHERE lower(domain_tag) = lower(?) OR lower(journal_group) LIKE lower(?)"
        params.extend([domain_filter, f"%{domain_filter}%"])
    sql += " ORDER BY year DESC, cited_by_count DESC"
    if limit:
        sql += f" LIMIT {int(limit)}"

    rows = conn.execute(sql, params).fetchall()

    # Load manual overrides if any exist
    overrides: dict[str, dict[str, str]] = {}
    if has_table(conn, "manual_overrides"):
        for ov in conn.execute("SELECT paper_id, field_name, field_value FROM manual_overrides"):
            overrides.setdefault(ov["paper_id"], {})[ov["field_name"]] = ov["field_value"]

    profiles_counter: dict[str, int] = {}
    scope_counter: dict[str, int] = {"fulltext": 0, "abstract": 0, "metadata": 0}
    records_to_write: list[tuple[Any, ...]] = []

    for row in rows:
        res = analyze_paper(row, data_root, profile_override=profile_override)
        # Apply manual overrides (manual > auto)
        ov = overrides.get(res.paper_id)
        source_layer = res.source_layer
        if ov:
            source_layer = "manual_override"
            if "method_primary" in ov:
                res.method_primary = ov["method_primary"]
            if "validation_tier" in ov:
                try:
                    res.validation_tier = int(ov["validation_tier"])
                except ValueError:
                    pass
            if "validation_label" in ov:
                res.validation_label = ov["validation_label"]
            if "primary_outcome" in ov:
                res.primary_outcome = ov["primary_outcome"]
            if "claim_calibration" in ov:
                res.claim_calibration = ov["claim_calibration"]

        profiles_counter[res.profile_id] = profiles_counter.get(res.profile_id, 0) + 1
        scope_counter[res.evidence_scope] = scope_counter.get(res.evidence_scope, 0) + 1
        records_to_write.append(
            (
                res.paper_id,
                res.profile_id,
                res.analyzer_version,
                res.evidence_scope,
                res.method_primary,
                json.dumps(res.method_tags, ensure_ascii=False),
                res.validation_tier,
                res.validation_label,
                res.validation_evidence,
                res.primary_outcome,
                res.theoretical_lens,
                res.causal_or_design,
                res.sensitivity_rigor,
                res.open_science_tier,
                res.code_repo_detected,
                json.dumps(res.code_urls, ensure_ascii=False),
                res.ethics_irb_detected,
                json.dumps(res.limitations, ensure_ascii=False),
                res.claim_calibration,
                json.dumps(res.domain_metrics, ensure_ascii=False),
                json.dumps(res.evidence_snippets, ensure_ascii=False),
                res.confidence,
                source_layer,
                res.analyzed_at,
            )
        )

    # Remove stale profile rows when a paper's routed profile changes (keeps 1 canonical row per paper unless explicitly running a multi-profile override)
    if not profile_override and records_to_write:
        paper_ids = [rec[0] for rec in records_to_write]
        for batch in [paper_ids[i : i + 400] for i in range(0, len(paper_ids), 400)]:
            placeholders = ",".join("?" for _ in batch)
            conn.execute(f"DELETE FROM paper_analyses WHERE paper_id IN ({placeholders})", batch)

    conn.executemany(
        """INSERT OR REPLACE INTO paper_analyses (
               paper_id, profile_id, analyzer_version, evidence_scope,
               method_primary, method_tags_json, validation_tier, validation_label,
               validation_evidence, primary_outcome, theoretical_lens, causal_or_design,
               sensitivity_rigor, open_science_tier, code_repo_detected, code_urls_json,
               ethics_irb_detected, limitations_json, claim_calibration,
               domain_metrics_json, evidence_snippets_json, confidence,
               source_layer, analyzed_at
           ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        records_to_write,
    )

    if rebuild_fts:
        rebuild_fts_index(conn)

    elapsed = round(time.perf_counter() - t0, 2)
    run_id = f"run_{now_iso().replace(':', '').replace('-', '')}"
    conn.execute(
        """INSERT OR REPLACE INTO analysis_runs
           (run_id, analyzer_version, profiles_used, paper_count, fulltext_count, elapsed_seconds, created_at)
           VALUES (?,?,?,?,?,?,?)""",
        (
            run_id,
            ANALYZER_VERSION,
            json.dumps(profiles_counter, ensure_ascii=False),
            len(rows),
            scope_counter["fulltext"],
            elapsed,
            now_iso(),
        ),
    )
    conn.commit()
    return {
        "run_id": run_id,
        "papers_analyzed": len(rows),
        "scopes": scope_counter,
        "profiles": profiles_counter,
        "elapsed_seconds": elapsed,
        "fts_rebuilt": rebuild_fts,
    }


def rebuild_fts_index(conn: sqlite3.Connection) -> int:
    """Rebuild the SQLite FTS5 index joining papers + paper_analyses + legacy distillations."""
    conn.execute("DELETE FROM papers_fts")
    has_legacy = has_table(conn, "distillations")
    has_v2 = has_table(conn, "paper_analyses")

    if has_v2 and has_legacy:
        sql = """
            INSERT INTO papers_fts (
                paper_id, title, abstract, journal, journal_group,
                domain_tag, subtopic_tag, method_tags, core_contribution
            )
            SELECT
                p.paper_id,
                COALESCE(p.title, ''),
                COALESCE(p.abstract, ''),
                COALESCE(p.journal, ''),
                COALESCE(p.journal_group, ''),
                COALESCE(p.domain_tag, ''),
                COALESCE(p.subtopic_tag, ''),
                COALESCE(pa.method_primary, '') || ' ' || COALESCE(pa.method_tags_json, '') || ' ' || COALESCE(d.method_family, ''),
                COALESCE(d.core_contribution, '') || ' ' || COALESCE(pa.primary_outcome, '')
            FROM papers p
            LEFT JOIN (
                SELECT paper_id,
                       GROUP_CONCAT(method_primary, ' ') AS method_primary,
                       GROUP_CONCAT(method_tags_json, ' ') AS method_tags_json,
                       GROUP_CONCAT(primary_outcome, ' ') AS primary_outcome
                FROM paper_analyses
                GROUP BY paper_id
            ) pa ON p.paper_id = pa.paper_id
            LEFT JOIN distillations d ON p.paper_id = d.paper_id
        """
    elif has_v2:
        sql = """
            INSERT INTO papers_fts (
                paper_id, title, abstract, journal, journal_group,
                domain_tag, subtopic_tag, method_tags, core_contribution
            )
            SELECT
                p.paper_id,
                COALESCE(p.title, ''),
                COALESCE(p.abstract, ''),
                COALESCE(p.journal, ''),
                COALESCE(p.journal_group, ''),
                COALESCE(p.domain_tag, ''),
                COALESCE(p.subtopic_tag, ''),
                COALESCE(pa.method_primary, '') || ' ' || COALESCE(pa.method_tags_json, ''),
                COALESCE(pa.primary_outcome, '')
            FROM papers p
            LEFT JOIN paper_analyses pa ON p.paper_id = pa.paper_id
        """
    else:
        sql = """
            INSERT INTO papers_fts (
                paper_id, title, abstract, journal, journal_group,
                domain_tag, subtopic_tag, method_tags, core_contribution
            )
            SELECT
                p.paper_id,
                COALESCE(p.title, ''),
                COALESCE(p.abstract, ''),
                COALESCE(p.journal, ''),
                COALESCE(p.journal_group, ''),
                COALESCE(p.domain_tag, ''),
                COALESCE(p.subtopic_tag, ''),
                '',
                ''
            FROM papers p
        """
    conn.execute(sql)
    count = conn.execute("SELECT COUNT(*) FROM papers_fts").fetchone()[0]
    return int(count)
