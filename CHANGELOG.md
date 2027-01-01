# Changelog

All notable changes to **PaperLens** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.5.1] - 2027-01-01

### Added
- **Zero-Dependency Local Browser Studio (`paperlens serve`)**:
  - New stdlib `http.server` localhost web studio (`src/paperlens/web.py`) with drag-and-drop upload for `.pdf`, `.ris`, `.bib`, `.csv`, `.json`, `.jsonl`, OpenAlex quick fetch, 1-click analysis & FTS5 rebuild, instant search with highlighted snippets, inline `--explain` provenance viewer, and 1-click offline HTML observatory view/download (EN & ZH).
- **True PDF Full-Text FTS5 Search (`papers_fts.fulltext_body`)**:
  - Extended `papers_fts` with a 10th indexed column `fulltext_body` (with automatic schema upgrade in `ensure_schema()`), populated by `rebuild_fts_index()` using reference-stripped cached full-text bodies.
  - Updated `search_papers()` BM25 column weights and `snippet(papers_fts, -1, ...)` so terms appearing exclusively in the PDF body are searchable and highlighted; added `--no-fulltext-index` opt-out flag to `ingest`, `analyze`, and `rebuild-fts`.
- **Smart Zotero/RIS + Local PDF Merging (`merged_existing`)**:
  - Upgraded `_upsert_paper()` to match existing papers by `paper_id`, normalized DOI, or normalized title (>= 18 chars) and non-destructively backfill `fulltext_path`, `fulltext_chars`, missing abstracts, authors, journals, and DOIs instead of skipping them as duplicates.
- **5 Additional Community Mainstream Discipline Profiles (13 Disciplines Total)**:
  - Added `psychology_education.json`, `management_business.json`, `engineering_energy_robotics.json`, `environmental_climate.json`, and `law_public_policy.json` in `examples/profiles/` with bilingual dashboard localization and routing disambiguation.

### Fixed
- **Offline PDF Metadata Cleaning**: Filtered publisher headers (`ScienceDirect`, `Contents lists available at`, `Elsevier`, `Springer`), web download notices, URLs, emails, and `arXiv:` stamps from page-1 title/author extraction (`_clean_pdf_metadata`).
- **Documentation & Examples**: Fixed broken `paperlens explain` DOI example in `README.md` / `README_ZH.md` to reference an existing paper in `data/sample_db.sqlite` (`doi:10.1038/s41586-025-09422-z`), generalized search examples, and clarified automated scores as traceable screening indicators plus prior-tagged vs zero-prior evaluation boundaries.

## [0.5.0] - 2027-01-01

### Added
- **Local PDF Folder Batch Ingestion (`paperlens ingest --pdf-dir`)**:
  - Batch-scan local `*.pdf` folders (optional `--recursive`), extract fulltext & metadata via optional `pypdf>=4.0` (`pip install "paperlens[pdf]"`), automatically detect DOIs on opening pages, cache extracted fulltext into `raw_fulltext/pdf_ingest/` for section-aware analysis, and optionally enrich bibliographic metadata via Crossref API (`--crossref-enrich`).
  - Core installation remains strictly zero-dependency; missing `pypdf` produces a clear installation hint.
- **Zero-Dependency CJK / Multilingual FTS5 Search (`--fts-tokenizer trigram`)**:
  - Added `fts_tokenizer` support (`porter` vs `trigram`) to `ensure_schema()`, `ingest`, `analyze`, and new `paperlens rebuild-fts` command using SQLite 3.34+ built-in `trigram` tokenizer (no third-party NLP libraries required).
  - Automatic `LIKE '%term%'` fallback in `retrieval.py` for 1–2 character CJK/short queries when using `trigram`.
- **Team Multi-Dimension Scoring CSV Workflow**:
  - `paperlens export-dimensions-template`: exports UTF-8 BOM CSV (`paper_id,dim_key,dim_label,score,max_score,rationale,reviewer`) ready for Excel / Notion / Feishu / Google Sheets collaborative review (supports `--blank` for blind review).
  - `paperlens import-dimensions`: batch-imports human-reviewed scores into `paper_dimensions` with `source_layer='manual'` (`manual > auto` precedence preserved on re-runs).
- **Community Cross-Disciplinary Profile Templates (`examples/profiles/`)**:
  - Added ready-to-use JSON profiles for `biomedicine_clinical.json`, `economics_causal.json`, and `materials_chemistry.json`, plus [`docs/CONTRIBUTING_PROFILES.md`](./docs/CONTRIBUTING_PROFILES.md).
- **Open-Source Community & Release Infrastructure**:
  - Added `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md`, and structured GitHub Issue Templates (`.github/ISSUE_TEMPLATE/`).
  - Published live interactive English & Chinese Research Observatory demos on GitHub Pages.
  - Added PyPI Trusted Publisher release workflow (`release.yml`) and Zenodo DOI archival release support.

## [0.4.0] - 2027-01-01

### Added
- **Generic Multi-Dimension Scoring (`paper_dimensions`) & Radar Chart**:
  - Added `paper_dimensions` schema with `manual > auto` precedence, automatic 6D `paperlens_6d` rubric generation during `analyze`, CLI `paperlens score-dimension`, and SVG multi-dimension radar chart in both EN and ZH dashboards.
- **Rule Provenance (`--explain` & `paperlens explain`)**:
  - Full rule-by-rule trace showing routing decision, matched regexes, section scopes, evidence snippets, and confidence score breakdown (Markdown & `--json`).
- **Validation Negation Guard**:
  - Prevents negated phrases (e.g., *"lack of real-world evacuation drill validation"*) from inflating empirical validation tiers.
- **Exact Two-Sided Fisher's Exact Test (`fisher_exact_2x2`)**:
  - Pure-Python hypergeometric Fisher's exact test paired with two-proportion $z$-tests in corpus trend reports, with automatic small-sample warnings.
- **Crossref Works API & `.ris` Ingestion**:
  - Added `paperlens ingest --crossref` and native RIS (`.ris`) parser alongside OpenAlex, BibTeX, CSV, and JSON/JSONL.
- **Zenodo Archival Metadata**:
  - Added `.zenodo.json` alongside `CITATION.cff`.

## [0.3.2] - 2027-01-01

### Added
- Bilingual offline interactive HTML Research Observatory (`paperlens dashboard --lang zh|en`) with zero CDN dependencies, inline SVG charts, live faceted search, and 1-click BibTeX/CSV export.
- Complete Chinese User Guide (`docs/USER_GUIDE_ZH.md`) and README visual previews (`docs/assets/`).

## [0.3.1] - 2027-01-01

### Added
- Public open-source release of PaperLens with zero-dependency Python 3.10+ stdlib architecture.
- 5 built-in multi-domain analysis profiles (`safety_evacuation`, `ai_cs_systems`, `math_stat_numerical`, `philosophy_ethics`, `interdisciplinary_science`), section-aware IMRaD/Nature extraction, SQLite FTS5 BM25 retrieval, Wilson 95% CI statistical reporting, TF-IDF manuscript benchmarking, BibTeX/RIS/PRISMA matrix exports, and gold-standard evaluation harness (`Cohen's κ` & weighted ordinal `κ_w`).
