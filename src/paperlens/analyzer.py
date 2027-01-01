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
from .sections import ParsedPaper, find_snippet, parse_document, strip_references

ANALYZER_VERSION = "0.6.1"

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
    trace: dict[str, Any] | None = None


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
    doc: ParsedPaper,
    rules: tuple[Rule, ...],
    *,
    max_tags: int = 4,
    collect_trace: bool = False,
) -> tuple[list[tuple[str, float, str | None]], dict[str, int], list[dict[str, Any]]]:
    scored: list[tuple[str, float, str | None]] = []
    hit_counts: dict[str, int] = {}
    traces: list[dict[str, Any]] = []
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
        if collect_trace:
            traces.append(
                {
                    "label": rule.label,
                    "scope": rule.scope,
                    "pattern": rule.pattern,
                    "weight": rule.weight,
                    "hits": count,
                    "score": round(score, 3),
                    "first_match": matches[0].group(0)[:120],
                    "snippet": snippet,
                }
            )
    scored.sort(key=lambda x: -x[1])
    if collect_trace:
        traces.sort(key=lambda x: -float(x["score"]))
    return scored[:max_tags], hit_counts, traces[:max_tags]


NEGATION_PREFIX_RE = re.compile(
    r"(?:lack(?:s|ing)?\s+of|without|no|absence\s+of|not\s+(?:validated|calibrated|tested)\s+(?:against|with|by)|"
    r"future\s+(?:work|studies)\s+(?:should|will|could)\s+(?:include|conduct|collect))\s+(?:[\w-]+\s+){0,4}$",
    re.I,
)


def _is_negated_match(text: str, start: int) -> bool:
    """Return True if a matched span is immediately preceded by an explicit negation/absence phrase."""
    prefix = text[max(0, start - 90) : start]
    return bool(NEGATION_PREFIX_RE.search(prefix))


