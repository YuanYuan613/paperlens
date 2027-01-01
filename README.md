# PaperLens

[![CI](https://github.com/YuanYuan613/paperlens/actions/workflows/ci.yml/badge.svg)](https://github.com/YuanYuan613/paperlens/actions/workflows/ci.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25868626.svg)](https://doi.org/10.5281/zenodo.25868626)
[![PyPI version](https://img.shields.io/pypi/v/paperlens.svg)](https://pypi.org/project/paperlens/)
[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/YuanYuan613/paperlens/blob/main/notebooks/PaperLens_Quickstart_Colab.ipynb)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Dependencies: Zero](https://img.shields.io/badge/dependencies-zero%20stdlib%20only-brightgreen.svg)](#quick-start-zero-dependencies-python-310)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)

**Turn your Zotero library and local PDFs into a searchable, analyzable, and traceable private research database — zero third-party dependencies, drag-and-drop local web studio (`paperlens serve`), unclipped PDF full-text FTS5 search (English + CJK), safe Zotero+PDF merging, PRISMA evidence synthesis, bibliometric statistics, and single-file offline HTML dashboards.**

[English](https://github.com/YuanYuan613/paperlens/blob/main/README.md) · [中文说明](https://github.com/YuanYuan613/paperlens/blob/main/README_ZH.md) · [Live Demo (EN)](https://yuanyuan613.github.io/paperlens/sample_observatory.html) · [在线演示看板 (中文)](https://yuanyuan613.github.io/paperlens/sample_observatory_zh.html) · [Run in Colab (No Terminal)](https://colab.research.google.com/github/YuanYuan613/paperlens/blob/main/notebooks/PaperLens_Quickstart_Colab.ipynb) · [中文完整使用指南](https://github.com/YuanYuan613/paperlens/blob/main/docs/USER_GUIDE_ZH.md) · [Methodology & Statistical Spec](https://github.com/YuanYuan613/paperlens/blob/main/docs/METHODOLOGY.md) · [Contributing Profiles](https://github.com/YuanYuan613/paperlens/blob/main/docs/CONTRIBUTING_PROFILES.md) · [Changelog](https://github.com/YuanYuan613/paperlens/blob/main/CHANGELOG.md)

---

## Live Interactive Research Observatory Demo

> **Try it directly in your browser (no installation required):**  
> **[Open English Research Observatory Live Demo](https://yuanyuan613.github.io/paperlens/sample_observatory.html)** | **[打开全中文交互式科研看板在线演示](https://yuanyuan613.github.io/paperlens/sample_observatory_zh.html)**

Generate a single-file, zero-CDN HTML observatory in English (`--lang en`) or Chinese (`--lang zh`) with **5 inline SVG charts** (including a multi-dimension rigor **radar chart** backed by `paper_dimensions`), Wilson 95% CI venue baselines, live faceted search, and 1-click BibTeX/CSV export:

![PaperLens English Research Observatory](https://raw.githubusercontent.com/YuanYuan613/paperlens/main/docs/assets/dashboard_en.png)

![PaperLens Multi-Dimension Rigor Radar Chart](https://raw.githubusercontent.com/YuanYuan613/paperlens/main/docs/assets/radar_en.png)

<details>
<summary>View Chinese Observatory & Radar Preview (查看全中文交互看板与多维雷达图预览)</summary>

![PaperLens Chinese Research Observatory](https://raw.githubusercontent.com/YuanYuan613/paperlens/main/docs/assets/dashboard_zh.png)

![PaperLens Chinese Multi-Dimension Radar Chart](https://raw.githubusercontent.com/YuanYuan613/paperlens/main/docs/assets/radar_zh.png)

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

## Feature Overview (v0.6.1)

- **NEW in v0.6.1 — Cross-Disciplinary L3 Discovery, 5-Level Gaps, Evidence-Chain Radar & Publication-Cutoff Backtesting (`paperlens discover` + Web Studio)**:
  - **L3 Structural Mechanism Matching (`motifs.py`)**: Connects problems across disciplines with near-zero surface vocabulary overlap (e.g., clinical evacuation ↔ blocking flowshop scheduling, OS aging scheduling, backpressure routing, CVaR tail-risk control) via 12 bilingual EN/ZH mathematical/mechanistic motifs and precomputed `discovery_motifs` postings.
  - **L4 Five-Level Epistemic Gap Grading & Polarity-Aware Guardrails (`F01–F08`)**: Grades gaps honestly (`Well-Studied`, `Early Exploration`, `Adjacent-Domain Precedent Only`, `Unobserved in Current Corpus`, `Insufficient Evidence to Judge`) distinguishing `L0–L2` leads from `L3/L4` validated precedents, and evaluates source-vs-target assumption conflicts with negation awareness, verified constraint alignments, and concrete adaptation/validation checklists.
  - **Evidence-Chain Self-Check & Publication-Cutoff Backtesting**: Surfaces non-accusatory claim-vs-evidence review clues (stratified by `fulltext` vs. `abstract` scope) and supports `--as-of-year 2020 --backtest` (CLI & Web Studio) using `year <= cutoff_year` snapshots with citations and post-hoc overrides excluded.
  - **Massive-Scale Bounded Memory**: SQL pushdown + dual-channel bounded shortlisting scales cleanly to 100k–500k+ SQLite libraries (~7 MB peak Python RAM on 200k-paper stress tests).
  - **Windows 1-Click Launcher**: Double-click `scripts/Launch_PaperLens_Studio.bat` (or drag any `.sqlite` DB onto it) to launch PaperLens Studio with zero CLI commands.

| Command | Scientific Capability |
|---|---|
| `paperlens serve` | **Zero-dependency local browser studio (`http.server`)**: drag & drop `.pdf` / `.ris` / `.bib` / `.csv` files, fetch OpenAlex, run 1-click analysis & full-text FTS5 indexing, inspect rule provenance (`explain`), and open/download offline dashboards — zero CLI barrier |
| `paperlens ingest` | Zero-dependency **OpenAlex API**, **Crossref Works API**, local **BibTeX (`.bib`) / RIS (`.ris`) / CSV / JSON / JSONL**, plus optional **local PDF folder (`--pdf-dir`)** with boilerplate-filtered metadata extraction and **smart Zotero/RIS + PDF merging** (matching DOI or normalized title backfills `fulltext_path` and missing metadata instead of dropping duplicates) |
| `paperlens analyze` | Non-destructive section-aware multi-domain distillation (5 built-in + 8 mainstream community JSON profiles in `examples/profiles/`: biomedicine, economics, materials, psychology/education, management/business, engineering/robotics, environment/climate, law/policy — **13 disciplines**), negation-guarded validation ladder, automatic **6D screening indicators (`paper_dimensions`)**, & **true full-text SQLite FTS5 indexing** (`papers_fts.fulltext_body`, references stripped; optional `--no-fulltext-index`) |
| `paperlens rebuild-fts` | Switch or rebuild SQLite FTS5 search index between `porter` (English) and `trigram` (**zero-dependency CJK / multilingual substring search**) including PDF full-text bodies without re-running analysis |
| `paperlens explain` | **Rule provenance mode (`--explain`)**: trace exact matched regex rules, section scopes, snippets, and confidence breakdown for any paper |
| `paperlens score-dimension` | Store custom multi-dimension rubric scores (e.g., 6D/12D review frameworks) into `paper_dimensions` with `manual > auto` precedence |
| `paperlens export-dimensions-template` / `import-dimensions` | **Team CSV scoring workflow**: export UTF-8 BOM spreadsheets for Excel/Notion/Feishu review (`--blank` supported) and batch-import human scores back as `source_layer='manual'` |
| `paperlens search` | Weighted SQLite FTS5 **BM25** search (with automatic CJK `trigram` + 1–2 char `LIKE` fallback) + faceted filtering (profile, venue, year, tier, fulltext, open-code) |
| `paperlens report` | Cross-domain analytics with **Wilson 95% CI**, **h/g-index**, **median/IQR**, **Shannon $H'$ / Pielou's $J'$**, **two-proportion $z$-test + Fisher exact test** |
| `paperlens benchmark` | Pure-Python **TF-IDF cosine** comparator matching + venue tolerance baselines + pre-submission desk checks |
| `paperlens cite` | Export filtered subsets directly to **BibTeX (`.bib`)**, **RIS (`.ris`)**, **CSV**, or **PRISMA Evidence Synthesis Matrix (`.md`)** |
| `paperlens evaluate` | Gold-standard validation harness computing **Accuracy, Macro-F1, Cohen's $\kappa$, Linear/Quadratic Weighted Ordinal $\kappa_w$, MAE** & error audit |
| `paperlens dashboard` | Bilingual (**`--lang en\|zh`**) single-file, **zero-CDN offline HTML Research Observatory** with **5 inline SVG charts** (including multi-dimension radar), live sorting/filtering, and 1-click BibTeX & CSV export |
| `paperlens override` | Record human expert adjudications (`manual > auto` precedence across re-runs) |
| `paperlens doctor` | Database integrity, foreign-key, fulltext path, duplicate DOI, and `paper_dimensions` coverage diagnostics |
| `paperlens make-sample` | Generate a copyright- and privacy-safe, metadata-only SQLite sample (supports `--pin-gold`) for reproducible sharing |

---

## Quick Start (Zero Dependencies, Python 3.10+)

```bash
pip install paperlens          # Zero-dependency core (Python 3.10+ stdlib + SQLite FTS5)
pip install "paperlens[pdf]"   # Optional: adds local PDF folder batch ingestion (pypdf>=4.0)
```

Or install directly from source (includes the bundled 150-paper public demo corpus `data/sample_db.sqlite`):

```bash
git clone https://github.com/YuanYuan613/paperlens.git
cd paperlens
pip install -e .
```

Try every scientific workflow immediately on the bundled 150-paper public demo corpus (`data/sample_db.sqlite`, ~2.1 MB, metadata-only):

```bash
# 0. Launch zero-dependency local web studio (drag & drop PDF / Zotero .ris / .bib in your browser!)
paperlens serve --db my_corpus.sqlite

# 1. Verify database integrity
paperlens doctor --db data/sample_db.sqlite

# 2. Hybrid BM25 + faceted search (searches titles, abstracts & indexed PDF bodies)
paperlens search --db data/sample_db.sqlite "reasoning" --profile ai_cs_systems --limit 5

# 3. Statistical corpus report (Wilson 95% CI, h/g-index, z-test + Fisher exact p-values)
paperlens report --db data/sample_db.sqlite --out-dir outputs --prefix demo_report

# 4. Validate automated labels against the bundled 25-paper multi-domain gold set
paperlens evaluate --db data/sample_db.sqlite --gold data/gold_sample.jsonl

# 5. Export a PRISMA Evidence Synthesis Matrix & BibTeX bibliography
paperlens cite --db data/sample_db.sqlite --profile ai_cs_systems --format matrix -o outputs/evidence_matrix.md
paperlens cite --db data/sample_db.sqlite --profile ai_cs_systems --format bib -o outputs/refs.bib

# 6. Build a standalone offline HTML interactive observatory (English or Chinese)
paperlens dashboard --db data/sample_db.sqlite --lang en -o outputs/observatory.html
paperlens dashboard --db data/sample_db.sqlite --lang zh -o outputs/observatory_zh.html

# 7. Trace exact matched regex rules & confidence for any paper (--explain)
paperlens explain --db data/sample_db.sqlite "doi:10.1038/s41586-025-09422-z"

# 8. Team multi-dimension scoring workflow (Excel / Notion / Feishu CSV round-trip)
paperlens export-dimensions-template --db data/sample_db.sqlite --framework paperlens_6d -o outputs/to_review.csv
paperlens import-dimensions --db data/sample_db.sqlite --file outputs/to_review.csv --framework paperlens_6d

# 9. Build your own corpus: Zotero RIS + local PDFs auto-merge on matching DOI or title!
paperlens ingest --db my_corpus.sqlite --file my_zotero_export.ris --fts-tokenizer trigram
paperlens ingest --db my_corpus.sqlite --pdf-dir ./my_pdfs/ --recursive --crossref-enrich --analyze
paperlens ingest --db my_corpus.sqlite --openalex "large language model reasoning" --year-min 2022 --max-records 100 --analyze

# 10. Use ready-made community discipline profiles (8 mainstream disciplines in examples/profiles/)
paperlens analyze --db my_corpus.sqlite --profiles-config examples/profiles/economics_causal.json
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

*(Scope, methodological honesty & screening framing: (1) Automated validation tiers (`L0–L4`) and 6D `paper_dimensions` scores are **traceable screening indicators** designed for rapid triage and human verification (`paperlens explain` + `manual > auto` overrides), not automated peer-review grades. (2) `data/gold_sample.jsonl` ($n=25$, 5 papers per core profile) is a small regression/demo benchmark where `domain_tag` / `journal_group` priors exist in the sample database; blind zero-prior routing on arbitrary untagged corpora is inherently harder and should be validated on a domain-specific gold set for formal bibliometric publications. (3) For English corpora, SQLite FTS5 defaults to `porter unicode61`; for Chinese / Japanese / Korean or multilingual corpora, pass `--fts-tokenizer trigram` to `ingest`, `analyze`, or `rebuild-fts` — zero third-party dependencies required on SQLite 3.34+, indexing titles, abstracts, and cleaned PDF full-text bodies.)*

---

## Architecture

```text
paperlens/
├── CHANGELOG.md                    # Release history (Keep a Changelog)
├── CITATION.cff                    # Machine-readable academic citation metadata
├── CONTRIBUTING.md                 # Developer & community contribution guide
├── SECURITY.md                     # Vulnerability disclosure & threat model
├── docs/
│   ├── METHODOLOGY.md              # Formal statistical estimators & validation ladder spec
│   ├── USER_GUIDE_ZH.md            # Complete Chinese user guide & workflow handbook
│   ├── CONTRIBUTING_PROFILES.md    # Guide to creating zero-code JSON discipline profiles
│   └── index.html                  # GitHub Pages interactive live demo landing page
├── data/
│   ├── sample_db.sqlite            # 150-paper public metadata demo DB (~2.1 MB, zero copyrighted files)
│   └── gold_sample.jsonl           # 25-paper multi-domain gold-standard evaluation set
├── examples/
│   ├── profiles/                   # Community discipline templates (biomedicine, economics, materials)
│   ├── sample_observatory.html     # Standalone offline interactive HTML observatory (English)
│   ├── sample_observatory_zh.html  # Standalone offline interactive HTML observatory (Chinese)
│   ├── sample_corpus_report.md     # Example statistical analytics report
│   ├── sample_gold_evaluation.md   # Example gold-standard evaluation report
│   ├── sample_evidence_matrix.md   # Example PRISMA-style evidence synthesis matrix
│   └── sample_safety_refs.bib      # Example exported BibTeX file
├── src/paperlens/
│   ├── schema.py                   # Additive SQLite schema, provenance & FTS5 (porter/trigram)
│   ├── ingest.py                   # OpenAlex, Crossref, BibTeX/RIS/CSV/JSON & local PDF dir ingestor
│   ├── sections.py                 # Section-aware academic text decomposition (IMRaD & Nature)
│   ├── profiles.py                 # 5 built-in + external JSON pluggable domain profiles & router
│   ├── analyzer.py                 # Multi-domain distiller, 6D scoring & --explain provenance
│   ├── stats.py                    # Wilson CI, z-test, Fisher exact, h/g-index, Shannon H'/J', Cohen's κ
│   ├── retrieval.py                # SQLite FTS5 BM25 (porter/trigram + LIKE) & TF-IDF cosine matcher
│   ├── analytics.py                # Statistical venue baselines, shifts, co-occurrence & gaps
│   ├── benchmark.py                # Manuscript-vs-venue empirical benchmarker & desk checks
│   ├── exports.py                  # BibTeX, RIS & PRISMA Evidence Synthesis Matrix exporter
│   ├── evaluate.py                 # Gold-standard validation & disagreement audit harness
│   ├── dashboard.py                # Bilingual (en/zh) zero-CDN standalone HTML observatory builder
│   ├── web.py                      # Zero-dependency local browser studio (`paperlens serve`)
│   ├── maintenance.py              # `doctor`, CSV/JSON & team dimensions CSV import/export, sample builder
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
  version = {0.5.0},
  year = {2027},
  doi = {10.5281/zenodo.25868626},
  url = {https://github.com/YuanYuan613/paperlens}
}
```

## Author & License

Created and maintained by **Yuan** ([@YuanYuan613](https://github.com/YuanYuan613)).  
Released under the [MIT License](./LICENSE).
