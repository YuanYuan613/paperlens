# PaperLens Scientific Methodology & Statistical Specification

This document formalizes the analytical architecture, statistical estimators, and evaluation protocol implemented in **PaperLens v0.5.0**, following reproducible research software standards.

---

## 1. Non-Destructive Multi-Layer Provenance Model

PaperLens enforces strict separation between raw bibliographic records, automated v2 analyses, generic multi-dimension scores, legacy/external annotations, and human expert judgments:

```text
papers (immutable bibliographic records)
  ├── paper_analyses      (PaperLens automated multi-domain layer, versioned)
  ├── paper_dimensions    (generic multi-dimension scoring table, e.g., paperlens_6d or custom 12D; manual > auto)
  ├── manual_overrides    (human expert adjudications; precedence: manual > auto)
  ├── distillations       (optional legacy table — never modified by PaperLens)
  └── papers_fts          (SQLite FTS5 Porter-stemmed virtual search index)
```

Every automated run records a provenance entry in `analysis_runs` (`run_id`, `analyzer_version`, profile counts, fulltext count, runtime).

---

## 2. Section-Aware Document Decomposition

Naively applying patterns across raw fulltext suffers from **citation contamination** (methods or drills mentioned in *Introduction / Related Work / References* falsely attributed to the target paper). PaperLens mitigates this in `sections.py`:

1. **Bibliography Truncation**: Removes `References / Bibliography / Works Cited` headings located in the trailing 55% of the document.
2. **Functional Section Routing**: Splits headings into `methods`, `results`, `limitations`, `availability`, and `intro`. When two-column PDF text extraction loses explicit headings, `own_method_text` combines Title + Abstract + middle document span (`[12%, 68%]`), skipping the literature-review heavy opening and reference-heavy tail.
3. **Traceable Evidence Snippets & Confidence**: Every automated label stores matching character-window excerpts (`evidence_snippets_json`) and an evidence-depth confidence score $c \in [0.22, 0.99]$ combining evidence scope (`fulltext = 0.72`, `abstract = 0.45`, `metadata = 0.22`) with matched signal bonuses.

---

## 3. Domain-Specific Validation Ladders (L0–L4)

Rather than forcing all disciplines onto an evacuation-only V&V rubric, PaperLens routes papers deterministically (`domain_tag` → `journal_group` → title/abstract keyword score) into one of five domain profiles (`profiles.py`):

| Profile ID | L1 | L2 | L3 | L4 |
|---|---|---|---|---|
| `safety_evacuation` | Literature-parameterized simulation + sensitivity | Standard / cross-model / analytical verification | Controlled human/lab experiment or primary dataset | In-situ field drill / real incident calibration |
| `ai_cs_systems` | Prototype / case demo / theoretical bound | Single-benchmark or controlled simulator eval | Multi-benchmark empirical eval + ablations | Production deployment / live system / real robot |
| `math_stat_numerical` | Pure theoretical proof / analytical derivation | Numerical benchmark / synthetic simulation | Formal proof + numerical / Monte Carlo verification | Rigorous proof + real-world empirical/engineering case |
| `philosophy_ethics` | Conceptual clarification / taxonomy | Structured counterexample / objection-reply | Real institutional / legal / regulatory case analysis | Primary empirical ethics / stakeholder study |
| `interdisciplinary_science` | Stylized model / scenario projection | Cross-model / ensemble / benchmark comparison | Regional / case-specific empirical calibration | Multi-site observational / long-term validation |

---

## 4. Statistical Estimators (`stats.py`)

All quantitative indicators in `report`, `benchmark`, `evaluate`, and `dashboard` are computed with exact pure-Python formulas:

### 4.1 Wilson Score 95% Confidence Intervals
For any empirical venue baseline proportion $\hat{p} = k/n$ (e.g., open-code rate or $L \le 2$ acceptance share), PaperLens computes the Wilson score interval rather than Wald normal approximations, ensuring valid coverage for small $n$ and boundary proportions ($0\%$ or $100\%$):

$$\text{CI}_{95\%} = \frac{\hat{p} + \frac{z^2}{2n} \pm z\sqrt{\frac{\hat{p}(1-\hat{p})}{n} + \frac{z^2}{4n^2}}}{1 + \frac{z^2}{n}}, \quad z = 1.96$$

