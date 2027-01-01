# PaperLens

[![CI](https://github.com/YuanYuan613/paperlens/actions/workflows/ci.yml/badge.svg)](https://github.com/YuanYuan613/paperlens/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Dependencies: Zero](https://img.shields.io/badge/dependencies-zero%20stdlib%20only-brightgreen.svg)](#quick-start-zero-dependencies-python-310)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)

**A zero-dependency scientific research toolkit for multi-domain literature distillation, statistical venue benchmarking, PRISMA evidence synthesis, gold-standard validation, and offline interactive corpus exploration.**

[English](./README.md) · [中文说明](./README_ZH.md) · [中文完整使用指南](./docs/USER_GUIDE_ZH.md) · [Methodology & Statistical Spec](./docs/METHODOLOGY.md) · [Citation (`CITATION.cff`)](./CITATION.cff)

---

## Offline Interactive Research Observatory Preview

Generate a single-file, zero-CDN HTML observatory in English (`--lang en`) or Chinese (`--lang zh`) with **5 inline SVG charts** (including a multi-dimension rigor **radar chart** backed by `paper_dimensions`), Wilson 95% CI venue baselines, live faceted search, and 1-click BibTeX/CSV export:

![PaperLens English Research Observatory](./docs/assets/dashboard_en.png)

![PaperLens Multi-Dimension Rigor Radar Chart](./docs/assets/radar_en.png)

<details>
<summary>View Chinese Observatory & Radar Preview (查看全中文交互看板与多维雷达图预览)</summary>

![PaperLens Chinese Research Observatory](./docs/assets/dashboard_zh.png)

![PaperLens Chinese Multi-Dimension Radar Chart](./docs/assets/radar_zh.png)

</details>

---

## Why PaperLens?

Most literature tools stop at PDF storage or send unpublished drafts to external LLMs that critique manuscripts against idealized, venue-blind expectations. **PaperLens** takes a **data-grounded, reproducible scientific approach** using only the Python standard library (`sqlite3` + FTS5):

- **Venue-grounded manuscript benchmarking**: Measure how real accepted papers in a target journal actually validate models, share code, and frame limitations — reported with **Wilson 95% confidence intervals** rather than arbitrary opinions.
- **Pluggable multi-domain ladders**: Separate domain-specific validation tiers (`L0–L4`) across 5 disciplines (`safety_evacuation`, `ai_cs_systems`, `math_stat_numerical`, `philosophy_ethics`, `interdisciplinary_science`) so *SIAM*, *NeurIPS*, *Safety Science*, and *Bioethics* papers are never forced into one rubric.
- **Section-aware, traceable extraction**: Truncates `References`, isolates `Methods / Results / Limitations / Availability`, and attaches verifiable evidence snippets and confidence scores to every label.
- **Non-destructive provenance (`manual > auto`)**: Never mutates legacy/curated tables; supports CLI `manual_overrides` and full run audit trails (`analysis_runs`).
- **Publication-grade scientific workflow**: Built-in **h-index / g-index**, **Shannon entropy ($H'$) & Pielou's evenness ($J'$)**, **two-proportion $z$-test + exact two-sided Fisher's exact test**, **Cohen's $\kappa$ / weighted ordinal $\kappa_w$** (linear & quadratic), **`--explain` rule provenance**, generic **`paper_dimensions` multi-dimension scoring + radar chart**, **BibTeX / RIS / PRISMA Evidence Matrix** exporters, and a **zero-CDN bilingual offline HTML Research Observatory**.

---

## Feature Overview (v0.4.0)

| Command | Scientific Capability |
|---|---|
| `paperlens ingest` | Zero-dependency **OpenAlex API**, **Crossref Works API**, & local **BibTeX (`.bib`) / RIS (`.ris`) / CSV / JSON / JSONL** deduplicating corpus builder (`--analyze` ready) |
| `paperlens analyze` | Non-destructive section-aware multi-domain distillation (IMRaD & Nature-aware, negation-guarded validation ladder, optional `--profiles-config custom.json`), automatic **6D `paper_dimensions` scoring**, & SQLite FTS5 index |
| `paperlens explain` | **Rule provenance mode (`--explain`)**: trace exact matched regex rules, section scopes, snippets, and confidence breakdown for any paper |
| `paperlens score-dimension` | Store custom multi-dimension rubric scores (e.g., 6D/12D review frameworks) into `paper_dimensions` with `manual > auto` precedence |
| `paperlens search` | Weighted SQLite FTS5 **BM25** search + faceted filtering (profile, venue, year, tier, fulltext, open-code) |
| `paperlens report` | Cross-domain analytics with **Wilson 95% CI**, **h/g-index**, **median/IQR**, **Shannon $H'$ / Pielou's $J'$**, **two-proportion $z$-test + Fisher exact test** |
| `paperlens benchmark` | Pure-Python **TF-IDF cosine** comparator matching + venue tolerance baselines + pre-submission desk checks |
| `paperlens cite` | Export filtered subsets directly to **BibTeX (`.bib`)**, **RIS (`.ris`)**, **CSV**, or **PRISMA Evidence Synthesis Matrix (`.md`)** |
| `paperlens evaluate` | Gold-standard validation harness computing **Accuracy, Macro-F1, Cohen's $\kappa$, Linear/Quadratic Weighted Ordinal $\kappa_w$, MAE** & error audit |
| `paperlens dashboard` | Bilingual (**`--lang en|zh`**) single-file, **zero-CDN offline HTML Research Observatory** with **5 inline SVG charts** (including multi-dimension radar), live sorting/filtering, and 1-click BibTeX & CSV export |
| `paperlens override` | Record human expert adjudications (`manual > auto` precedence across re-runs) |
| `paperlens doctor` | Database integrity, foreign-key, fulltext path, duplicate DOI, and `paper_dimensions` coverage diagnostics |
| `paperlens make-sample` | Generate a copyright- and privacy-safe, metadata-only SQLite sample (supports `--pin-gold`) for reproducible sharing |

---

## Quick Start (Zero Dependencies, Python 3.10+)

```bash
git clone https://github.com/YuanYuan613/paperlens.git
cd paperlens
pip install -e .
```

Try every scientific workflow immediately on the bundled 150-paper public demo corpus (`data/sample_db.sqlite`, 1.2 MB, metadata-only):

```bash
# 1. Verify database integrity
paperlens doctor --db data/sample_db.sqlite

# 2. Hybrid BM25 + faceted search
paperlens search --db data/sample_db.sqlite "evacuation" --profile safety_evacuation --limit 5

# 3. Statistical corpus report (Wilson 95% CI, h/g-index, z-test trend p-values)
paperlens report --db data/sample_db.sqlite --out-dir outputs --prefix demo_report

# 4. Validate automated labels against the bundled 25-paper multi-domain gold set
paperlens evaluate --db data/sample_db.sqlite --gold data/gold_sample.jsonl

# 5. Export a PRISMA Evidence Synthesis Matrix & BibTeX bibliography
paperlens cite --db data/sample_db.sqlite --profile safety_evacuation --format matrix -o outputs/evidence_matrix.md
paperlens cite --db data/sample_db.sqlite --profile safety_evacuation --format bib -o outputs/refs.bib

# 6. Build a standalone offline HTML interactive observatory (English or Chinese)
paperlens dashboard --db data/sample_db.sqlite --lang en -o outputs/observatory.html
paperlens dashboard --db data/sample_db.sqlite --lang zh -o outputs/observatory_zh.html

# 7. Trace exact matched regex rules & confidence for any paper (--explain)
paperlens explain --db data/sample_db.sqlite "doi:10.1016/j.ssci.2019.01.008"

# 8. Or build your own corpus from scratch via OpenAlex, Crossref, BibTeX, RIS, or CSV
paperlens ingest --db my_corpus.sqlite --openalex "hospital evacuation" --year-min 2020 --max-records 100 --analyze
paperlens ingest --db my_corpus.sqlite --crossref "hospital evacuation" --year-min 2020 --max-records 50 --analyze
paperlens ingest --db my_corpus.sqlite --file my_zotero_export.ris --analyze
```

---

## Gold-Standard Validation Snapshot (25-Paper Multi-Domain Benchmark)

Running `paperlens evaluate --db data/sample_db.sqlite --gold data/gold_sample.jsonl` on abstract-only metadata (see [`examples/sample_gold_evaluation.md`](./examples/sample_gold_evaluation.md)):

| Evaluation Task | N | Accuracy / Precision | Macro-F1 / Within-1 | Agreement ($\kappa$) |
|---|---:|---:|---:|---:|
| Domain Profile Routing | 25 | **0.960** | Macro-F1 = **0.960** | $\kappa = \mathbf{0.950}$ |
| Public Code Repo Detection | 25 | Prec = **1.000** | Rec = **1.000** | $\kappa = \mathbf{1.000}$ |
| Validation Tier (`L0–L4`, abstract-only) | 25 | Exact = **0.760** | Within-$\pm 1$ = **0.800** | Weighted $\kappa_w = \mathbf{0.651}$ (MAE = 0.56) |
| Primary Method Classification | 9 | Exact = **0.778** | Tag-Recall = **0.889** | — |

*(Scope & boundary notes: (1) `data/gold_sample.jsonl` ($n=25$, 5 papers per profile) is a small regression/demo benchmark and does not represent population-level generalization accuracy across disciplines; abstract-only validation extraction is intentionally conservative. (2) SQLite FTS5 uses the `porter unicode61` tokenizer optimized for English/space-delimited text and does not automatically segment CJK characters — for Chinese corpora, include English titles/abstracts or plan a trigram tokenizer.)*

---

## Architecture

```text
paperlens/
├── CITATION.cff                    # Machine-readable academic citation metadata
├── docs/
│   ├── METHODOLOGY.md              # Formal statistical estimators & validation ladder spec
│   ├── USER_GUIDE_ZH.md            # Complete Chinese user guide & workflow handbook
│   └── ci_workflow_example.yml     # Ready-to-enable GitHub Actions CI template
├── data/
│   ├── sample_db.sqlite            # 150-paper public metadata demo DB (~1.2 MB, zero copyrighted files)
│   └── gold_sample.jsonl           # 25-paper multi-domain gold-standard evaluation set
├── examples/
│   ├── sample_observatory.html     # Standalone offline interactive HTML observatory (English)
│   ├── sample_observatory_zh.html  # Standalone offline interactive HTML observatory (Chinese)
│   ├── sample_corpus_report.md     # Example statistical analytics report
│   ├── sample_gold_evaluation.md   # Example gold-standard evaluation report
│   ├── sample_evidence_matrix.md   # Example PRISMA-style evidence synthesis matrix
│   └── sample_safety_refs.bib      # Example exported BibTeX file
├── src/paperlens/
│   ├── schema.py                   # Additive SQLite schema, provenance & FTS5 setup
│   ├── ingest.py                   # Zero-dependency OpenAlex API & BibTeX/CSV/JSON ingestor
│   ├── sections.py                 # Section-aware academic text decomposition (IMRaD & Nature)
│   ├── profiles.py                 # 5 pluggable domain profiles & deterministic router
│   ├── analyzer.py                 # Multi-domain distiller with manual override precedence
│   ├── stats.py                    # Wilson CI, two-proportion z-test, h/g-index, Shannon H', Cohen's κ
│   ├── retrieval.py                # SQLite FTS5 BM25 + pure-Python TF-IDF cosine matcher
│   ├── analytics.py                # Statistical venue baselines, shifts, co-occurrence & gaps
│   ├── benchmark.py                # Manuscript-vs-venue empirical benchmarker & desk checks
│   ├── exports.py                  # BibTeX, RIS & PRISMA Evidence Synthesis Matrix exporter
│   ├── evaluate.py                 # Gold-standard validation & disagreement audit harness
│   ├── dashboard.py                # Bilingual (en/zh) zero-CDN standalone HTML observatory builder
│   ├── maintenance.py              # `doctor`, CSV/JSON exporter & sanitized sample builder
│   └── cli.py                      # Unified `paperlens` CLI
└── tests/
    └── test_paperlens.py           # Automated unittest suite
```

---

## Citation

If PaperLens assists your literature synthesis, bibliometric study, or manuscript preparation, please click **"Cite this repository"** on GitHub or cite:

```bibtex
@software{yuan2027paperlens,
  author = {Yuan},
  title = {{PaperLens}: Zero-Dependency Multi-Domain Academic Paper Analyzer and Empirical Venue Benchmarker},
  version = {0.4.0},
  year = {2027},
  url = {https://github.com/YuanYuan613/paperlens}
}
```

## Author & License

Created and maintained by **Yuan** ([@YuanYuan613](https://github.com/YuanYuan613)).  
Released under the [MIT License](./LICENSE).
