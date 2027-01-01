# Contributing to PaperLens

Thank you for your interest in contributing to **PaperLens**! Whether you are fixing a bug, adding a discipline profile, improving statistical rigor, or refining documentation, your contributions are warmly welcome.

---

## Design Principles (Please Read First)

1. **Zero-dependency core**: The core `paperlens` package must run on **Python 3.10+ standard library + SQLite FTS5 only**. Optional extras (like `pypdf>=4.0` under `[project.optional-dependencies].pdf`) must always be lazily imported with a clear error message if absent.
2. **Non-destructive data layering (`manual > auto`)**: Automated runs must never overwrite human adjudications in `manual_overrides`, `paper_dimensions` (`source_layer='manual'`), or legacy tables.
3. **Offline-first & privacy-safe**: Offline dashboards (`dashboard.py`) must remain single-file with **zero external CDN links**, and no copyrighted PDFs, private datasets, or local machine paths may ever be committed to the repository.
4. **Scientific transparency**: New statistical estimators or extraction heuristics should be unit-tested and documented in [`docs/METHODOLOGY.md`](./docs/METHODOLOGY.md).

---

## Development Setup

```bash
git clone https://github.com/YuanYuan613/paperlens.git
cd paperlens
python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

pip install -e .
# Optional: install PDF extra if working on PDF ingestion
pip install -e ".[pdf]"
```

---

## Running Tests & Quality Checks

Run the full zero-dependency test suite before opening a PR:

```bash
python -m unittest discover -s tests -v
```

Smoke-test CLI commands against the bundled metadata-only demo database:

```bash
paperlens doctor --db data/sample_db.sqlite
paperlens evaluate --db data/sample_db.sqlite --gold data/gold_sample.jsonl
```

---

## Contribution Scope & Workflow

- **New discipline profiles**: Start with a JSON template under `examples/profiles/` instead of editing core Python files. See [`docs/CONTRIBUTING_PROFILES.md`](./docs/CONTRIBUTING_PROFILES.md).
- **Bug fixes & features**:
  1. Fork the repository and create a focused branch (`fix/...`, `feat/...`, `docs/...`).
  2. Add or update unit tests in `tests/test_paperlens.py`.
  3. Update `CHANGELOG.md` (under `Unreleased` or target version) and relevant docs (`README.md`, `README_ZH.md`, `docs/USER_GUIDE_ZH.md`).
  4. Ensure `python -m unittest discover -s tests -v` passes cleanly across all tests.
  5. Open a Pull Request describing the motivation, behavior change, and test evidence.

---

## Code of Conduct

Be respectful, constructive, and scientifically rigorous in all issues, PR reviews, and discussions.