def _detect_validation(
    doc: ParsedPaper, profile: DomainProfile, method_primary: str
) -> tuple[int, str, str, str | None, dict[str, Any]]:
    # Survey / Review / Taxonomy papers are secondary synthesis works (L0 on empirical validation)
    # unless they explicitly run a primary empirical study/experiment.
    is_review = any(k in method_primary.lower() for k in ("survey", "review", "taxonomy", "meta-analysis"))
    if is_review and not re.search(r"\b(we conducted (?:a |an )?(?:experiment|survey|field|drill)|our (?:empirical|experimental) study)\b", doc.own_method_text, re.I):
        return (
            0,
            profile.default_validation_label,
            f"[{doc.scope}] secondary review/survey synthesis (L0)",
            None,
            {"tier": 0, "reason": "secondary_review_guard", "scope": "method", "pattern": None, "snippet": None},
        )

    for tier_rule in profile.validation_ladder:
        text = _pick_scope_text(doc, tier_rule.scope)
        if not text:
            continue
        for m in re.finditer(tier_rule.pattern, text, re.I | re.S):
            if _is_negated_match(text, m.start()):
                continue
            start = max(0, m.start() - 100)
            end = min(len(text), m.end() + 140)
            snippet = re.sub(r"\s+", " ", text[start:end]).strip()
            ev = f"[{doc.scope}] matched tier {tier_rule.tier}: {snippet or m.group(0)[:120]}"
            return (
                tier_rule.tier,
                tier_rule.label,
                ev,
                snippet,
                {
                    "tier": tier_rule.tier,
                    "label": tier_rule.label,
                    "scope": tier_rule.scope,
                    "pattern": tier_rule.pattern,
                    "matched_text": m.group(0)[:120],
                    "snippet": snippet,
                },
            )
    return (
        0,
        profile.default_validation_label,
        f"[{doc.scope}] no explicit empirical/validation tier signal detected",
        None,
        {"tier": 0, "reason": "default_fallback", "scope": doc.scope, "pattern": None, "snippet": None},
    )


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
    explain: bool = False,
) -> AnalysisResult:
    """Analyze a single paper with section-aware parsing and domain-specific rules.

    When ``explain=True``, attaches a detailed ``trace`` dictionary recording every matched
    regex rule, section scope, hit count, snippet, and confidence breakdown.
    """
    raw_text, scope = load_paper_text(row, data_root)
    doc = parse_document(row["title"] or "", row["abstract"] or "", raw_text, scope)

    if profile_override:
        if profile_override not in PROFILES:
            raise ValueError(f"Unknown profile '{profile_override}'. Available: {sorted(PROFILES)}")
        profile = PROFILES[profile_override]
        routing_reason = f"explicit_override:{profile_override}"
    else:
        profile = route_profile(
            row["domain_tag"],
            row["journal_group"],
            row["journal"],
            row["title"],
            row["abstract"],
        )
        routing_reason = f"auto_routed:{profile.profile_id}"

    snippets: dict[str, str] = {}

    methods_scored, _, methods_trace = _score_rules(doc, profile.method_rules, max_tags=4, collect_trace=explain)
    if methods_scored:
        method_primary = methods_scored[0][0]
        method_tags = [m[0] for m in methods_scored]
        if methods_scored[0][2]:
            snippets["method"] = methods_scored[0][2]
    else:
        method_primary = profile.default_method
        method_tags = [profile.default_method]

    val_tier, val_label, val_ev, val_snip, val_trace = _detect_validation(doc, profile, method_primary)
    if val_snip:
        snippets["validation"] = val_snip

    outcomes_scored, _, outcomes_trace = _score_rules(doc, profile.outcome_rules, max_tags=3, collect_trace=explain)
    primary_outcome = " + ".join(x[0] for x in outcomes_scored[:2]) if outcomes_scored else profile.default_outcome
    if outcomes_scored and outcomes_scored[0][2]:
        snippets["outcome"] = outcomes_scored[0][2]

    theory_scored, _, theory_trace = _score_rules(doc, profile.theory_rules, max_tags=2, collect_trace=explain)
    theoretical_lens = " + ".join(x[0] for x in theory_scored) if theory_scored else "Not Explicitly Anchored"

    design_scored, _, design_trace = _score_rules(doc, profile.design_rules, max_tags=2, collect_trace=explain)
    causal_or_design = " + ".join(x[0] for x in design_scored) if design_scored else "Descriptive / Unspecified"

    rigor_scored, _, rigor_trace = _score_rules(doc, profile.rigor_rules, max_tags=2, collect_trace=explain)
    sensitivity_rigor = " + ".join(x[0] for x in rigor_scored) if rigor_scored else (
        "Not Detected in Fulltext" if scope == "fulltext" else "Unobserved (Abstract/Metadata Only)"
    )

    os_tier, code_flag, code_urls, os_snip = _detect_open_science(doc)
    if os_snip:
        snippets["open_science"] = os_snip

    ethics_flag = 1 if ETHICS_IRB_RE.search(doc.body_no_refs) else 0

    lim_scored, _, lim_trace = _score_rules(doc, profile.limitation_rules, max_tags=6, collect_trace=explain)
    limitations = [x[0] for x in lim_scored]
    if lim_scored and lim_scored[0][2]:
        snippets["limitations"] = lim_scored[0][2]

    claim_cal = _detect_claim_calibration(doc)

    # Confidence reflects both evidence depth (fulltext vs abstract vs metadata) and rule hit coverage
    scope_base = {"fulltext": 0.72, "abstract": 0.45, "metadata": 0.22}[scope]
    conf_components = {
        "scope_base": scope_base,
        "method_hit_bonus": 0.10 if methods_scored else 0.0,
        "validation_tier_bonus": 0.08 if val_tier > 0 else 0.0,
        "outcome_hit_bonus": 0.05 if outcomes_scored else 0.0,
        "limitation_hit_bonus": 0.05 if limitations else 0.0,
    }
    confidence = round(min(0.99, sum(conf_components.values())), 3)

    domain_metrics = {
        "fulltext_chars": int(row["fulltext_chars"] or 0),
        "has_abstract": bool((row["abstract"] or "").strip()),
        "cited_by_count": int(row["cited_by_count"] or 0),
        "year": row["year"],
        "method_hit_count": len(methods_scored),
        "limitation_count": len(limitations),
    }

    trace_obj: dict[str, Any] | None = None
    if explain:
        trace_obj = {
            "paper_id": row["paper_id"],
            "title": row["title"] or "",
            "routing": {
                "profile_id": profile.profile_id,
                "display_name": profile.display_name,
                "reason": routing_reason,
                "domain_tag": row["domain_tag"],
                "journal_group": row["journal_group"],
                "journal": row["journal"],
            },
            "document_sections": {
                "evidence_scope": scope,
                "body_no_refs_chars": len(doc.body_no_refs),
                "own_method_chars": len(doc.own_method_text),
                "results_chars": len(doc.results_text),
                "limitations_chars": len(doc.limitations_text),
                "availability_chars": len(doc.availability_text),
            },
            "rules_matched": {
                "methods": methods_trace,
                "validation": val_trace,
                "outcomes": outcomes_trace,
                "theory": theory_trace,
                "design": design_trace,
                "rigor": rigor_trace,
                "limitations": lim_trace,
                "open_science": {
                    "tier": os_tier,
                    "code_repo_detected": code_flag,
                    "code_urls": code_urls,
                    "snippet": os_snip,
                },
                "ethics_irb_detected": ethics_flag,
                "claim_calibration": claim_cal,
            },
            "confidence_breakdown": {
                **conf_components,
                "final_confidence": confidence,
            },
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
        trace=trace_obj,
    )


