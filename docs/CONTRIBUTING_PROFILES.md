# Contributing Domain Profiles to PaperLens

PaperLens routes every paper to the best-matching **Domain Profile** (`src/paperlens/profiles.py`) so that disciplines with fundamentally different evidence standards (e.g., *Randomized Controlled Trials* vs. *Quasi-Experimental Econometrics* vs. *DFT + Operando Materials Chemistry*) are never forced into a single rigid rubric.

Instead of bloating core code with every niche subfield, PaperLens supports **zero-code external JSON profiles** via `--profiles-config`, and curates ready-to-use community templates in [`examples/profiles/`](../examples/profiles/):

- [`examples/profiles/biomedicine_clinical.json`](../examples/profiles/biomedicine_clinical.json) — Biomedicine & Clinical Trials (RCTs, cohort/case-control, IRB/CONSORT/ClinicalTrials.gov)
- [`examples/profiles/economics_causal.json`](../examples/profiles/economics_causal.json) — Economics & Causal Inference (DID, IV/2SLS, RDD, Synthetic Control, parallel trends & placebo checks)
- [`examples/profiles/materials_chemistry.json`](../examples/profiles/materials_chemistry.json) — Materials Science & Chemistry (DFT, MD, wet-lab characterization, operando/in-situ & cycling stability)
- [`examples/profiles/psychology_education.json`](../examples/profiles/psychology_education.json) — Psychology, Cognitive Science & Education (Randomized interventions, SEM/CFA, fMRI/EEG, pre-registration & Cohen's d)
- [`examples/profiles/management_business.json`](../examples/profiles/management_business.json) — Management, Marketing & Information Systems (UTD24/FT50 archival panels, A/B & field experiments, PLS-SEM/fsQCA, ESG & supply chain)
- [`examples/profiles/engineering_energy_robotics.json`](../examples/profiles/engineering_energy_robotics.json) — Mechanical, Robotics, Electrical & Energy Engineering (Physical prototypes, HIL, MPC, SLAM, FEM/CFD, smart grids & digital twins)
- [`examples/profiles/environmental_climate.json`](../examples/profiles/environmental_climate.json) — Environmental Science, Climate & Sustainability (Remote sensing/GIS, CMIP6, LCA/carbon neutrality, water/air pollution & ecology)
- [`examples/profiles/law_public_policy.json`](../examples/profiles/law_public_policy.json) — Law, Political Science & Public Policy (Survey/conjoint experiments, policy DID/RDD, judicial/legislative text-as-data, AI & GDPR governance)

---

## Using a Community Profile Immediately

```bash
# Inspect loaded profiles (built-in 5 + your community JSON)
paperlens profiles --profiles-config examples/profiles/biomedicine_clinical.json

# Run analysis using a community profile (either automatic routing or forced with --profile)
paperlens analyze --db my_corpus.sqlite \
  --profiles-config examples/profiles/economics_causal.json \
  --profile economics_causal

# Verify rule provenance on a single paper before running on the whole DB
paperlens explain --db my_corpus.sqlite "doi:10.1257/aer.20240001" \
  --profiles-config examples/profiles/economics_causal.json
```

---

## Minimal JSON Profile Template

A JSON config file may contain `"extend"` (to add custom `domain_tags`, `journal_group_hints`, or `keyword_hints` to any built-in profile) and/or `"profiles"` (to register brand-new domain profiles):

```json
{
  "extend": {
    "safety_evacuation": {
      "domain_tags": ["my_lab_subset"],
      "keyword_hints": ["corridor care"]
    }
  },
  "profiles": [
    {
      "profile_id": "my_discipline_id",
      "display_name": "My Discipline Display Name",
      "description": "One-sentence summary of the scope and evidence ladder.",
      "domain_tags": ["my_tag"],
      "journal_group_hints": ["target journal substring"],
      "keyword_hints": ["signature term 1", "signature term 2"],
      "method_rules": [
        {
          "label": "Primary Method Family",
          "pattern": "\\b(regex pattern)\\b",
          "weight": 1.6,
          "scope": "method"
        }
      ],
      "validation_ladder": [
        {
          "tier": 4,
          "label": "L4: Highest Empirical / Formal Standard",
          "pattern": "\\b(tier 4 regex)\\b",
          "scope": "method"
        },
        {
          "tier": 3,
          "label": "L3: Strong Empirical / Experimental Evidence",
          "pattern": "\\b(tier 3 regex)\\b",
          "scope": "method"
        },
        {
          "tier": 2,
          "label": "L2: Benchmark / Observational Evidence",
          "pattern": "\\b(tier 2 regex)\\b",
          "scope": "method"
        },
        {
          "tier": 1,
          "label": "L1: Simulation / Preliminary / Pilot",
          "pattern": "\\b(tier 1 regex)\\b",
          "scope": "method"
        }
      ],
      "outcome_rules": [],
      "theory_rules": [],
      "design_rules": [],
      "rigor_rules": [],
      "limitation_rules": [],
      "default_method": "Analytical / Empirical Study",
      "default_outcome": "Domain Metric",
      "default_validation_label": "L0: Conceptual / Review Only"
    }
  ]
}
```

---

## Understanding Rule `scope`

PaperLens slices fulltexts into semantic sections (`src/paperlens/sections.py`) and drops `References` / `Bibliography` automatically. Each rule targets one of five scopes:

| `scope` | Text Searched | Best Used For |
|---|---|---|
| `"title"` | Paper title + abstract | High-precision genre signals (e.g., `Systematic Review / Meta-analysis`) |
| `"method"` | Title + abstract + `Methods` / `Materials` / `Experimental` section | Research methods, validation ladder (`L1–L4`), study/causal design |
| `"results"` | `Results` / `Findings` / `Evaluation` section (falls back to abstract) | Effect sizes, statistical intervals, empirical metrics |
| `"limitations"` | `Limitations` / `Threats to Validity` / `Discussion` section (falls back to abstract) | Self-reported study limitations & threats to validity |
| `"body"` | Entire reference-stripped text | Cross-cutting theoretical frameworks, robustness checks, broad outcomes |

> **Tip on Negation Safety**: PaperLens automatically applies a negation guard (`no`, `lack of`, `without`, `future work will ...`, etc.) on `validation_ladder` matches, so you do **not** need negative lookbehinds in your validation regexes.

---

## Pull Request Checklist

Before opening a PR adding a new profile under `examples/profiles/<discipline>.json`:

1. **Validate JSON & regex syntax**: ensure all patterns compile with Python `re.compile(..., re.I)` and have no catastrophic backtracking.
2. **Test against 3–5 real papers** (via `paperlens explain --profiles-config ...`) and verify routing, method tags, and validation tiers make scientific sense.
3. **Ensure zero regressions** on the 5 built-in profiles and full test suite:
   ```bash
   python -m unittest discover -s tests -v
   ```
4. Mention 2–3 representative DOIs in your PR description so reviewers can verify behavior cleanly.
