# Changelog

All notable changes to **PaperLens** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.6.1] - 2027-01-02

### Fixed (P0/P1/P2 Scientific & Engineering Hardening — Supersedes withdrawn v0.6.0)
- **P0-1 Default Auto-Routing Crash Fixed (`discover.py`, `profiles.py`, `cli.py`)**:
  - Fixed `TypeError` when `paperlens discover` or `GET /api/discover` ran without `--target-profile` (which previously omitted required arguments on `route_profile()`).
  - Upgraded `route_profile()` with optional default arguments, bilingual EN/ZH `keyword_hints` across all built-in and example community profiles, and consistent upfront target resolution across all 4 discovery pillars (`gaps`, `transfers`, `frontiers`, `evidence`). Added `--profiles-config` support to `paperlens discover`.
- **P0-2 Publication-Cutoff Temporal Invariance Hardened (`schema.py`, `analyzer.py`, `discover.py`, `motifs.py`)**:
  - Fixed future-profile quota leakage in two-stage candidate shortlisting (`_shortlist_candidates`): `avail_profs` and `_ensure_motifs_index_available()` now strictly filter `discovery_motifs` to `year <= as_of_year`, and `total_corpus_rows` in historical mode reflects the `<= as_of_year` corpus.
  - Added an additive `paper_analysis_auto_values` sidecar table populated before applying `manual_overrides` during `run_batch_analysis()`, so historical `as_of_year` queries and `backtest_discovery()` restore pre-override automated snapshots even after post-hoc overrides and batch re-analysis.
  - Fixed canonical multi-profile row deduplication in `_base_joined_cte` and `rebuild_discovery_motifs()`, per-paper motif extraction fallback on full abstracts, unified canonicalization in `backtest_discovery`, `statistics.median` for lag reporting, and `evaluated_k == 0` null guards.
- **P1-3 Honest L0–L4 Epistemic Gap Wording (`discover.py`, `web.py`)**:
  - Separated `adjacent_total_n` from `adjacent_l34_n` in `grade_gap()` and transfer cards so adjacent-domain L0–L2 leads are explicitly reported as `"0 at L3/L4 validation tiers (L0–L2 leads only)"` and never mislabeled as L3/L4 validated precedents.
  - Preserved explicitly requested `target_profile` even when its temporal coverage is 0 (with a transparent coverage warning instead of silently substituting another domain) and replaced year-span (`max - min + 1`) with true `COUNT(DISTINCT year)`.
- **P1-4 Polarity-Aware Transfer Guardrails `F01–F08` (`motifs.py`, `discover.py`, `web.py`)**:
  - Added clause-local negation detection (`_is_negated_context`), per-anchor evaluation (`source_anchors`), `source_aligned_re`, `verified_alignments`, and non-assertive `precautions` so constraint-aligned source methods (e.g., *"non-preemptive blocking flowshop with finite buffers and CVaR fairness"*) are credited as verified alignments rather than false-positive `HIGH` conflicts.
  - Upgraded `motifs.py` (`MOTIF_REGISTRY_VERSION = "1.1"`) with English plurals, colloquial Chinese research phrasing, unnegated motif matching, and stricter `\bdes\b` / `\brl\b` disambiguation.
- **P1-5 Concatenated PDF DOI & Comma-Separated Author Merging (`schema.py`, `ingest.py`)**:
  - Hardened `norm_doi()` and added `_extract_pdf_doi()` to cleanly parse concatenated `doi:10.xxxx/...` and wrapped PDF headers while stripping trailing punctuation.
  - Upgraded `_extract_author_surnames()` to handle comma-separated PDF author lines (`Jane Müller, John Smith`), Unicode diacritics (NFKD), and inverted RIS lists (`Muller, Jane; Smith, John`) with an author-reliability check, exact-DOI-first lookup, ambiguous title-match protection, and idempotent salted `paper_id` re-imports.
- **P2 Web Studio Backtest UI & Input Validation (`web.py`, `retrieval.py`, `discover.py`)**:
  - Added an inline **Historical Backtest** (`🕰️`) control and results panel wired to `POST /api/discover/backtest`, updated transfer cards to display `adjacent_total_n` / `adjacent_l34_n` and `verified_alignments`, added HTTP 400 validation for malformed `as_of_year` / `cutoff_year` inputs, forwarded `seed=0` and `max_candidates`, fixed sparse/1-year frontier spillover windows, and made TF-IDF scoring deterministic with `math.fsum` + tie-breaking.

## [0.6.0] - 2027-01-02 (Withdrawn & superseded by v0.6.1)