### 4.2 Temporal Shift Significance (Two-Proportion $z$-Test & Fisher's Exact Test)
Emerging vs. declining methodologies between `2019–2022` ($k_1/n_1$) and `2023–2026` ($k_2/n_2$) are evaluated using **both**:
1. A two-sided pooled $z$-test with exact complementary error function $p = \operatorname{erfc}(|z|/\sqrt{2})$;
2. An exact two-sided **Fisher's exact test** (`fisher_exact_2x2`) implemented via numerically stable log-factorials ($\ln\Gamma(n+1)$), summing all hypergeometric probabilities $P(X) \le P(\text{observed})$ matching standard R / SciPy two-sided conventions.

When $n_1 < 30$, $n_2 < 30$, or any expected cell frequency $< 5$, `two_proportion_z_test()` sets `small_sample_warning = True` and `recommended_test = "fisher_exact"`.

### 4.3 Multi-Dimension Scoring (`paper_dimensions`) & Rule Provenance (`--explain`)
- **Standardized 6D Rigor Vector (`paperlens_6d`)**: Every analyzed paper automatically receives 0–5 scores across 6 dimensions (`empirical_validation`, `open_reproducibility`, `methodological_rigor`, `theoretical_anchoring`, `causal_study_design`, `transparency_calibration`) in `paper_dimensions`, rendered as an inline SVG radar chart in `paperlens dashboard`. Custom frameworks (e.g., 12D rubrics) can be written via `paperlens score-dimension`, with `source_layer='manual'` always preserved across automated re-runs.
- **Negation-Guarded Validation & `--explain` Trace**: Validation tier matching ignores explicitly negated mentions (e.g., *"lack of field evacuation drill validation"*), and `paperlens explain` (or `paperlens analyze --explain <paper_id>`) outputs the exact matched regex patterns, section scopes, hit counts, text snippets, and additive confidence breakdown.

### 4.3 Bibliometric & Diversity Indicators
- **h-index & g-index**: Computed per domain profile and per journal venue.
- **Citation Quantiles**: Median and Interquartile Range (IQR) to resist extreme citation outliers.
- **Shannon Entropy ($H'$) & Pielou's Evenness ($J'$)**: PaperLens reports both raw Shannon entropy $H'$ (in nats) and **Pielou's evenness** $J' \in [0, 1]$ (normalized Shannon diversity over the $K$ observed non-zero method families):
  $$H' = -\sum_{i=1}^K p_i \ln p_i, \qquad J' = \frac{H'}{\ln K}$$

### 4.4 Gold-Standard Evaluation & Inter-Rater Agreement (`evaluate.py`)
Against any human-annotated JSONL/CSV gold set, PaperLens computes:
- **Nominal tasks** (profile routing, code-repo detection): Accuracy, Precision, Recall, Macro-F1, and unweighted **Cohen's $\kappa$**.
- **Ordinal validation tiers (L0–L4)**: Exact accuracy, within-$\pm 1$ accuracy, Mean Absolute Error (MAE), and **weighted ordinal Cohen's $\kappa_w$** supporting both linear ($w_{ij} = |i - j| / 4$, default in CLI reports) and quadratic ($w_{ij} = (i - j)^2 / 16$) disagreement weights.
- **Sample-size boundary note**: The bundled `data/gold_sample.jsonl` ($n=25$, 5 papers per profile) is provided for functional regression testing and reproducibility demonstrations; it is not intended as a population-level generalization benchmark across all disciplines.

---

## 5. Hybrid Retrieval Architecture (`retrieval.py`)

1. **SQLite FTS5 + BM25 (`porter` & `trigram`)**: Indexed across `title` (weight `6.0`), `abstract` (`2.5`), `method_tags` (`2.0`), `journal` / `subtopic_tag` / `core_contribution` (`1.5`), and `journal_group` / `domain_tag` (`1.2`).  
   - **English / space-delimited corpora (default)**: uses `porter unicode61` stemming.
   - **CJK / multilingual corpora (`--fts-tokenizer trigram`)**: uses SQLite 3.34+ built-in `trigram` substring indexing with zero third-party dependencies, automatically falling back to parameterized SQL `LIKE` matching for 1–2 character terms.
2. **Pure-Python TF-IDF Cosine Similarity**: Used for manuscript-to-corpus comparator retrieval with log-dampened term frequency $(1 + \ln \text{tf})$ and smoothed IDF $\ln\left(\frac{N+1}{\text{df}+1}\right) + 1$.
