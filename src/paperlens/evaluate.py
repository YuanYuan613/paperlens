"""Gold-standard evaluation harness for scientific validation of PaperLens labels.

Evaluates automated predictions (`paper_analyses`) against a human-curated JSONL
or CSV gold set, reporting:
  - Profile routing Accuracy, Macro-F1, Cohen's kappa
  - Validation tier Accuracy, Linearly Weighted Ordinal kappa, MAE, within-1 accuracy
  - Code-repository detection Precision, Recall, F1, Cohen's kappa
  - Method-family exact match & tag-recall
  - Per-error diagnostic audit list for iterative rubric refinement
"""
from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path
from typing import Any

from .analyzer import analyze_paper
from .schema import infer_data_root, now_iso
from .stats import classification_metrics, cohens_kappa, weighted_ordinal_kappa


def load_gold_set(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path).resolve()
    if p.suffix.lower() == ".jsonl":
        items = []
        for line in p.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line:
                items.append(json.loads(line))
        return items
    if p.suffix.lower() == ".json":
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, list) else data.get("items", [])
    if p.suffix.lower() == ".csv":
        with p.open("r", encoding="utf-8-sig", newline="") as f:
            return [dict(r) for r in csv.DictReader(f)]
    raise ValueError(f"Unsupported gold set format: {p.suffix} (use .jsonl, .json, or .csv)")


def evaluate_against_gold(
    conn: sqlite3.Connection,
    db_path: Path,
    gold_path: str | Path,
) -> dict[str, Any]:
    gold_items = load_gold_set(gold_path)
    data_root = infer_data_root(db_path)

    prof_true: list[str] = []
    prof_pred: list[str] = []
    tier_true: list[int] = []
    tier_pred: list[int] = []
    code_true: list[int] = []
    code_pred: list[int] = []
    method_exact = 0
    method_in_tags = 0
    method_total = 0
    missing_ids: list[str] = []
    disagreements: list[dict[str, Any]] = []

    for g in gold_items:
        pid = g.get("paper_id")
        if not pid:
            continue
        row = conn.execute("SELECT * FROM papers WHERE paper_id = ?", (pid,)).fetchone()
        if row is None:
            missing_ids.append(pid)
            continue

        pred = analyze_paper(row, data_root)

        if g.get("profile_id"):
            gt = str(g["profile_id"]).strip()
            prof_true.append(gt)
            prof_pred.append(pred.profile_id)
            if gt != pred.profile_id:
                disagreements.append(
                    {
                        "paper_id": pid,
                        "field": "profile_id",
                        "gold": gt,
                        "pred": pred.profile_id,
                        "title": (row["title"] or "")[:90],
                    }
                )

        if g.get("validation_tier") not in (None, ""):
            gt_t = int(g["validation_tier"])
            tier_true.append(gt_t)
            tier_pred.append(int(pred.validation_tier))
            if gt_t != int(pred.validation_tier):
                disagreements.append(
                    {
                        "paper_id": pid,
                        "field": "validation_tier",
                        "gold": gt_t,
                        "pred": int(pred.validation_tier),
                        "title": (row["title"] or "")[:90],
                    }
                )

        if g.get("code_repo_detected") not in (None, ""):
            gt_c = int(g["code_repo_detected"])
            code_true.append(gt_c)
            code_pred.append(int(pred.code_repo_detected))
            if gt_c != int(pred.code_repo_detected):
                disagreements.append(
                    {
                        "paper_id": pid,
                        "field": "code_repo_detected",
                        "gold": gt_c,
                        "pred": int(pred.code_repo_detected),
                        "title": (row["title"] or "")[:90],
                    }
                )

        if g.get("method_primary"):
            gt_m = str(g["method_primary"]).strip()
            method_total += 1
            if gt_m.lower() == pred.method_primary.lower():
                method_exact += 1
                method_in_tags += 1
            elif any(gt_m.lower() == t.lower() for t in pred.method_tags):
                method_in_tags += 1
            else:
                disagreements.append(
                    {
                        "paper_id": pid,
                        "field": "method_primary",
                        "gold": gt_m,
                        "pred": pred.method_primary,
                        "title": (row["title"] or "")[:90],
                    }
                )

    tier_summary: dict[str, Any] = {"n": len(tier_true)}
    if tier_true:
        n_t = len(tier_true)
        exact = sum(1 for a, b in zip(tier_true, tier_pred) if a == b)
        within_1 = sum(1 for a, b in zip(tier_true, tier_pred) if abs(a - b) <= 1)
        mae = sum(abs(a - b) for a, b in zip(tier_true, tier_pred)) / n_t
        tier_summary.update(
            {
                "exact_accuracy": round(exact / n_t, 4),
                "within_1_accuracy": round(within_1 / n_t, 4),
                "mae": round(mae, 3),
                "weighted_kappa": weighted_ordinal_kappa(tier_true, tier_pred, max_level=4),
                "unweighted_kappa": cohens_kappa(tier_true, tier_pred),
            }
        )

    code_summary: dict[str, Any] = {"n": len(code_true)}
    if code_true:
        tp = sum(1 for a, b in zip(code_true, code_pred) if a == 1 and b == 1)
        fp = sum(1 for a, b in zip(code_true, code_pred) if a == 0 and b == 1)
        fn = sum(1 for a, b in zip(code_true, code_pred) if a == 1 and b == 0)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        code_summary.update(
            {
                "precision": round(prec, 4),
                "recall": round(rec, 4),
                "f1": round(f1, 4),
                "kappa": cohens_kappa(code_true, code_pred),
            }
        )

    return {
        "evaluated_at": now_iso(),
        "gold_path": str(Path(gold_path).resolve()),
        "gold_records": len(gold_items),
        "matched_in_db": len(gold_items) - len(missing_ids),
        "missing_ids": missing_ids,
        "profile_routing": classification_metrics(prof_true, prof_pred),
        "validation_tier": tier_summary,
        "code_repo_detection": code_summary,
        "method_matching": {
            "n": method_total,
            "exact_match_rate": round(method_exact / method_total, 4) if method_total else None,
            "top_k_tag_hit_rate": round(method_in_tags / method_total, 4) if method_total else None,
        },
        "disagreements": disagreements[:30],
    }