### Added
- **L3 Cross-Disciplinary Structural Discovery & L4 Transfer Feasibility Engine (`motifs.py`, `discover.py`, `paperlens discover`)**:
  - **L3 Structural Mechanism Fingerprinting (12 bilingual EN/ZH mathematical & mechanistic motifs)**: Matches abstract structural similarities across disciplines even with near-zero surface jargon overlap (e.g., hospital evacuation ↔ semiconductor blocking flowshop scheduling, OS priority aging, backpressure routing, CVaR tail-risk control, mechanism design, ecological network resilience). Exposes a dedicated **Pure Structural Analogies** channel.
  - **L4 Five-Level Epistemic Research Gap Grading**: Strictly grades corpus gaps as `well_studied`, `emerging_exploration`, `adjacent_only`, `unobserved_in_corpus`, or `insufficient_evidence` (never fabricating "world-first" novelty claims from sparse or abstract-only corpora), alongside exact Fisher/Wilson validation-deficit matrices and dynamic cross-disciplinary frontier spillovers.
  - **L4 Transfer Feasibility & Assumption-Conflict Guardrails (`F01–F08`)**: Flags source-vs-target assumption incompatibilities (e.g., preemption vs. non-interruptible life safety, mean-only efficiency vs. catastrophic tail risk, infinite buffers vs. finite capacity, aggregate throughput vs. subgroup fairness) with required engineering adaptations and a 4-step testable validation blueprint.
  - **Positive Evidence-Chain & Reproducibility Self-Check Radar**: Transparently surfaces claim-vs-evidence tension clues for human review alongside high-rigor L3/L4 benchmark exemplars. Strictly stratifies `fulltext` vs. `abstract` scope so abstract-only papers are never penalized for unobservable full-text disclosures.
  - **Leakage-Free Historical Backtesting (`--as-of-year`, `--backtest`)**: Restricts SQL/motif computations strictly to `year <= cutoff_year` with citation counts and later overrides disabled, and evaluates post-cutoff cross-disciplinary adoption (`Precision@K`, Wilson 95% CI, seeded randomization `Lift` & `p-value`). Verified invariant to appending future papers and citation spikes.
  - **100k–500k+ Massive Corpus Scalability (`discovery_motifs` + SQL Pushdown + Bounded Shortlist)**: Uses precomputed compact motif postings, composite SQLite indexes, SQL `GROUP BY` pushdown, and bounded candidate shortlisting — benchmarked on 200,000 synthetic papers with **~7.2 MB peak Python RAM** and sub-second L3 transfer retrieval.
- **Web Studio Discovery Panel (`web.py`)**:
  - Added interactive section **"4. L3 Cross-Disciplinary Discovery, 5-Level Gaps & Evidence-Chain Radar"** plus `GET /api/discover` and `POST /api/discover/backtest` endpoints in `paperlens serve`.
- **Windows 1-Click Local Studio Launchers (`scripts/Launch_PaperLens_Studio.bat`, `scripts/Launch_PaperLens_Studio.ps1`)**:
  - Zero-CLI double-click launchers (also supporting drag-and-drop of any `.sqlite` file onto the `.bat` icon).

## [0.5.2] - 2027-01-02

### Fixed
- **Prevented False Auto-Merges on Same-Title Papers (`ingest.py`)**:
  - Added strict conflict vetoes to `_upsert_paper()` so two papers sharing an identical title will **never** be merged if their DOIs differ, their publication years differ by more than 2 years, or both have parsed author lists with zero overlapping surnames. Prevents metadata/abstract cross-contamination while keeping valid Zotero RIS + local PDF merging intact.
- **Removed 80k-Character Full-Text FTS5 Truncation (`analyzer.py`, `cli.py`)**:
  - `rebuild_fts_index()` now indexes the **entire** cleaned, reference-stripped full-text body by default (`max_fulltext_chars=0`, unlimited) so long papers (>80,000 chars) are searchable from start to finish in both English (`porter`) and CJK (`trigram`). Added optional `--max-fulltext-chars` CLI flag for users who prefer to cap index size.
- **Zero-Result Bug on Legacy DB Schema Upgrade (`schema.py`, `web.py`, `retrieval.py`, `data/sample_db.sqlite`)**:
  - `ensure_schema()` now returns whether `papers_fts` was recreated; `paperlens serve` automatically upgrades and immediately repopulates `papers_fts` on startup so legacy databases (including `data/sample_db.sqlite`) return full search hits immediately.
  - Added a defensive fallback in `search_papers()` so an empty `papers_fts` table on a non-empty database falls back to SQL `LIKE` instead of silently returning 0 hits.
  - Upgraded the bundled `data/sample_db.sqlite` to the 10-column FTS5 schema.
- **Human-Readable Rule Provenance Modal in `paperlens serve` (`web.py`)**:
  - Replaced the raw JSON dump in the web studio's Explain modal with structured, bilingual provenance cards (profile routing, validation tier, matched rules, quoted text snippets, open-science links) plus a collapsible raw JSON drawer for debugging.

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