def derive_default_dimensions(res: AnalysisResult) -> list[tuple[str, str, float, float, str]]:
    """Derive 6 standardized multi-dimensional quality/rigor scores (0..5) from an AnalysisResult.

    Dimensions stored in ``paper_dimensions`` (framework_id='paperlens_6d') enable cross-domain
    radar-chart visualization while letting users upsert custom frameworks (e.g., 12D rubrics).
    """
    val_score = round(min(5.0, float(res.validation_tier) * 1.25), 2)
    open_score = (
        5.0 if res.code_repo_detected else (
            3.0 if "Supplement" in res.open_science_tier else (
                2.0 if "Upon Request" in res.open_science_tier else (1.0 if res.evidence_scope == "fulltext" else 0.5)
            )
        )
    )
    rigor_score = (
        4.5 if "+" in res.sensitivity_rigor else (
            3.5 if not res.sensitivity_rigor.startswith(("Not Detected", "Unobserved")) else 1.0
        )
    )
    theory_score = (
        4.5 if "+" in res.theoretical_lens else (
            3.5 if res.theoretical_lens != "Not Explicitly Anchored" else 1.2
        )
    )
    design_score = (
        4.5 if "+" in res.causal_or_design else (
            3.5 if res.causal_or_design != "Descriptive / Unspecified" else 1.5
        )
    )
    cal_map = {
        "Cautious / Conditional": 4.5,
        "Mixed (Strong Claim with Qualifiers)": 3.5,
        "Moderate / Applied": 3.0,
        "Strong / Prescriptive": 2.0,
    }
    trans_score = round(min(5.0, cal_map.get(res.claim_calibration, 3.0) + min(1.0, len(res.limitations) * 0.35)), 2)

    return [
        ("empirical_validation", "Empirical Validation", val_score, 5.0, f"Validation tier L{res.validation_tier}"),
        ("open_reproducibility", "Open Science & Code", open_score, 5.0, res.open_science_tier),
        ("methodological_rigor", "Sensitivity & Rigor", rigor_score, 5.0, res.sensitivity_rigor),
        ("theoretical_anchoring", "Theoretical Anchoring", theory_score, 5.0, res.theoretical_lens),
        ("causal_study_design", "Study / Causal Design", design_score, 5.0, res.causal_or_design),
        ("transparency_calibration", "Transparency & Calibration", trans_score, 5.0, f"{res.claim_calibration}; {len(res.limitations)} limitations"),
    ]


def explain_paper(
    conn: sqlite3.Connection,
    db_path: Path,
    paper_id: str,
    *,
    profile_override: str | None = None,
) -> dict[str, Any]:
    """Run explainable provenance trace for a single paper_id (exact match or substring)."""
    row = conn.execute("SELECT * FROM papers WHERE paper_id = ?", (paper_id,)).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT * FROM papers WHERE paper_id LIKE ? OR lower(doi) = lower(?) LIMIT 1",
            (f"%{paper_id}%", paper_id),
        ).fetchone()
    if row is None:
        raise ValueError(f"Paper not found in database: {paper_id}")
    data_root = infer_data_root(db_path)
    res = analyze_paper(row, data_root, profile_override=profile_override, explain=True)
    return res.trace or {}


