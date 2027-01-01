# PaperLens Automated vs. Gold-Standard Evaluation Report

- **Evaluated at**: `2027-01-01T14:05:27Z`
- **Gold records matched**: **25 / 25**

## Summary Metrics

| Task | N | Accuracy / Precision | Macro-F1 / Recall | Agreement (κ) | Extra |
|---|---:|---:|---:|---:|---|
| Domain Profile Routing | 25 | Acc = 0.96 | Macro-F1 = 0.9596 | κ = 0.95 | — |
| Validation Tier (L0–L4) | 25 | Exact = 0.76 | Within-1 = 0.8 | Weighted κ = 0.6507 | MAE = 0.56 |
| Public Code Repo Detection | 25 | Prec = 1.0 | Rec = 1.0 | κ = 1.0 | F1 = 1.0 |
| Primary Method Classification | 9 | Exact = 0.7778 | Tag-Recall = 0.8889 | — | — |

## Diagnostic Disagreements (for Rubric Calibration)

| Paper ID | Field | Gold | Predicted | Title |
|---|---|---|---|---|
| `doi:10.1016/j.ress.2022.108887` | `validation_tier` | `3` | `0` | A novel method for the risk assessment of human evacuation from cruise ships in maritime t |
| `doi:10.1137/20m1318043` | `validation_tier` | `2` | `0` | Understanding and Mitigating Gradient Flow Pathologies in Physics-Informed Neural Networks |
| `doi:10.1137/19m1274067` | `validation_tier` | `2` | `0` | DeepXDE: A Deep Learning Library for Solving Differential Equations |
| `doi:10.1109/tits.2021.3054625` | `profile_id` | `math_stat_numerical` | `ai_cs_systems` | Deep Reinforcement Learning for Autonomous Driving: A Survey |
| `doi:10.1109/tits.2021.3054625` | `method_primary` | `Review / Tutorial / Monograph` | `Survey / Taxonomy / Position Paper` | Deep Reinforcement Learning for Autonomous Driving: A Survey |
| `doi:10.1007/s11948-019-00165-5` | `validation_tier` | `1` | `0` | From What to How: An Initial Review of Publicly Available AI Ethics Tools, Methods and Res |
| `doi:10.1186/s12910-021-00687-3` | `validation_tier` | `3` | `0` | Privacy and artificial intelligence: challenges for protecting health information in a new |
| `doi:10.1038/s41467-022-30073-5` | `validation_tier` | `3` | `0` | Accuracy prompts are a replicable and generalizable approach for reducing the spread of mi |