def render_evaluation_markdown(ev: dict[str, Any]) -> str:
    pr = ev["profile_routing"]
    vt = ev["validation_tier"]
    cd = ev["code_repo_detection"]
    mm = ev["method_matching"]

    lines = [
        "# PaperLens Automated vs. Gold-Standard Evaluation Report",
        "",
        f"- **Evaluated at**: `{ev['evaluated_at']}`",
        f"- **Gold records matched**: **{ev['matched_in_db']} / {ev['gold_records']}**",
        "",
        "## Summary Metrics",
        "",
        "| Task | N | Accuracy / Precision | Macro-F1 / Recall | Agreement (κ) | Extra |",
        "|---|---:|---:|---:|---:|---|",
        f"| Domain Profile Routing | {pr['n']} | Acc = {pr['accuracy']} | Macro-F1 = {pr['macro_f1']} | κ = {pr['kappa']} | — |",
    ]
    if vt.get("n"):
        lines.append(
            f"| Validation Tier (L0–L4) | {vt['n']} | Exact = {vt['exact_accuracy']} | Within-1 = {vt['within_1_accuracy']} | Weighted κ = {vt['weighted_kappa']} | MAE = {vt['mae']} |"
        )
    if cd.get("n"):
        lines.append(
            f"| Public Code Repo Detection | {cd['n']} | Prec = {cd['precision']} | Rec = {cd['recall']} | κ = {cd['kappa']} | F1 = {cd['f1']} |"
        )
    if mm.get("n"):
        lines.append(
            f"| Primary Method Classification | {mm['n']} | Exact = {mm['exact_match_rate']} | Tag-Recall = {mm['top_k_tag_hit_rate']} | — | — |"
        )

    if ev["disagreements"]:
        lines += [
            "",
            "## Diagnostic Disagreements (for Rubric Calibration)",
            "",
            "| Paper ID | Field | Gold | Predicted | Title |",
            "|---|---|---|---|---|",
        ]
        for d in ev["disagreements"]:
            lines.append(
                f"| `{d['paper_id']}` | `{d['field']}` | `{d['gold']}` | `{d['pred']}` | {d['title']} |"
            )

    return "\n".join(lines) + "\n"