def render_explain_markdown(trace: dict[str, Any]) -> str:
    """Format a paper provenance trace dictionary as human-readable Markdown."""
    rt = trace.get("routing", {})
    sec = trace.get("document_sections", {})
    rm = trace.get("rules_matched", {})
    cb = trace.get("confidence_breakdown", {})

    lines = [
        f"# PaperLens Rule Provenance Trace (`--explain`)",
        "",
        f"- **Paper ID**: `{trace.get('paper_id')}`",
        f"- **Title**: {trace.get('title')}",
        f"- **Profile**: `{rt.get('profile_id')}` ({rt.get('display_name')}) · reason: `{rt.get('reason')}`",
        f"- **Evidence Scope**: `{sec.get('evidence_scope')}` (body: {sec.get('body_no_refs_chars', 0):,} chars | methods: {sec.get('own_method_chars', 0):,} | results: {sec.get('results_chars', 0):,} | limitations: {sec.get('limitations_chars', 0):,})",
        f"- **Confidence**: **{cb.get('final_confidence', 0)}** = base({cb.get('scope_base', 0)}) + method({cb.get('method_hit_bonus', 0)}) + validation({cb.get('validation_tier_bonus', 0)}) + outcome({cb.get('outcome_hit_bonus', 0)}) + limitations({cb.get('limitation_hit_bonus', 0)})",
        "",
        "## Matched Rules by Dimension",
        "",
    ]
    for group in ("methods", "outcomes", "theory", "design", "rigor", "limitations"):
        hits = rm.get(group) or []
        lines.append(f"### {group.title()}")
        if not hits:
            lines.append("- *(no rules matched — fallback applied)*")
        else:
            for h in hits:
                lines.append(
                    f"- **{h['label']}** (scope=`{h['scope']}`, hits={h['hits']}, score={h['score']})  \n"
                    f"  - Pattern: `{h['pattern'][:120]}`  \n"
                    f"  - Snippet: {h.get('snippet') or h.get('first_match') or '—'}"
                )
        lines.append("")

    val = rm.get("validation") or {}
    lines += [
        "### Validation Ladder",
        f"- **Tier L{val.get('tier', 0)}** ({val.get('label', val.get('reason', 'fallback'))}) · scope=`{val.get('scope')}`",
        f"  - Pattern: `{str(val.get('pattern') or 'none')[:140]}`",
        f"  - Snippet: {val.get('snippet') or val.get('matched_text') or '—'}",
        "",
        "### Open Science, Ethics & Claim Calibration",
        f"- **Open Science**: {(rm.get('open_science') or {}).get('tier')} | Code URLs: {(rm.get('open_science') or {}).get('code_urls') or []}",
        f"- **Ethics/IRB Detected**: `{rm.get('ethics_irb_detected')}` | **Claim Calibration**: `{rm.get('claim_calibration')}`",
    ]
    return "\n".join(lines) + "\n"


def run_batch_analysis(
    conn: sqlite3.Connection,
    db_path: Path,
    *,
    profile_override: str | None = None,
    domain_filter: str | None = None,
    limit: int | None = None,
    rebuild_fts: bool = True,
    fts_tokenizer: str | None = None,
    include_fulltext_in_fts: bool = True,
    max_fulltext_chars: int = 0,
) -> dict[str, Any]:
    """Run multi-domain analysis across the DB and store results in `paper_analyses`."""
    t0 = time.perf_counter()
    ensure_schema(conn, with_fts=rebuild_fts, fts_tokenizer=fts_tokenizer)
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
    auto_snapshots_to_write: list[tuple[Any, ...]] = []
    dims_to_write: list[tuple[Any, ...]] = []

    for row in rows:
        res = analyze_paper(row, data_root, profile_override=profile_override)
        # Preserve raw automated fields before applying manual overrides so historical cutoff backtests stay invariant
        raw_auto = (
            res.paper_id,
            res.profile_id,
            res.method_primary,
            res.validation_tier,
            res.validation_label,
            res.primary_outcome,
            res.claim_calibration,
        )
        # Apply manual overrides (manual > auto)
        ov = overrides.get(res.paper_id)
        source_layer = res.source_layer
        if ov:
            source_layer = "manual_override"
            auto_snapshots_to_write.append(raw_auto)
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
        for dim_key, dim_label, sc, max_sc, rat in derive_default_dimensions(res):
            dims_to_write.append(
                (res.paper_id, "paperlens_6d", dim_key, dim_label, sc, max_sc, rat, source_layer, res.analyzed_at)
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

    if auto_snapshots_to_write and has_table(conn, "paper_analysis_auto_values"):
        conn.executemany(
            """INSERT OR REPLACE INTO paper_analysis_auto_values (
                   paper_id, profile_id, method_primary, validation_tier,
                   validation_label, primary_outcome, claim_calibration
               ) VALUES (?,?,?,?,?,?,?)""",
            auto_snapshots_to_write,
        )

    # Populate paperlens_6d multi-dimension scores non-destructively (preserving manual_override / custom frameworks)
    if dims_to_write:
        conn.executemany(
            """INSERT INTO paper_dimensions (
                   paper_id, framework_id, dim_key, dim_label, score, max_score, rationale, source_layer, updated_at
               ) VALUES (?,?,?,?,?,?,?,?,?)
               ON CONFLICT(paper_id, framework_id, dim_key) DO UPDATE SET
                   dim_label = excluded.dim_label,
                   score = excluded.score,
                   max_score = excluded.max_score,
                   rationale = excluded.rationale,
                   source_layer = excluded.source_layer,
                   updated_at = excluded.updated_at
               WHERE paper_dimensions.source_layer != 'manual'""",
            dims_to_write,
        )

    fts_fulltext_indexed = 0
    if rebuild_fts:
        fts_res = rebuild_fts_index(
            conn,
            db_path=db_path,
            fts_tokenizer=fts_tokenizer,
            include_fulltext=include_fulltext_in_fts,
            max_fulltext_chars=max_fulltext_chars,
            return_details=True,
        )
        fts_fulltext_indexed = int(fts_res.get("fulltext_indexed", 0))

    # Populate compact L3 structural motif postings table for fast 100k-500k+ cross-disciplinary discovery
    from .motifs import rebuild_discovery_motifs
    motif_stats = rebuild_discovery_motifs(conn)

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
        "fts_fulltext_indexed": fts_fulltext_indexed,
        "discovery_motif_postings": motif_stats.get("motif_postings", 0),
    }


def rebuild_fts_index(
    conn: sqlite3.Connection,
    *,
    db_path: str | Path | None = None,
    fts_tokenizer: str | None = None,
    include_fulltext: bool = True,
    max_fulltext_chars: int = 0,
    return_details: bool = False,
) -> int | dict[str, int]:
    """Rebuild the SQLite FTS5 index joining papers + analyses + cleaned full-text bodies.

    When `include_fulltext=True` and `db_path` (or connection database path) is available,
    cached full-text bodies (`fulltext_path`) are stripped of references and indexed in full
    into `papers_fts.fulltext_body` so phrases anywhere in the paper body are searchable.
    Pass `max_fulltext_chars > 0` to optionally cap per-paper indexed length (0 = unlimited).
    """
    ensure_schema(conn, with_fts=True, fts_tokenizer=fts_tokenizer)
    conn.execute("DELETE FROM papers_fts")
    has_legacy = has_table(conn, "distillations")
    has_v2 = has_table(conn, "paper_analyses")

    resolved_db: Path | None = Path(db_path) if db_path else None
    if resolved_db is None:
        try:
            db_list = conn.execute("PRAGMA database_list").fetchall()
            for r in db_list:
                if r["name"] == "main" and r["file"]:
                    resolved_db = Path(r["file"])
                    break
        except Exception:
            resolved_db = None
    data_root = infer_data_root(resolved_db) if resolved_db is not None else None

    if has_v2 and has_legacy:
        select_sql = """
            SELECT
                p.paper_id,
                COALESCE(p.title, '') AS title,
                COALESCE(p.abstract, '') AS abstract,
                COALESCE(p.journal, '') AS journal,
                COALESCE(p.journal_group, '') AS journal_group,
                COALESCE(p.domain_tag, '') AS domain_tag,
                COALESCE(p.subtopic_tag, '') AS subtopic_tag,
                COALESCE(pa.method_primary, '') || ' ' || COALESCE(pa.method_tags_json, '') || ' ' || COALESCE(d.method_family, '') AS method_tags,
                COALESCE(d.core_contribution, '') || ' ' || COALESCE(pa.primary_outcome, '') AS core_contribution,
                p.fulltext_path,
                p.fulltext_source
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
        select_sql = """
            SELECT
                p.paper_id,
                COALESCE(p.title, '') AS title,
                COALESCE(p.abstract, '') AS abstract,
                COALESCE(p.journal, '') AS journal,
                COALESCE(p.journal_group, '') AS journal_group,
                COALESCE(p.domain_tag, '') AS domain_tag,
                COALESCE(p.subtopic_tag, '') AS subtopic_tag,
                COALESCE(pa.method_primary, '') || ' ' || COALESCE(pa.method_tags_json, '') AS method_tags,
                COALESCE(pa.primary_outcome, '') AS core_contribution,
                p.fulltext_path,
                p.fulltext_source
            FROM papers p
            LEFT JOIN (
                SELECT paper_id,
                       GROUP_CONCAT(method_primary, ' ') AS method_primary,
                       GROUP_CONCAT(method_tags_json, ' ') AS method_tags_json,
                       GROUP_CONCAT(primary_outcome, ' ') AS primary_outcome
                FROM paper_analyses
                GROUP BY paper_id
            ) pa ON p.paper_id = pa.paper_id
        """
    else:
        select_sql = """
            SELECT
                p.paper_id,
                COALESCE(p.title, '') AS title,
                COALESCE(p.abstract, '') AS abstract,
                COALESCE(p.journal, '') AS journal,
                COALESCE(p.journal_group, '') AS journal_group,
                COALESCE(p.domain_tag, '') AS domain_tag,
                COALESCE(p.subtopic_tag, '') AS subtopic_tag,
                '' AS method_tags,
                '' AS core_contribution,
                p.fulltext_path,
                p.fulltext_source
            FROM papers p
        """

    insert_sql = """
        INSERT INTO papers_fts (
            paper_id, title, abstract, journal, journal_group,
            domain_tag, subtopic_tag, method_tags, core_contribution, fulltext_body
        ) VALUES (?,?,?,?,?,?,?,?,?,?)
    """
    batch: list[tuple[str, ...]] = []
    fulltext_indexed = 0
    for r in conn.execute(select_sql):
        ft_body = ""
        if include_fulltext and data_root is not None and r["fulltext_path"] and (r["fulltext_source"] or "none") != "none":
            ft_p = Path(r["fulltext_path"])
            if not ft_p.is_absolute():
                ft_p = data_root / ft_p
            if ft_p.is_file():
                try:
                    raw_ft = ft_p.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    raw_ft = ""
                if raw_ft.strip():
                    cleaned = strip_references(raw_ft)
                    cleaned = re.sub(r"\s+", " ", cleaned).strip()
                    if cleaned:
                        ft_body = cleaned[:max_fulltext_chars] if max_fulltext_chars and max_fulltext_chars > 0 else cleaned
                        fulltext_indexed += 1
        batch.append(
            (
                r["paper_id"],
                r["title"],
                r["abstract"],
                r["journal"],
                r["journal_group"],
                r["domain_tag"],
                r["subtopic_tag"],
                r["method_tags"],
                r["core_contribution"],
                ft_body,
            )
        )
        if len(batch) >= 250:
            conn.executemany(insert_sql, batch)
            batch.clear()
    if batch:
        conn.executemany(insert_sql, batch)

    count = int(conn.execute("SELECT COUNT(*) FROM papers_fts").fetchone()[0])
    if return_details:
        return {"indexed_rows": count, "fulltext_indexed": fulltext_indexed}
    return count
